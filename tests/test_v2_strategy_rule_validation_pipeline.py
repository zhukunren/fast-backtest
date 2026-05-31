from __future__ import annotations

from pathlib import Path

from tools import v2_strategy_rule_validation_pipeline as tool


def test_v2_strategy_rule_validation_pipeline_runs_synthetic_only(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        tool,
        "run_signal_acceptance_matrix",
        lambda strategy: {
            "summary": {"case_count": 1, "completed": 1, "failed": 0, "total_intents": 2},
            "cases": [],
        },
    )
    monkeypatch.setattr(tool, "signal_exit_code", lambda summary: 0)
    monkeypatch.setattr(
        tool,
        "run_rule_validation_pipeline",
        lambda **kwargs: {
            "status": "completed",
            "rule_reference": kwargs["rule_module"],
            "rule_source": {"mode": "existing_module", "rule_module": kwargs["rule_module"]},
            "phases": {"synthetic_smoke": {"summary": {"orders": 1, "fills": 1, "rejections": 0}}},
            "artifacts": {},
        },
    )

    payload = tool.run_strategy_rule_validation_pipeline(
        signal_strategy="strategies.templates.v2_panel_strategy_template",
        rule_module="strategies.templates.v2_rule_topn_equal_weight_template",
        output_dir=tmp_path,
        skip_real=True,
    )

    assert payload["status"] == "completed"
    assert payload["strategy_reference"] == "strategies.templates.v2_panel_strategy_template"
    assert payload["rule_reference"] == "strategies.templates.v2_rule_topn_equal_weight_template"
    assert payload["phases"]["real_combo_acceptance"]["status"] == "skipped"


def test_v2_strategy_rule_validation_pipeline_runs_combo(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        tool,
        "run_signal_acceptance_matrix",
        lambda strategy: {
            "summary": {"case_count": 1, "completed": 1, "failed": 0, "total_intents": 2},
            "cases": [],
        },
    )
    monkeypatch.setattr(tool, "signal_exit_code", lambda summary: 0)
    monkeypatch.setattr(
        tool,
        "run_rule_validation_pipeline",
        lambda **kwargs: {
            "status": "completed",
            "rule_reference": kwargs["rule_module"],
            "rule_source": {"mode": "existing_module", "rule_module": kwargs["rule_module"]},
            "phases": {"synthetic_smoke": {"summary": {"orders": 1, "fills": 1, "rejections": 0}}},
            "artifacts": {},
        },
    )
    monkeypatch.setattr(
        tool,
        "run_combo_matrix",
        lambda **kwargs: {
            "summary": {
                "rule_count": 1,
                "completed_rule_count": 1,
                "failed_rule_count": 0,
                "case_count": 1,
                "total_orders": 2,
                "total_fills": 2,
                "total_rejections": 0,
            },
            "rules": [],
        },
    )
    monkeypatch.setattr(tool, "matrix_exit_code_for_combo", lambda summary: 0)

    payload = tool.run_strategy_rule_validation_pipeline(
        signal_strategy="strategies.templates.v2_panel_strategy_template",
        rule_module="strategies.templates.v2_rule_topn_equal_weight_template",
        output_dir=tmp_path,
        skip_real=False,
    )

    assert payload["status"] == "completed"
    assert payload["phases"]["real_combo_acceptance"]["summary"]["total_orders"] == 2
    assert "combo_matrix_report_path" in payload["artifacts"]
