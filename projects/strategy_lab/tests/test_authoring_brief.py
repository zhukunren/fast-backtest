from __future__ import annotations

import json
from pathlib import Path

import pytest
from strategies.authoring.capabilities import list_capabilities

from strategy_lab.authoring import authoring_brief, coverage
from strategy_lab.checks import source_checks
from strategy_lab.cli import main
from strategy_lab.generation import generate
from strategy_lab.ledger import RunLedger
from strategy_lab.program import BatchProgram, formula_shape

FIXED_FORMULA = """
import numpy as np
from strategies.api import FeatureBatch, SignalBatch
from strategy_lab.api import BatchSignalStrategy

BATCH_SPEC = {
    "schema_version": 1, "name": "fixed_formula", "description": "a fixed causal rule",
    "capabilities": ["panel_features", "panel_signals"], "feature_parameters": [], "parameter_grid": {},
}

class Strategy(BatchSignalStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0", "execution_mode": "panel", "feature_scope": "stock",
        "name": "fixed_formula", "required_fields": ["open", "high", "low", "close", "volume"],
        "sort_spec": ["-score"], "portfolio_num_j": 1, "portfolio_num_i": 1, "strategy_parameter_specs": {},
    }

    @staticmethod
    def build_features(panel, feature_parameters):
        return FeatureBatch(columns={"level": panel.column("close") / 10.0})

    def compute_signals(self, panel):
        level = panel.column("level")
        valid = np.isfinite(level)
        return SignalBatch(buy_raw=valid & (level > 1.0), sell_raw=valid & (level < 0.5), columns={"score": level.copy()})
"""


def test_default_scaffold_is_neutral_and_cannot_generate_unfinished_formulas(tmp_path, capsys):
    source = tmp_path / "batch.py"
    assert main(["scaffold", "--output", str(source)]) == 0
    assert json.loads(capsys.readouterr().out)["template"] == "neutral"
    assert {item["code"] for item in source_checks(source)} == {"unfinished_formula"}
    with pytest.raises(ValueError, match="unfinished_formula"):
        generate(source, tmp_path / "candidates", count=1)


def test_parameter_free_formula_is_one_candidate_not_an_artificial_grid(tmp_path):
    source = tmp_path / "batch.py"
    source.write_text(FIXED_FORMULA, encoding="utf-8")
    program = BatchProgram(source)
    assert program.capacity == 1 and program.feature_capacity == 1
    assert program.proposal(0, seed=100) == {}
    assert dict(program.make_strategy({}).parameters) == {}
    assert generate(source, tmp_path / "candidates", count=1)["counts"]["accepted"] == 1
    with pytest.raises(ValueError, match="capacity"):
        generate(source, tmp_path / "too_many", count=2)
    source.write_text(FIXED_FORMULA.replace('"panel_features"', '"invented_capability"'), encoding="utf-8")
    with pytest.raises(ValueError, match="unknown framework capabilities"):
        BatchProgram(source)


def test_neutral_placeholder_check_does_not_forbid_abstract_formula_helpers(tmp_path):
    source = tmp_path / "batch.py"
    source.write_text(
        FIXED_FORMULA + "\nclass AbstractFormula:\n    def evaluate(self):\n        raise NotImplementedError\n",
        encoding="utf-8",
    )
    assert source_checks(source) == []
    assert BatchProgram(source).capacity == 1


def test_brief_reads_complete_registry_without_choosing_methods_or_claiming_inputs():
    result = authoring_brief()
    catalog = result["catalog"]
    assert [item["id"] for item in catalog["capabilities"]] == list(list_capabilities())
    assert catalog["profile_bound"] is False and catalog["fixed_conditions"] is None
    assert {item["availability"] for item in catalog["capabilities"]} == {"requires_profile"}
    assert all(item["configuration"] and item["wiring"] for item in catalog["capabilities"])
    assert catalog["field_catalog"]["fields"]
    assert catalog["input_evidence"].startswith("not_inspected")
    assert result["selection_policy"]["method_priority"] is None
    assert result["selection_policy"]["ranking_direction_priority"] is None
    assert result["not_yet_configured"] == [] and not result["ready_for_market_batch"]
    with pytest.raises(ValueError, match="unknown framework capabilities"):
        authoring_brief(selected=["invented_capability"])


def test_numeric_edits_do_not_inflate_formula_syntax_groups(tmp_path):
    first, second, third = (tmp_path / name for name in ("first.py", "second.py", "third.py"))
    first.write_text(FIXED_FORMULA, encoding="utf-8")
    second.write_text(FIXED_FORMULA.replace("level > 1.0", "level > 2.0"), encoding="utf-8")
    third.write_text(FIXED_FORMULA.replace("level > 1.0", "level < 1.0"), encoding="utf-8")
    assert formula_shape(first) == formula_shape(second)
    assert formula_shape(first) != formula_shape(third)


def _committed_run(tmp_path: Path, *, observed: bool, evidence: bool = True) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    source = tmp_path / "batch.py"
    source.write_text(FIXED_FORMULA, encoding="utf-8")
    batch = tmp_path / "batch"
    generate(source, batch, count=1)
    root = tmp_path / "run"
    ledger = RunLedger(root, identity={"fixed": "one"}, candidates=batch / "candidates.sqlite", expected_count=1)
    try:
        task = ledger.claim()
        payload = {
            "candidate_id": task["candidate_id"],
            "status": "completed",
            "timings_sec": {"batch_panel_cross_section": 0.01 if observed else None},
        }
        if evidence:
            payload["strategy_evidence"] = {
                "source_owner": "owner",
                "formula_shape_id": "shape",
                "configured_capabilities": ["cross_section"],
                "cross_section_methods": ["rank"],
            }
        ledger.complete(task, payload)
    finally:
        ledger.close()
    return root


def test_coverage_keeps_configured_observed_and_missing_evidence_separate(tmp_path):
    root = _committed_run(tmp_path, observed=False)
    result = coverage([root, root])
    assert result["counts"] == {"done": 1}
    assert result["configured_capability_counts"] == {"cross_section": 1}
    assert result["observed_stage_counts"] == {} and result["observed_cross_section_method_counts"] == {}
    assert result["source_owner_count"] == result["formula_shape_count"] == 1

    old_root = _committed_run(tmp_path / "old", observed=True, evidence=False)
    assert coverage([old_root])["completed_rows_without_evidence"] == 1
    assert coverage([old_root])["observed_stage_counts"] == {}


def test_coverage_counts_executed_rank_and_rejects_copied_run_identities(tmp_path):
    root = _committed_run(tmp_path, observed=True)
    result = coverage([root])
    assert result["observed_cross_section_method_counts"] == {"rank": 1}
    other_root = _committed_run(tmp_path / "copy", observed=True)
    with pytest.raises(ValueError, match="duplicate run identity"):
        coverage([root, other_root])


def test_profile_binds_runtime_but_does_not_claim_physical_data_coverage(tmp_path):
    from strategy_lab.cli import fixture

    profile = Path(fixture(tmp_path / "fixture")["profile"])
    result = authoring_brief(profile=profile, selected=["cross_section", "panel_features", "panel_signals"])
    assert result["catalog"]["profile_bound"]
    assert result["catalog"]["request"]["portfolio_engine"] == "legacy"
    assert result["catalog"]["composition"]["status"] == "requires_verification"
    assert "cross_section" in result["not_yet_configured"]
    assert not result["ready_for_market_batch"]


def test_discovery_reports_other_framework_modes_without_silently_adapting_them(tmp_path):
    from strategy_lab.cli import fixture
    from strategy_lab.engine import load_profile

    profile = Path(fixture(tmp_path / "fixture")["profile"])
    values = json.loads(profile.read_text(encoding="utf-8"))
    values["config_overrides"]["portfolio.engine"] = "target_weight"
    values["config_overrides"]["run.exec_sell_timing"] = "next_open"
    values["config_overrides"]["run.exec_allow_after_hours_fixed_price_sell"] = False
    profile.write_text(json.dumps(values), encoding="utf-8")
    result = authoring_brief(profile=profile, selected=["target_weight_decision"])
    assert result["catalog"]["adapter"]["compatible_with_profile"] is False
    assert result["catalog"]["composition"]["unsupported"] == []
    with pytest.raises(ValueError, match="other modes need another adapter"):
        load_profile(profile, output_root=tmp_path / "execution")
