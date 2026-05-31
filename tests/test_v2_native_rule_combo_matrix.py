from __future__ import annotations

from pathlib import Path

from tools import v2_native_rule_combo_matrix as tool


def test_v2_native_rule_combo_matrix_runs_default_rule_modules(monkeypatch, tmp_path: Path) -> None:
    calls: list[dict[str, object]] = []

    def _fake_run_real_matrix(**kwargs):
        calls.append(dict(kwargs))
        rule_module = str(kwargs["v2_rule_module"])
        policy = rule_module.rsplit(".", 1)[-1].removeprefix("v2_rule_").removesuffix("_template")
        return {
            "summary": {
                "case_count": 1,
                "v2_blockers": 0,
                "engine_failures": 0,
            },
            "cases": [
                {
                    "case_id": f"case_{policy}",
                    "start_time": "20250101",
                    "end_time": "20250131",
                    "comparison": {"classification": "v2_only_completed"},
                    "runs": {
                        "v2": {
                            "status": "completed",
                            "stage_diagnostics": {
                                "intent_count": 10,
                                "order_count": 2,
                                "fill_count": 2,
                                "rejection_count": 1,
                                "compiled_rule_audit_manifest": {
                                    "portfolio_policy": {"policy": policy},
                                },
                                "stage_timings_sec": {
                                    "v2_native_total_sec": 1.5,
                                    "v2_native_run_engine_sec": 0.5,
                                },
                                "v2_native_price_frame_source": "panel:auto",
                                "v2_native_price_frame_loaded_count": 3,
                                "v2_native_price_frame_skipped_count": 1,
                                "v2_native_price_frame_panel_rows": 100,
                            },
                        },
                    },
                }
            ],
        }

    monkeypatch.setattr(tool, "run_real_matrix", _fake_run_real_matrix)

    payload = tool.run_combo_matrix(output_dir=tmp_path)

    assert payload["strategy"] == tool.DEFAULT_STRATEGY
    assert payload["rule_modules"] == list(tool.DEFAULT_RULE_MODULES)
    assert payload["summary"] == {
        "rule_count": 7,
        "completed_rule_count": 7,
        "failed_rule_count": 0,
        "case_count": 7,
        "total_orders": 14,
        "total_fills": 14,
        "total_rejections": 7,
    }
    assert len(calls) == 7
    assert calls[0]["engines"] == ("v2",)
    assert calls[0]["windows"] == tool.DEFAULT_WINDOWS
    assert calls[0]["strategy"] == tool.DEFAULT_STRATEGY
    assert payload["rules"][0]["cases"][0]["price_frame_source"] == "panel:auto"


def test_v2_native_rule_combo_matrix_exit_code_fails_when_any_rule_fails() -> None:
    assert tool.matrix_exit_code_for_combo({"failed_rule_count": 0}) == 0
    assert tool.matrix_exit_code_for_combo({"failed_rule_count": 1}) == 1
