"""Tushare SDK endpoint configuration for Web runtime entry points."""
from __future__ import annotations

import os
from collections.abc import Mapping
from urllib.parse import urlsplit


TUSHARE_HTTP_URL_ENV = "TUSHARE_HTTP_URL"


def normalize_tushare_http_url(value: object) -> str:
    """Validate and normalize a Tushare-compatible DataApi base URL."""
    raw_url = str(value or "").strip()
    if not raw_url:
        raise ValueError(f"{TUSHARE_HTTP_URL_ENV} must not be empty")
    if any(character.isspace() for character in raw_url):
        raise ValueError(f"{TUSHARE_HTTP_URL_ENV} must not contain whitespace")

    try:
        parsed = urlsplit(raw_url)
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"{TUSHARE_HTTP_URL_ENV} is not a valid URL") from exc

    if parsed.scheme.casefold() not in {"http", "https"} or not parsed.hostname:
        raise ValueError(f"{TUSHARE_HTTP_URL_ENV} must be an absolute HTTP(S) URL")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError(f"{TUSHARE_HTTP_URL_ENV} must not contain credentials")
    if parsed.query or parsed.fragment:
        raise ValueError(f"{TUSHARE_HTTP_URL_ENV} must not contain a query or fragment")
    if port is not None and not 1 <= port <= 65535:
        raise ValueError(f"{TUSHARE_HTTP_URL_ENV} contains an invalid port")

    return raw_url.rstrip("/")


def configure_tushare_http_url(
    environ: Mapping[str, str] | None = None,
) -> str | None:
    """Apply the configured endpoint to every subsequently created DataApi client."""
    env = os.environ if environ is None else environ
    raw_url = str(env.get(TUSHARE_HTTP_URL_ENV) or "").strip()
    if not raw_url:
        return None

    http_url = normalize_tushare_http_url(raw_url)
    try:
        from tushare.pro.client import DataApi
    except Exception as exc:
        raise RuntimeError(f"Tushare import failed while applying {TUSHARE_HTTP_URL_ENV}: {exc}") from exc

    DataApi._DataApi__http_url = http_url
    return http_url


__all__ = [
    "TUSHARE_HTTP_URL_ENV",
    "configure_tushare_http_url",
    "normalize_tushare_http_url",
]
