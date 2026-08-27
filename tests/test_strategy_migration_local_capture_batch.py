from __future__ import annotations

from tools.strategy_migration_local_capture_batch import _json_output, _module_for_owner, _safe_name, _source_for_owner


def test_local_batch_scope_and_name_are_deterministic() -> None:
    assert _module_for_owner("strategy_library/generated/demo.py") == "strategy_library.generated.demo"
    assert _module_for_owner("web/strategy_library/demo/strategy.py") == "web.strategy_library.demo.strategy"
    assert _source_for_owner("web/strategy_library/demo/strategy.py") is None
    assert _safe_name(2, "strategy_library/generated/demo.py") == "002_strategy_library_generated_demo"


def test_local_batch_parses_pretty_json_output() -> None:
    assert _json_output('{\n  "status": "captured",\n  "owner": "demo.py"\n}\n') == {
        "status": "captured",
        "owner": "demo.py",
    }


def test_local_batch_parses_warning_before_pretty_json() -> None:
    output = '[WARN] fixture warning\n{\n  "status": "captured",\n  "owner": "demo.py"\n}\n'
    assert _json_output(output)["status"] == "captured"
