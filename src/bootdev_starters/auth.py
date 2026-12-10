"""Shared Boot.dev credentials and authenticated requests.

The config file format matches the official CLI's ``~/.bootdev.yaml`` so both
tools can share one login. Unknown keys (for example ``color``) are preserved.

Config lookup order, matching the official CLI:

1. ``$XDG_CONFIG_HOME/bootdev/config.yaml``
2. ``~/.config/bootdev/config.yaml``
3. ``~/.bootdev.yaml``

Set ``BOOTDEV_CONFIG`` to override the path (useful for tests).
"""

from __future__ import annotations

import os
import re
import tempfile
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import httpx
import yaml
from filelock import FileLock, Timeout

from .config import USER_AGENT
from .http import (
    AuthExpired,
    HTTPError,
    MembershipRequired,
    error_message,
)

DEFAULT_API_URL = "https://api.boot.dev"
DEFAULT_FRONTEND_URL = "https://boot.dev"
REFRESH_INTERVAL_SECONDS = 55 * 60
CONFIG_ENV = "BOOTDEV_CONFIG"
CONFIG_LOCK_TIMEOUT = 30.0


def config_candidates(home: Path | None = None) -> list[Path]:
    home = home or Path.home()
    candidates: list[Path] = []
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        candidates.append(Path(xdg) / "bootdev" / "config.yaml")
    candidates.append(home / ".config" / "bootdev" / "config.yaml")
    candidates.append(home / ".bootdev.yaml")
    return candidates


def resolve_config_path(
    override: str | Path | None = None, home: Path | None = None
) -> Path:
    if override:
        return Path(override).expanduser()
    env_path = os.environ.get(CONFIG_ENV)
    if env_path:
        return Path(env_path).expanduser()
    for candidate in config_candidates(home):
        if candidate.exists():
            return candidate
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "bootdev" / "config.yaml"
    return (home or Path.home()) / ".bootdev.yaml"


def read_yaml(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise RuntimeError(f"Could not read config {path}: {error}") from error
    if not isinstance(raw, dict):
        raise RuntimeError(f"Unexpected config format in {path}: expected a mapping")
    return raw


def write_yaml(path: Path, data: dict) -> None:
    """Atomically write a 0600 YAML file, creating parent directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    descriptor, temporary = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        try:
            os.fchmod(descriptor, 0o600)
        except (AttributeError, OSError):
            pass
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


@contextmanager
def config_lock(path: Path) -> Generator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = FileLock(str(path) + ".lock", timeout=CONFIG_LOCK_TIMEOUT)
    try:
        with lock:
            yield
    except Timeout as error:
        raise RuntimeError(f"Timed out waiting for the config lock: {path}") from error


@dataclass
class AuthConfig:
    path: Path
    data: dict

    @classmethod
    def load(cls, path: str | Path | None = None) -> AuthConfig:
        resolved = resolve_config_path(path)
        return cls(path=resolved, data=read_yaml(resolved))

    def setting(self, key: str, default: str = "") -> str:
        env_value = os.environ.get("BD_" + key.upper())
        if env_value not in (None, ""):
            return env_value
        value = self.data.get(key)
        if value is None:
            return default
        return str(value)

    @property
    def api_url(self) -> str:
        return self.setting("api_url", DEFAULT_API_URL).rstrip("/")

    @property
    def frontend_url(self) -> str:
        return self.setting("frontend_url", DEFAULT_FRONTEND_URL).rstrip("/")

    @property
    def access_token(self) -> str:
        return self.setting("access_token")

    @property
    def refresh_token(self) -> str:
        return self.setting("refresh_token")

    @property
    def last_refresh(self) -> int:
        try:
            return int(self.setting("last_refresh", "0"))
        except ValueError:
            return 0

    def save(self) -> None:
        write_yaml(self.path, self.data)


def login_with_code(code: str, config_path: str | Path | None = None) -> AuthConfig:
    """Exchange a one-time login code for tokens and persist them."""
    config = AuthConfig.load(config_path)
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "", code)
    if not cleaned:
        raise RuntimeError("Login code is empty")
    try:
        response = httpx.post(
            config.api_url + "/v1/auth/otp/login",
            json={"otp": cleaned},
            headers={"User-Agent": USER_AGENT},
            timeout=30.0,
        )
    except httpx.HTTPError as error:
        raise RuntimeError(f"Could not reach Boot.dev: {error}") from error
    if response.status_code == 403:
        raise RuntimeError("invalid login code; refresh your browser and try again")
    if response.status_code != 200:
        raise HTTPError(
            f"Boot.dev returned HTTP {response.status_code}: {error_message(response)}",
            status_code=response.status_code,
            body=response.text,
        )
    tokens = response.json()
    access = tokens.get("access_token") if isinstance(tokens, dict) else None
    refresh = tokens.get("refresh_token") if isinstance(tokens, dict) else None
    if not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh:
        raise RuntimeError("Boot.dev returned invalid credentials")

    with config_lock(config.path):
        disk = AuthConfig.load(config.path)
        disk.data["access_token"] = access
        disk.data["refresh_token"] = refresh
        disk.data["last_refresh"] = int(time.time())
        disk.save()
    return disk


def logout(config: AuthConfig | None = None) -> None:
    """Best-effort server logout, then clear local tokens."""
    config = config or AuthConfig.load()
    if config.refresh_token:
        try:
            httpx.post(
                config.api_url + "/v1/auth/logout",
                headers={
                    "User-Agent": USER_AGENT,
                    "X-Refresh-Token": config.refresh_token,
                },
                timeout=3.0,
            )
        except httpx.HTTPError:
            pass
    with config_lock(config.path):
        disk = AuthConfig.load(config.path)
        disk.data["access_token"] = ""
        disk.data["refresh_token"] = ""
        disk.data["last_refresh"] = 0
        disk.save()


class Session:
    """An authenticated Boot.dev API session with locked token refresh."""

    def __init__(self, config: AuthConfig, *, transport: httpx.BaseTransport | None = None) -> None:
        self.config = config
        self.access_token = config.access_token
        self.refresh_token = config.refresh_token
        self.last_refresh = config.last_refresh
        self.api_url = config.api_url
        self.last_error: str | None = None
        self._client = httpx.Client(
            timeout=30.0,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
            transport=transport,
        )

    @classmethod
    def open(
        cls,
        config_path: str | Path | None = None,
        *,
        anonymous: bool = False,
        require: bool = False,
    ) -> Session | None:
        if anonymous:
            if require:
                raise AuthExpired(
                    "This command requires a Boot.dev login. "
                    "Run 'bootdev-starters login' first."
                )
            return None
        config = AuthConfig.load(config_path)
        if not config.access_token or not config.refresh_token:
            if require:
                raise AuthExpired(
                    "You are not logged in. Run 'bootdev-starters login' first."
                )
            return None
        return cls(config)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Session:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _adopt(self, config: AuthConfig) -> None:
        self.config = config
        self.access_token = config.access_token
        self.refresh_token = config.refresh_token
        self.last_refresh = config.last_refresh
        self.api_url = config.api_url

    def ensure_fresh(self) -> bool:
        """Refresh tokens older than 55 minutes, like the official CLI."""
        if not self.refresh_token:
            return False
        if self.access_token and self.last_refresh >= time.time() - REFRESH_INTERVAL_SECONDS:
            return True
        return self.refresh_tokens()

    def refresh_tokens(self) -> bool:
        """Refresh under a file lock, adopting another process's rotation."""
        if not self.refresh_token:
            return False
        with config_lock(self.config.path):
            disk = AuthConfig.load(self.config.path)
            disk_refresh = disk.data.get("refresh_token", "")
            # Another process (or the official CLI) already rotated the tokens.
            if isinstance(disk_refresh, str) and disk_refresh and disk_refresh != self.refresh_token:
                if disk.access_token:
                    self._adopt(disk)
                    return True
                return False
            if not isinstance(disk_refresh, str) or not disk_refresh:
                return False

            try:
                response = self._client.post(
                    self.api_url + "/v1/auth/refresh",
                    headers={"X-Refresh-Token": self.refresh_token},
                )
            except httpx.HTTPError as error:
                self.last_error = str(error)
                return False
            if response.status_code != 200:
                self.last_error = f"HTTP {response.status_code}"
                return False
            tokens = response.json()
            access = tokens.get("access_token") if isinstance(tokens, dict) else None
            refresh = tokens.get("refresh_token") if isinstance(tokens, dict) else None
            if not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh:
                self.last_error = "invalid refresh response"
                return False

            current = AuthConfig.load(self.config.path)
            current_refresh = current.data.get("refresh_token", "")
            if isinstance(current_refresh, str) and current_refresh and current_refresh != disk_refresh:
                self._adopt(current)
                return True

            current.data["access_token"] = access
            current.data["refresh_token"] = refresh
            current.data["last_refresh"] = int(time.time())
            current.save()
            self._adopt(current)
            return True

    def _send(
        self,
        method: str,
        path: str,
        *,
        json_body: object | None,
        params: dict[str, str] | None,
        timeout: float,
    ) -> httpx.Response:
        url = path if path.startswith(("http://", "https://")) else self.api_url + path
        return self._client.request(
            method,
            url,
            headers={"Authorization": f"Bearer {self.access_token}"},
            json=json_body,
            params=params,
            timeout=timeout,
        )

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: object | None = None,
        params: dict[str, str] | None = None,
        timeout: float = 30.0,
    ) -> object:
        self.ensure_fresh()
        response = self._send(
            method, path, json_body=json_body, params=params, timeout=timeout
        )
        if response.status_code == 401:
            if not self.refresh_tokens():
                raise AuthExpired(
                    "Your Boot.dev session expired. "
                    "Run 'bootdev-starters login' to sign in again."
                )
            response = self._send(
                method, path, json_body=json_body, params=params, timeout=timeout
            )
            if response.status_code == 401:
                raise AuthExpired(
                    "Your Boot.dev session expired. "
                    "Run 'bootdev-starters login' to sign in again."
                )
        if response.status_code == 402:
            raise MembershipRequired(
                "An active Boot.dev membership is required for this action. "
                "See https://boot.dev/pricing"
            )
        if response.status_code == 403:
            body = response.text.lower()
            if "not a member" in body:
                raise MembershipRequired(
                    "An active Boot.dev membership is required for this lesson. "
                    "See https://boot.dev/pricing"
                )
            if "solution" in body:
                raise RuntimeError(
                    "The solution for this lesson is locked. "
                    "Complete the lesson on Boot.dev first."
                )
        if response.status_code >= 400:
            raise HTTPError(
                f"Boot.dev returned HTTP {response.status_code}: {error_message(response)}",
                status_code=response.status_code,
                body=response.text,
            )
        if not response.content:
            return None
        try:
            return response.json()
        except ValueError as error:
            raise RuntimeError("Unexpected non-JSON response from Boot.dev") from error
