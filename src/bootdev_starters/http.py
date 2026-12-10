"""HTTP helpers built on httpx."""

from __future__ import annotations

import httpx

from .config import USER_AGENT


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
