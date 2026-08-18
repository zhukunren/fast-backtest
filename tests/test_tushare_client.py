from __future__ import annotations

from types import SimpleNamespace

from data.tushare_client import (
    DEFAULT_TUSHARE_HTTP_URL,
    configure_tushare_client,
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
