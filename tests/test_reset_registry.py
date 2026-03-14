from __future__ import annotations

from unittest.mock import patch

from app.application import BacktestApplication
from core.reset_registry import register_reset_callback, reset_all, unregister_reset_callback


def test_reset_all_runs_registered_callbacks_in_name_order():
    seen: list[str] = []

    register_reset_callback("z_test_reset_registry", lambda: seen.append("z"))
    register_reset_callback("a_test_reset_registry", lambda: seen.append("a"))
    try:
        reset_all(load_defaults=False)
    finally:
        unregister_reset_callback("a_test_reset_registry")
        unregister_reset_callback("z_test_reset_registry")

    assert seen == ["a", "z"]


def test_application_reset_global_state_uses_registry():
    app = BacktestApplication()

    with patch("app.application.reset_all") as mock_reset_all:
        app._reset_global_state()

    mock_reset_all.assert_called_once_with()
