"""Shared client and credential handling for the official TuShare API."""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from functools import partial
from typing import TypeVar

import pandas as pd
import requests

from core.exceptions import DataSourceError

_ClientT = TypeVar("_ClientT")
_API_URL = "https://api.tushare.pro"


def redact_tushare_error(error: object, *, token: object = "") -> str:
    """Remove credentials from SDK/vendor error text before logging it."""

    text = str(error)
    token_text = str(token or "").strip()
    if token_text:
        text = text.replace(token_text, "<redacted>")
    return re.sub(r"(?i)((?:传过来的是|token\s*[=:：])\s*)[A-Za-z0-9._-]+", r"\1<redacted>", text)


def require_tushare_token(token: object, *, source: str = "TuShare") -> str:
    """Reject empty credentials before the SDK can fall back to ``~/tk.csv``."""

    value = str(token or "").strip()
    if not value:
        raise DataSourceError(
            f"{source} token 未配置；请通过配置或 TUSHARE_TOKEN/TS_TOKEN 显式提供，禁止读取用户目录下的 tk.csv。"
        )
    return value


def resolve_required_tushare_token(
    *, cfg: object | None = None, config_loader: Callable[[], object] | None = None
) -> str:
    """Resolve an environment token first, then configured values, fail closed."""

    for env_name in ("TUSHARE_TOKEN", "TS_TOKEN"):
        env_token = str(os.environ.get(env_name) or "").strip()
        if env_token:
            return env_token

    target = cfg
    token = getattr(getattr(target, "tushare", None), "token", "") if target is not None else ""
    if not str(token or "").strip() and config_loader is not None:
        target = config_loader()
        token = getattr(getattr(target, "tushare", None), "token", "")
    return require_tushare_token(token)


class _TushareClient:
    def __init__(self, token: str, timeout: float) -> None:
        self._token = token
        self._timeout = timeout

    def query(self, api_name: str, fields: str = "", **params: object) -> pd.DataFrame:
        payload = {"api_name": api_name, "token": self._token, "params": params, "fields": fields}
        try:
            response = requests.post(_API_URL, json=payload, timeout=self._timeout, allow_redirects=False)
        except requests.RequestException as exc:
            message = redact_tushare_error(exc, token=self._token)
            raise DataSourceError(f"TuShare {api_name} request failed: {message}") from None

        # HTTP errors must not look like successful empty queries or terminal pages.
        if not 200 <= response.status_code < 300:
            raise DataSourceError(f"TuShare {api_name} HTTP {response.status_code}")
        try:
            result = response.json()
        except ValueError:
            raise DataSourceError(f"TuShare {api_name} returned invalid JSON") from None
        if not isinstance(result, dict) or type(result.get("code")) is not int:
            raise DataSourceError(f"TuShare {api_name} response has no valid API status code")
        code = result["code"]
        if code != 0:
            message = redact_tushare_error(result.get("msg") or "request failed", token=self._token)
            raise DataSourceError(f"TuShare {api_name} API {code}: {message}")
        data = result.get("data")
        columns = data.get("fields") if isinstance(data, dict) else None
        rows = data.get("items") if isinstance(data, dict) else None
        if not isinstance(columns, list) or not isinstance(rows, list):
            raise DataSourceError(f"TuShare {api_name} response has no valid fields or items")
        if any(not isinstance(column, str) for column in columns) or len(set(columns)) != len(columns):
            raise DataSourceError(f"TuShare {api_name} returned invalid field names")
        if any(not isinstance(row, list) or len(row) != len(columns) for row in rows):
            raise DataSourceError(f"TuShare {api_name} returned a row with invalid field count")
        return pd.DataFrame(rows, columns=columns)

    def __getattr__(self, name: str) -> Callable[..., pd.DataFrame]:
        if name.startswith("_"):
            raise AttributeError(name)
        return partial(self.query, name)


def create_tushare_client(token: object, *, timeout: float | None = None) -> _TushareClient:
    """Create a client for TuShare's official HTTPS API with an explicit token."""
    return _TushareClient(require_tushare_token(token), float(timeout) if timeout is not None else 30.0)


def create_tushare_client_from_factory(factory: Callable[..., _ClientT], token: object, **kwargs: object) -> _ClientT:
    """Create a client from an SDK factory without permitting implicit auth."""

    token_text = require_tushare_token(token)
    try:
        client = factory(token=token_text, **kwargs)
    except Exception as exc:
        message = redact_tushare_error(exc, token=token_text)
        raise DataSourceError(f"TuShare client 初始化失败: {message}") from None
    return client


__all__ = [
    "create_tushare_client",
    "create_tushare_client_from_factory",
    "redact_tushare_error",
    "require_tushare_token",
    "resolve_required_tushare_token",
]
