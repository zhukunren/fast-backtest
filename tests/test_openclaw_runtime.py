from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from integrations.openclaw import runtime as openclaw_runtime
from integrations.deprecated_compatibility import build_deprecation_metadata
from tests_support.run_result_factory import curve_result, signal_artifacts


pytestmark = pytest.mark.unit


def test_scaffold_strategy_module_creates_generated_file(tmp_path, monkeypatch) -> None:
    template_path = tmp_path / "template.py"
    template_path.write_text("# template\n", encoding="utf-8")

    monkeypatch.setitem(openclaw_runtime.TEMPLATE_PATHS, "basic", template_path)
    monkeypatch.setattr(openclaw_runtime, "ROOT", tmp_path)

    result = openclaw_runtime.scaffold_strategy_module("demo_alpha", template_name="basic")

    assert result["ok"] is True
    assert result["action"] == "created"
    assert result["module"] == "strategy_library.generated.openclaw_demo_alpha"
    assert Path(result["path"]).read_text(encoding="utf-8") == "# template\n"


def test_run_validation_returns_machine_readable_summary(monkeypatch, tmp_path) -> None:
    report_root = tmp_path / "validation_output"

    class _ServiceStub:
        @staticmethod
        def load_protocol(path):
            return path

        def run(self, *, base_cfg, module, protocol, output_root=None):
            _ = base_cfg, protocol, output_root
            return {
                "output_root": str(report_root),
                "summary": {"passed": True, "decision": "promote"},
                "module": module,
            }

    monkeypatch.setattr(
        openclaw_runtime,
        "_load_validation_deps",
        lambda: (lambda reload=False: "cfg", _ServiceStub),
    )

    result = openclaw_runtime.run_validation("strategy_library.generated.openclaw_demo")

    assert result["ok"] is True
    assert result["decision"] == "promote"
    assert result["json_report"].endswith("validation_report.json")


def test_run_validation_suppresses_console_noise(monkeypatch, capsys, tmp_path) -> None:
    report_root = tmp_path / "validation_output"

    class _ServiceStub:
        @staticmethod
        def load_protocol(path):
            return path

        def run(self, *, base_cfg, module, protocol, output_root=None):
            _ = base_cfg, module, protocol, output_root
            print("noisy validation output")
            return {
                "output_root": str(report_root),
                "summary": {"passed": True, "decision": "promote"},
                "module": "strategy_library.generated.openclaw_demo",
            }

    monkeypatch.setattr(
        openclaw_runtime,
        "_load_validation_deps",
        lambda: (lambda reload=False: "cfg", _ServiceStub),
    )

    result = openclaw_runtime.run_validation("strategy_library.generated.openclaw_demo")

    assert result["ok"] is True
    assert capsys.readouterr().out == ""


def test_run_backtest_summarizes_successful_outcome(monkeypatch) -> None:
    net_value_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "sum_net_value": [1.0, 1.05],
        }
    )
    summary_df = pd.DataFrame({"metric": ["return"], "value": [0.05]})
    run_result = curve_result(
        equity_curve=net_value_df,
        decision_artifacts=signal_artifacts(backtest_summary_df=summary_df),
        timings_sec={"pipeline": 0.12},
    )

    outcome = SimpleNamespace(
        ctx=SimpleNamespace(
            run_id="run-123",
            meta={"extra": {"status": "completed"}},
            tag_log_path=Path("output/logs/backtest_run-123.log"),
            run_meta_dir=Path("output/run_meta"),
        ),
        result=run_result,
    )

    monkeypatch.setattr(
        openclaw_runtime,
        "_load_backtest_deps",
        lambda: (
            lambda reload=False: "cfg",
            lambda *args, **kwargs: outcome,
            lambda meta, default="": str((meta or {}).get("extra", {}).get("reason") or default),
            lambda meta, default="": str((meta or {}).get("extra", {}).get("status") or default),
        ),
    )
    result = openclaw_runtime.run_backtest(
        "strategy_library.generated.openclaw_demo",
        start_time="20240101",
        end_time="20240131",
    )

    assert result["ok"] is True
    assert result["run_id"] == "run-123"
    assert result["final_net_value"] == 1.05
    assert result["net_value_rows"] == 2
    assert result["summary_preview"][0]["metric"] == "return"


def test_run_backtest_suppresses_console_noise(monkeypatch, capsys) -> None:
    net_value_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "sum_net_value": [1.0],
        }
    )
    outcome = SimpleNamespace(
        ctx=SimpleNamespace(
            run_id="run-noise",
            meta={"extra": {"status": "completed"}},
            tag_log_path=Path("output/logs/backtest_run-noise.log"),
            run_meta_dir=Path("output/run_meta"),
        ),
        result=curve_result(equity_curve=net_value_df),
    )

    def _noisy_session(*args, **kwargs):
        _ = args, kwargs
        print("noisy backtest output")
        return outcome

    monkeypatch.setattr(
        openclaw_runtime,
        "_load_backtest_deps",
        lambda: (
            lambda reload=False: "cfg",
            _noisy_session,
            lambda meta, default="": str((meta or {}).get("extra", {}).get("reason") or default),
            lambda meta, default="": str((meta or {}).get("extra", {}).get("status") or default),
        ),
    )

    result = openclaw_runtime.run_backtest(
        "strategy_library.generated.openclaw_demo",
        start_time="20240101",
        end_time="20240131",
    )

    assert result["ok"] is True
    assert capsys.readouterr().out == ""


def test_emit_json_prints_ascii_json(capsys) -> None:
    openclaw_runtime.emit_json({"ok": True, "value": 1})
    payload = json.loads(capsys.readouterr().out)

    assert payload == {
        "ok": True,
        "value": 1,
        "deprecation": build_deprecation_metadata(),
    }
