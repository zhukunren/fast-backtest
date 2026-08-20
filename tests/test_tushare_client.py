from __future__ import annotations

import ast
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.exceptions import DataSourceError
from data.tushare_client import (
    DEFAULT_TUSHARE_HTTP_URL,
    configure_tushare_client,
    create_tushare_client_from_factory,
    redact_tushare_error,
    require_tushare_token,
    resolve_required_tushare_token,
    resolve_tushare_http_url,
)


def test_configure_tushare_client_uses_default_relay(monkeypatch) -> None:
    monkeypatch.delenv("TUSHARE_HTTP_URL", raising=False)
    client = SimpleNamespace()

    configured = configure_tushare_client(client)

    assert configured is client
    assert client._DataApi__http_url == DEFAULT_TUSHARE_HTTP_URL


def test_configure_tushare_client_honors_environment_override(monkeypatch) -> None:
    monkeypatch.setenv("TUSHARE_HTTP_URL", "https://relay.example/dataapi")
    client = SimpleNamespace()

    configure_tushare_client(client)

    assert client._DataApi__http_url == "https://relay.example/dataapi"


def test_explicit_tushare_http_url_precedes_environment(monkeypatch) -> None:
    monkeypatch.setenv("TUSHARE_HTTP_URL", "https://environment.example/")

    assert resolve_tushare_http_url("https://explicit.example/") == "https://explicit.example/"


@pytest.mark.parametrize("token", [None, "", "   "])
def test_tushare_token_is_required_before_sdk_factory_call(token) -> None:
    calls: list[object] = []

    def factory(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace()

    with pytest.raises(DataSourceError, match="tk.csv"):
        create_tushare_client_from_factory(factory, token)

    assert calls == []


def test_empty_cfg_token_uses_explicit_config_loader() -> None:
    token = resolve_required_tushare_token(
        cfg=SimpleNamespace(tushare=SimpleNamespace(token="")),
        config_loader=lambda: SimpleNamespace(tushare=SimpleNamespace(token="loader-token")),
    )

    assert token == "loader-token"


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
    root = Path(__file__).resolve().parents[1]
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
        source_root = root / source_root_name
        for current, dirnames, filenames in os.walk(
            source_root,
            topdown=True,
            onerror=lambda exc: walk_errors.append(str(exc)),
        ):
            current_path = Path(current)
            excluded = {"__pycache__", "tests"}
            if current_path == root / "web":
                excluded.add("data")
            dirnames[:] = sorted(
                (
                    name
                    for name in dirnames
                    if name.casefold() not in excluded
                    and not name.casefold().startswith(".pytest_tmp")
                ),
                key=str.casefold,
            )
            for filename in sorted(filenames, key=str.casefold):
                if filename.casefold().endswith(".py"):
                    relative_paths.append(
                        (current_path / filename).relative_to(root).as_posix()
                    )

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
