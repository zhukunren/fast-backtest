from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools import v2_llm_generation_acceptance as tool


def _write_cases(path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "cases": [
                    {
                        "case_id": "case_a",
                        "description": "A",
                        "signal_request": "signal A",
                        "rule_request": "rule A",
                        "expected": {"portfolio_policy": "topn_equal_weight"},
                    },
                    {
                        "case_id": "case_b",
                        "description": "B",
                        "signal_request": "signal B",
                        "rule_request": "rule B",
                        "expected": {"portfolio_policy": "score_weighted_topn"},
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_v2_llm_generation_acceptance_runs_selected_cases(monkeypatch, tmp_path: Path) -> None:
    cases_path = tmp_path / "cases.json"
    _write_cases(cases_path)
    calls: list[dict[str, object]] = []

    def _fake_pipeline(**kwargs):
        calls.append(dict(kwargs))
        return {
            "status": "completed",
            "strategy_reference": "output.signal",
            "rule_reference": "output.rule",
            "phases": {
                "signal_synthetic_acceptance": {
                    "status": "completed",
                    "summary": {"completed": 1, "failed": 0, "total_intents": 2},
                },
                "rule_synthetic_acceptance": {
                    "status": "completed",
                    "summary": {"orders": 1, "fills": 1, "rejections": 0},
                },
                "real_combo_acceptance": {"status": "skipped"},
            },
        }

    monkeypatch.setattr(tool, "run_strategy_rule_validation_pipeline", _fake_pipeline)

    payload = tool.run_llm_generation_acceptance(
        cases_path=cases_path,
        output_dir=tmp_path / "out",
        case_ids=("case_b",),
        skip_real=True,
    )

    assert payload["summary"]["case_count"] == 1
    assert payload["summary"]["completed"] == 1
    assert payload["summary"]["quality_gate_passed"] is True
    assert calls[0]["signal_request"] == "signal B"
    assert calls[0]["rule_request"] == "rule B"
    assert calls[0]["skip_real"] is True


def test_v2_llm_generation_acceptance_records_failed_case(monkeypatch, tmp_path: Path) -> None:
    cases_path = tmp_path / "cases.json"
    _write_cases(cases_path)

    def _fake_pipeline(**kwargs):
        if kwargs["name"] == "case_b":
            raise RuntimeError("generation failed")
        return {
            "status": "completed",
            "strategy_reference": "output.signal",
            "rule_reference": "output.rule",
            "phases": {
                "signal_synthetic_acceptance": {"status": "completed", "summary": {"total_intents": 2}},
                "rule_synthetic_acceptance": {"status": "completed", "summary": {"orders": 1}},
                "real_combo_acceptance": {"status": "skipped"},
            },
        }

    monkeypatch.setattr(tool, "run_strategy_rule_validation_pipeline", _fake_pipeline)

    payload = tool.run_llm_generation_acceptance(cases_path=cases_path, output_dir=tmp_path / "out")

    assert payload["summary"]["case_count"] == 2
    assert payload["summary"]["completed"] == 1
    assert payload["summary"]["failed"] == 1
    assert payload["summary"]["quality_gate_passed"] is False
    assert payload["summary"]["failed_case_ids"] == ["case_b"]
    assert tool.acceptance_exit_code(payload["summary"]) == 1


def test_v2_llm_generation_acceptance_rejects_unknown_case(tmp_path: Path) -> None:
    cases_path = tmp_path / "cases.json"
    _write_cases(cases_path)

    with pytest.raises(ValueError, match="Unknown"):
        tool.run_llm_generation_acceptance(cases_path=cases_path, case_ids=("missing",))


def test_default_v2_llm_generation_cases_file_is_valid() -> None:
    payload = tool._load_cases(tool.DEFAULT_CASES)

    assert payload["schema_version"] == 1
    assert len(payload["cases"]) == 10
    assert all(case.get("case_id") for case in payload["cases"])
    assert all(case.get("signal_request") for case in payload["cases"])
    assert all(case.get("rule_request") for case in payload["cases"])
