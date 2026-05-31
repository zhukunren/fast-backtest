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


def _write_rule_module(path: Path, *, policy: str, extra: dict[str, object] | None = None) -> None:
    portfolio = {"policy": policy, **dict(extra or {})}
    path.write_text(
        "\n".join(
            [
                "from __future__ import annotations",
                "",
                "from dataclasses import replace",
                "from engine_v2.rules import build_cn_a_share_cash_v1_template",
                "",
                "def build_rule_profile():",
                "    base = build_cn_a_share_cash_v1_template()",
                f"    return replace(base, portfolio={{**dict(base.portfolio), **{portfolio!r}}})",
                "",
            ]
        ),
        encoding="utf-8",
    )


def _write_signal_module(path: Path, *, cross_sectional: bool = True) -> None:
    feature_line = (
        '    panel["volume_rank_pct"] = panel.groupby("trade_date")["volume"].rank(pct=True)\n'
        if cross_sectional
        else '    panel["volume_rank_pct"] = 0.1\n'
    )
    path.write_text(
        (
            "from __future__ import annotations\n"
            "import pandas as pd\n"
            "STRATEGY_META = {'sort_spec': ['-score'], 'portfolio_num_j': 2, 'portfolio_num_i': 2}\n"
            "def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:\n"
            "    panel = panel.copy()\n"
            f"{feature_line}"
            "    return panel\n"
            "def build_v2_signals(panel: pd.DataFrame) -> pd.DataFrame:\n"
            "    panel = build_panel_features(panel)\n"
            "    out = panel[['trade_date', 'stock_code']].copy()\n"
            "    out['side'] = 'long'\n"
            "    out['score'] = 1.0\n"
            "    return out\n"
        ),
        encoding="utf-8",
    )


def test_v2_llm_generation_acceptance_runs_selected_cases(monkeypatch, tmp_path: Path) -> None:
    cases_path = tmp_path / "cases.json"
    _write_cases(cases_path)
    calls: list[dict[str, object]] = []
    signal_path = tmp_path / "signal.py"
    rule_path = tmp_path / "rule.py"
    _write_signal_module(signal_path)
    _write_rule_module(rule_path, policy="score_weighted_topn")

    def _fake_pipeline(**kwargs):
        calls.append(dict(kwargs))
        return {
            "status": "completed",
            "strategy_reference": "output.signal",
            "rule_reference": "output.rule",
            "artifacts": {
                "signal_module_path": str(signal_path),
                "rule_module_path": str(rule_path),
            },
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
    assert payload["cases"][0]["expectation_check"]["status"] == "completed"
    assert calls[0]["signal_request"] == "signal B"
    assert calls[0]["rule_request"] == "rule B"
    assert calls[0]["skip_real"] is True


def test_v2_llm_generation_acceptance_records_failed_case(monkeypatch, tmp_path: Path) -> None:
    cases_path = tmp_path / "cases.json"
    _write_cases(cases_path)

    signal_path = tmp_path / "signal.py"
    rule_path = tmp_path / "rule.py"
    _write_signal_module(signal_path, cross_sectional=False)
    _write_rule_module(rule_path, policy="topn_equal_weight")

    def _fake_pipeline(**kwargs):
        if kwargs["name"] == "case_b":
            raise RuntimeError("generation failed")
        return {
            "status": "completed",
            "strategy_reference": "output.signal",
            "rule_reference": "output.rule",
            "artifacts": {
                "signal_module_path": str(signal_path),
                "rule_module_path": str(rule_path),
            },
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


def test_v2_llm_generation_acceptance_fails_on_expectation_mismatch(monkeypatch, tmp_path: Path) -> None:
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "cases": [
                    {
                        "case_id": "case_cross",
                        "signal_request": "signal",
                        "rule_request": "rule",
                        "expected": {
                            "portfolio_policy": "score_weighted_topn",
                            "requires_cross_section": True,
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    signal_path = tmp_path / "signal.py"
    rule_path = tmp_path / "rule.py"
    _write_signal_module(signal_path, cross_sectional=False)
    _write_rule_module(rule_path, policy="topn_equal_weight")

    monkeypatch.setattr(
        tool,
        "run_strategy_rule_validation_pipeline",
        lambda **kwargs: {
            "status": "completed",
            "strategy_reference": "output.signal",
            "rule_reference": "output.rule",
            "artifacts": {
                "signal_module_path": str(signal_path),
                "rule_module_path": str(rule_path),
            },
            "phases": {
                "signal_synthetic_acceptance": {"status": "completed", "summary": {"total_intents": 2}},
                "rule_synthetic_acceptance": {"status": "completed", "summary": {"orders": 1}},
                "real_combo_acceptance": {"status": "skipped"},
            },
        },
    )

    payload = tool.run_llm_generation_acceptance(cases_path=cases_path, output_dir=tmp_path / "out")

    assert payload["summary"]["failed"] == 1
    assert payload["cases"][0]["status"] == "failed"
    assert payload["cases"][0]["expectation_check"]["status"] == "failed"
    assert "portfolio_policy" in payload["cases"][0]["expectation_check"]["issues"][0]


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
