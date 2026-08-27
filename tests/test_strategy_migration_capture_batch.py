from __future__ import annotations

from pathlib import Path

from tools.strategy_migration_capture_batch import _json_tail, _module_for_owner, _safe_capture_name


def test_batch_owner_module_mapping_is_scope_safe() -> None:
    assert _module_for_owner("strategy_library/generated/demo.py") == "strategy_library.generated.demo"
    assert _module_for_owner("web/strategy_library/demo/strategy.py") is None
    assert _module_for_owner("../outside.py") is None


def test_batch_capture_names_are_deterministic_and_path_safe() -> None:
    name = _safe_capture_name(7, "strategy_library/generated/demo.py")
    assert name == "007_strategy_library_generated_demo"
    assert Path(name).name == name


def test_batch_parses_pretty_json_capture_output() -> None:
    assert _json_tail('{\n  "status": "captured",\n  "owner": "demo.py"\n}\n') == {
        "status": "captured",
        "owner": "demo.py",
    }
