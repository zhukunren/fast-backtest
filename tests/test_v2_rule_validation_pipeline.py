from __future__ import annotations

from pathlib import Path

import pytest

from tools import v2_rule_validation_pipeline as tool


pytestmark = pytest.mark.unit


def test_v2_rule_validation_pipeline_smokes_existing_rule_module() -> None:
    payload = tool.run_validation_pipeline(
        rule_module="strategies.templates.v2_rule_template",
        skip_real=True,
    )

    assert payload["status"] == "completed"
    assert payload["rule_reference"] == "strategies.templates.v2_rule_template"
    assert payload["rule_source"]["mode"] == "existing_module"
    assert payload["phases"]["synthetic_smoke"]["status"] == "completed"
    assert payload["phases"]["real_acceptance"]["status"] == "skipped"


def test_v2_rule_validation_pipeline_runs_real_acceptance(monkeypatch, tmp_path: Path) -> None:
    calls = {}

    def _fake_real_matrix(**kwargs):
        calls.update(kwargs)
        return {
            "summary": {
                "case_count": 1,
                "v2_only_completed": 1,
                "v2_blockers": 0,
                "engine_failures": 0,
                "incomplete_matrix": 0,
            },
            "cases": [],
        }

    monkeypatch.setattr(tool, "run_real_acceptance_matrix", _fake_real_matrix)

    payload = tool.run_validation_pipeline(
        rule_module="strategies.templates.v2_rule_template",
        real_windows=(("20250401", "20250430"),),
        real_engines=("v2",),
        real_output_dir=tmp_path / "real",
        real_json_out=tmp_path / "matrix.json",
    )

    assert payload["status"] == "completed"
    assert payload["phases"]["real_acceptance"]["status"] == "completed"
    assert payload["phases"]["real_acceptance"]["summary"]["v2_only_completed"] == 1
    assert calls["v2_rule_module"] == "strategies.templates.v2_rule_template"
    assert calls["windows"] == (("20250401", "20250430"),)
    assert calls["engines"] == ("v2",)
    assert Path(payload["artifacts"]["real_acceptance_report_path"]).name == "matrix.json"


def test_v2_rule_validation_pipeline_requires_one_rule_source() -> None:
    with pytest.raises(ValueError, match="exactly one"):
        tool.run_validation_pipeline(skip_real=True)

    with pytest.raises(ValueError, match="exactly one"):
        tool.run_validation_pipeline(
            rule_module="strategies.templates.v2_rule_template",
            request="保持默认规则。",
            skip_real=True,
        )
