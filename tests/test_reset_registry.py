from __future__ import annotations

from unittest.mock import patch

import pytest

from core.reset_registry import (
    _list_sorted_reset_callback_names,
    _resolve_registered_reset_callback_items,
    get_reset_callback,
    list_reset_callbacks,
    register_reset_callback,
    reset_all,
    run_reset_callbacks,
    unregister_reset_callback,
)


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


def test_list_reset_callbacks_loads_defaults_by_default():
    with patch("core.reset_registry._ensure_default_reset_callbacks_loaded") as mock_load_defaults:
        list_reset_callbacks()

    mock_load_defaults.assert_called_once_with()


def test_run_reset_callbacks_resolves_by_name():
    seen: list[str] = []

    register_reset_callback("test_reset_registry.named", lambda: seen.append("named"))
    try:
        callback = get_reset_callback("test_reset_registry.named", load_defaults=False)
        assert callback is not None
        executed = run_reset_callbacks(["test_reset_registry.named"], load_defaults=False)
    finally:
        unregister_reset_callback("test_reset_registry.named")

    assert executed == ("test_reset_registry.named",)
    assert seen == ["named"]


def test_run_reset_callbacks_reports_available_names_for_unknown_callback():
    register_reset_callback("test_reset_registry.known", lambda: None)
    try:
        with pytest.raises(KeyError) as exc_info:
            run_reset_callbacks(
                ["test_reset_registry.missing"],
                load_defaults=False,
            )
    finally:
        unregister_reset_callback("test_reset_registry.known")

    text = str(exc_info.value)
    assert "test_reset_registry.missing" in text
    assert "test_reset_registry.known" in text


def test_run_reset_callbacks_accepts_single_name_string():
    seen: list[str] = []

    register_reset_callback("test_reset_registry.single", lambda: seen.append("single"))
    try:
        executed = run_reset_callbacks("test_reset_registry.single", load_defaults=False)
    finally:
        unregister_reset_callback("test_reset_registry.single")

    assert executed == ("test_reset_registry.single",)
    assert seen == ["single"]


def test_list_sorted_reset_callback_names_uses_casefold_order():
    register_reset_callback("z_test_reset_registry.casefold", lambda: None)
    register_reset_callback("A_test_reset_registry.casefold", lambda: None)
    try:
        names = _list_sorted_reset_callback_names()
    finally:
        unregister_reset_callback("A_test_reset_registry.casefold")
        unregister_reset_callback("z_test_reset_registry.casefold")

    assert names.index("A_test_reset_registry.casefold") < names.index("z_test_reset_registry.casefold")


def test_resolve_registered_reset_callback_items_preserves_requested_order():
    seen: list[str] = []

    register_reset_callback("test_reset_registry.first", lambda: seen.append("first"))
    register_reset_callback("test_reset_registry.second", lambda: seen.append("second"))
    try:
        items = _resolve_registered_reset_callback_items(
            ("test_reset_registry.second", "test_reset_registry.first")
        )
        for _name, callback in items:
            callback()
    finally:
        unregister_reset_callback("test_reset_registry.first")
        unregister_reset_callback("test_reset_registry.second")

    assert tuple(name for name, _callback in items) == (
        "test_reset_registry.second",
        "test_reset_registry.first",
    )
    assert seen == ["second", "first"]
