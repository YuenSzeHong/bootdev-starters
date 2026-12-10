"""HTTP helpers built on httpx."""

from __future__ import annotations

import httpx

from .config import USER_AGENT


class HTTPError(RuntimeError):
    """An HTTP response with a non-success status code."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        body: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.body = body


class AuthExpired(RuntimeError):
    """Credentials are missing or no longer valid."""


class MembershipRequired(RuntimeError):
    """The account needs an active membership for this action."""


def error_message(response: httpx.Response) -> str:
    """Prefer Boot.dev's ``{"error": ...}`` message over the raw body."""
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        for key in ("error", "message"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    body = response.text.strip()
    return body[:300] if body else response.reason_phrase


def parse_json(response: httpx.Response) -> object:
    """Return JSON, or raise a typed error for non-success responses."""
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


def request_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: object | None = None,
    params: dict[str, str] | None = None,
    timeout: float = 30.0,
) -> object:
    request_headers = {"User-Agent": USER_AGENT, **(headers or {})}
    try:
        response = httpx.request(
            method,
            url,
            headers=request_headers,
            json=json_body,
            params=params,
            timeout=timeout,
            follow_redirects=True,
        )
    except httpx.HTTPError as error:
        raise RuntimeError(f"Could not reach Boot.dev: {error}") from error
    return parse_json(response)


def fetch_json(url: str) -> object:
    try:
        response = httpx.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=30.0,
            follow_redirects=True,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        raise RuntimeError(
            f"Boot.dev returned HTTP {error.response.status_code} for {url}"
        ) from error
    except httpx.HTTPError as error:
        raise RuntimeError(f"Could not reach Boot.dev: {error}") from error
    return response.json()


def post_json(url: str, payload: dict, headers: dict[str, str]) -> dict:
    request_headers = {"Content-Type": "application/json", **headers}
    try:
        response = httpx.post(
            url,
            json=payload,
            headers=request_headers,
            timeout=120.0,
            follow_redirects=True,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        raise RuntimeError(
            f"LLM provider returned HTTP {error.response.status_code}"
        ) from error
    except httpx.HTTPError as error:
        raise RuntimeError(f"Could not reach LLM provider: {error}") from error
    result = response.json()
    if not isinstance(result, dict):
        raise RuntimeError("Unexpected response from LLM provider")
    return result
