from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from web.server_runtime import serve_web_app


class _FakeApp:
    def __init__(self) -> None:
        self.run_kwargs: dict[str, object] | None = None

    def run(self, **kwargs: object) -> None:
        self.run_kwargs = kwargs


def test_development_mode_is_loopback_only_and_disables_reloader() -> None:
    app = _FakeApp()

    serve_web_app(
        app,
        event_logger=lambda *_args, **_kwargs: None,
        environ={"WEB_HOST": "127.0.0.1", "WEB_PORT": "5100", "WEB_DEBUG": "1"},
    )

    assert app.run_kwargs == {
        "host": "127.0.0.1",
        "port": 5100,
        "debug": True,
        "use_reloader": False,
    }


def test_development_mode_rejects_non_loopback_bind() -> None:
    with pytest.raises(RuntimeError, match="only supports a loopback"):
        serve_web_app(
            _FakeApp(),
            event_logger=lambda *_args, **_kwargs: None,
            environ={"WEB_HOST": "0.0.0.0"},
        )


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ({"WEB_DEBUG": "1"}, "WEB_DEBUG must be disabled"),
        ({"WEB_ADMIN_TOKEN": "short"}, "at least 32 characters"),
    ],
)
def test_production_mode_fails_closed(extra: dict[str, str], message: str) -> None:
    environ = {
        "WEB_SERVE_MODE": "production",
        "WEB_ADMIN_TOKEN": "x" * 32,
        **extra,
    }
    with pytest.raises(RuntimeError, match=message):
        serve_web_app(
            _FakeApp(),
            event_logger=lambda *_args, **_kwargs: None,
            environ=environ,
        )


@pytest.mark.parametrize(
    ("public_origin", "message"),
    [
        ("https://console.example/path", "absolute HTTP\\(S\\) origin"),
        ("https://user:secret@console.example", "absolute HTTP\\(S\\) origin"),
        ("http://console.example", "must use HTTPS"),
    ],
)
def test_production_mode_validates_public_origin(public_origin: str, message: str) -> None:
    with pytest.raises(RuntimeError, match=message):
        serve_web_app(
            _FakeApp(),
            event_logger=lambda *_args, **_kwargs: None,
            environ={
                "WEB_SERVE_MODE": "production",
                "WEB_ADMIN_TOKEN": "x" * 32,
                "WEB_PUBLIC_ORIGIN": public_origin,
            },
        )


def test_production_mode_uses_single_thread_waitress(monkeypatch: pytest.MonkeyPatch) -> None:
    observed: dict[str, object] = {}
    events: list[tuple[tuple[object, ...], dict[str, object]]] = []
    monkeypatch.setitem(
        sys.modules,
        "waitress",
        SimpleNamespace(serve=lambda app, **kwargs: observed.update(app=app, **kwargs)),
    )
    app = _FakeApp()

    serve_web_app(
        app,
        event_logger=lambda *args, **kwargs: events.append((args, kwargs)),
        environ={
            "WEB_SERVE_MODE": "production",
            "WEB_HOST": "127.0.0.1",
            "WEB_PORT": "5200",
            "WEB_ADMIN_TOKEN": "x" * 32,
            "WEB_PUBLIC_ORIGIN": "https://console.example",
        },
    )

    assert observed == {
        "app": app,
        "host": "127.0.0.1",
        "port": 5200,
        "threads": 1,
        "clear_untrusted_proxy_headers": True,
    }
    assert events[-1][1]["public_origin"] == "https://console.example"
