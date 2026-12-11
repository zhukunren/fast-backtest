from __future__ import annotations

import ast
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.exceptions import DataSourceError
from data import tushare_client
from data.tushare_client import (
    create_tushare_client,
    create_tushare_client_from_factory,
    redact_tushare_error,
    require_tushare_token,
    resolve_required_tushare_token,
)


@pytest.mark.parametrize("items", [[], [["000001.SZ", "20261106"]]])
def test_https_query_preserves_parameters_and_successful_items(monkeypatch, items) -> None:
    def post(url, *, json, timeout, allow_redirects):
        assert url == "https://api.tushare.pro"
        assert json == {
            "api_name": "daily",
            "token": "test-token",
            "params": {"trade_date": "20261106", "limit": 6000, "offset": 0},
            "fields": "ts_code,trade_date",
        }
        assert timeout == 12.5
        assert allow_redirects is False
        return SimpleNamespace(
            status_code=200, json=lambda: {"code": 0, "data": {"fields": ["ts_code", "trade_date"], "items": items}}
        )

    monkeypatch.setattr(tushare_client.requests, "post", post)
    frame = create_tushare_client("test-token", timeout=12.5).daily(
        trade_date="20261106", fields="ts_code,trade_date", limit=6000, offset=0
    )
    assert list(frame.columns) == ["ts_code", "trade_date"]
    assert frame.values.tolist() == items


@pytest.mark.parametrize("status", [307, 502])
def test_http_error_is_not_an_empty_tushare_result(monkeypatch, status) -> None:
    monkeypatch.setattr(tushare_client.requests, "post", lambda *a, **kw: SimpleNamespace(status_code=status))
    with pytest.raises(DataSourceError, match=f"TuShare daily HTTP {status}"):
        create_tushare_client("test-token").daily(trade_date="20261106")


def test_tushare_error_preserves_api_code_and_redacts_token(monkeypatch) -> None:
    response = SimpleNamespace(status_code=200, json=lambda: {"code": 2002, "msg": "permission denied: test-token"})
    monkeypatch.setattr(tushare_client.requests, "post", lambda *a, **kw: response)
    with pytest.raises(DataSourceError, match=r"API 2002: permission denied: <redacted>"):
        create_tushare_client("test-token").daily(trade_date="20261106")


def test_factory_uses_sdk_default_endpoint_without_mutating_client() -> None:
    client = SimpleNamespace()

    configured = create_tushare_client_from_factory(lambda **kwargs: client, "token-a")

    assert configured is client
    assert not hasattr(client, "_DataApi__http_url")


@pytest.mark.parametrize("token", [None, "", "   "])
def test_tushare_token_is_required_before_sdk_factory_call(token) -> None:
    calls: list[object] = []

    def factory(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace()

    with pytest.raises(DataSourceError, match="tk.csv"):
        create_tushare_client_from_factory(factory, token)

    assert calls == []


def test_empty_cfg_token_uses_explicit_config_loader(monkeypatch) -> None:
    monkeypatch.delenv("TUSHARE_TOKEN", raising=False)
    monkeypatch.delenv("TS_TOKEN", raising=False)

    token = resolve_required_tushare_token(
        cfg=SimpleNamespace(tushare=SimpleNamespace(token="")),
        config_loader=lambda: SimpleNamespace(tushare=SimpleNamespace(token="loader-token")),
    )

    assert token == "loader-token"


def test_environment_token_precedes_configured_token(monkeypatch) -> None:
    monkeypatch.setenv("TUSHARE_TOKEN", "environment-token")

    token = resolve_required_tushare_token(cfg=SimpleNamespace(tushare=SimpleNamespace(token="example-token")))

    assert token == "environment-token"


def test_tushare_factory_error_redacts_token_and_suppresses_cause() -> None:
    token = "fake-secret-token-123"

    def factory(**kwargs):
        raise RuntimeError(f"token={kwargs['token']}")

    with pytest.raises(DataSourceError) as exc_info:
        create_tushare_client_from_factory(factory, token)

    assert token not in str(exc_info.value)
    assert exc_info.value.__cause__ is None
    assert "<redacted>" in str(exc_info.value)
    assert redact_tushare_error(f"传过来的是{token}", token=token) == "传过来的是<redacted>"


def test_require_tushare_token_accepts_explicit_value() -> None:
    assert require_tushare_token(" token-a ") == "token-a"


def test_production_tushare_calls_never_use_sdk_credential_fallback() -> None:
    from core import package_source_path

    root = Path(__file__).resolve().parents[2]
    production_roots = (
        "app",
        "backtest",
        "config",
        "core",
        "data",
        "runtime_lifecycle",
        "strategies",
        "strategy_library",
        "tools",
        "trading",
        "web",
    )
    relative_paths: list[str] = []
    walk_errors: list[str] = []
    for source_root_name in sorted(production_roots, key=str.casefold):
        source_root = package_source_path(root, source_root_name)
        for current, dirnames, filenames in os.walk(
            source_root, topdown=True, onerror=lambda exc: walk_errors.append(str(exc))
        ):
            current_path = Path(current)
            excluded = {"__pycache__", "tests"}
            if current_path == root / "web":
                excluded.add("data")
            if "strategy_library" in current_path.relative_to(root).parts:
                excluded.add("web_cache")
            dirnames[:] = sorted(
                (
                    name
                    for name in dirnames
                    if name.casefold() not in excluded and not name.casefold().startswith(".pytest_tmp")
                ),
                key=str.casefold,
            )
            for filename in sorted(filenames, key=str.casefold):
                if filename.casefold().endswith(".py"):
                    relative_paths.append((current_path / filename).relative_to(root).as_posix())

    assert walk_errors == []
    violations: list[str] = []
    for relative in sorted(relative_paths, key=str.casefold):
        source = (root / relative).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=relative)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function_name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
            if function_name == "set_token":
                violations.append(f"{relative}:{node.lineno}:set_token")
            if function_name == "pro_api" and not node.args and not node.keywords:
                violations.append(f"{relative}:{node.lineno}:pro_api_without_token")
    assert violations == []
