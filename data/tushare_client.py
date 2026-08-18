"""Shared Tushare relay configuration."""
from __future__ import annotations

import os
from typing import TypeVar


DEFAULT_TUSHARE_HTTP_URL = "https://t.xiaodefa.top/"
TUSHARE_HTTP_URL_ENV = "TUSHARE_HTTP_URL"

_ClientT = TypeVar("_ClientT")


def resolve_tushare_http_url(http_url: str | None = None) -> str:
    """Resolve the relay URL, allowing an explicit environment override."""
    explicit = str(http_url or "").strip()
    if explicit:
        return explicit
    from_env = str(os.environ.get(TUSHARE_HTTP_URL_ENV) or "").strip()
    return from_env or DEFAULT_TUSHARE_HTTP_URL


def configure_tushare_client(
    client: _ClientT,
    *,
    http_url: str | None = None,
) -> _ClientT:
    """Point one Tushare ``DataApi`` client at the configured relay."""
    setattr(client, "_DataApi__http_url", resolve_tushare_http_url(http_url))
    return client


__all__ = [
    "DEFAULT_TUSHARE_HTTP_URL",
    "TUSHARE_HTTP_URL_ENV",
    "configure_tushare_client",
    "resolve_tushare_http_url",
]
