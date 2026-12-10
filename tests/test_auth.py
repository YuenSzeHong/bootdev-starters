"""Tests for config discovery, atomic writes, and token refresh."""

from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from bootdev_starters.auth import (
    AuthConfig,
    Session,
    config_candidates,
    read_yaml,
    resolve_config_path,
    write_yaml,
)
from bootdev_starters.http import AuthExpired


class ConfigDiscoveryTests(unittest.TestCase):
    def test_candidates_prefer_xdg_then_legacy_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            home = root / "home"
            home.mkdir()
            xdg = root / "xdg"
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(xdg)}):
                candidates = config_candidates(home)
            self.assertEqual(
                candidates,
                [
                    xdg / "bootdev" / "config.yaml",
                    home / ".config" / "bootdev" / "config.yaml",
                    home / ".bootdev.yaml",
                ],
            )

    def test_resolve_uses_existing_legacy_file(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary) / "home"
            home.mkdir()
            legacy = home / ".bootdev.yaml"
            legacy.write_text("api_url: https://example.test\n", encoding="utf-8")
            with (
                patch.dict(os.environ, {"HOME": str(home)}),
                patch.dict(os.environ, {"XDG_CONFIG_HOME": ""}),
            ):
                self.assertEqual(resolve_config_path(), legacy)

    def test_env_and_flag_override_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            explicit = root / "explicit.yaml"
            from_env = root / "env.yaml"
            with patch.dict(os.environ, {"BOOTDEV_CONFIG": str(from_env)}):
                self.assertEqual(resolve_config_path(explicit), explicit)
                self.assertEqual(resolve_config_path(), from_env)


class ConfigWriteTests(unittest.TestCase):
    def test_write_is_private_and_preserves_unknown_keys(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "config.yaml"
            write_yaml(
                path,
                {
                    "access_token": "token",
                    "color": {"accent": "blue"},
                    "last_refresh": 1,
                },
            )
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            data = read_yaml(path)
            self.assertEqual(data["color"], {"accent": "blue"})
            self.assertEqual(data["access_token"], "token")

    def test_environment_beats_file_values(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "config.yaml"
            write_yaml(path, {"api_url": "https://file.test"})
            config = AuthConfig.load(path)
            with patch.dict(os.environ, {"BD_API_URL": "https://env.test"}):
                self.assertEqual(config.api_url, "https://env.test")


class SessionTests(unittest.TestCase):
    def _config(self, path: Path) -> AuthConfig:
        write_yaml(
            path,
            {
                "access_token": "old-access",
                "refresh_token": "old-refresh",
                "last_refresh": 0,
                "color": "blue",
            },
        )
        return AuthConfig.load(path)

    def test_anonymous_never_loads_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "config.yaml"
            self._config(path)
            with patch.dict(os.environ, {"BOOTDEV_CONFIG": str(path)}):
                self.assertIsNone(Session.open(anonymous=True))
                with self.assertRaises(AuthExpired):
                    Session.open(anonymous=True, require=True)

    def test_refresh_rotates_tokens_and_preserves_unknown_keys(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "config.yaml"
            config = self._config(path)

            def handler(request: httpx.Request) -> httpx.Response:
                self.assertEqual(request.headers["X-Refresh-Token"], "old-refresh")
                return httpx.Response(
                    200,
                    json={
                        "access_token": "new-access",
                        "refresh_token": "new-refresh",
                    },
                )

            with Session(
                config, transport=httpx.MockTransport(handler)
            ) as session:
                self.assertTrue(session.refresh_tokens())

            data = read_yaml(path)
            self.assertEqual(data["access_token"], "new-access")
            self.assertEqual(data["refresh_token"], "new-refresh")
            self.assertEqual(data["color"], "blue")
            self.assertGreater(data["last_refresh"], 0)

    def test_refresh_adopts_another_process_rotation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "config.yaml"
            config = self._config(path)

            def handler(request: httpx.Request) -> httpx.Response:
                raise AssertionError("rotation should be adopted without a request")

            session = Session(config, transport=httpx.MockTransport(handler))
            try:
                write_yaml(
                    path,
                    {
                        "access_token": "other-access",
                        "refresh_token": "other-refresh",
                        "last_refresh": 2,
                    },
                )
                self.assertTrue(session.refresh_tokens())
                self.assertEqual(session.access_token, "other-access")
                self.assertEqual(session.refresh_token, "other-refresh")
            finally:
                session.close()


if __name__ == "__main__":
    unittest.main()
