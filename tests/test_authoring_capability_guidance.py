"""Discoverability and composition must agree with real runtime contracts."""

import ast
import json

import pytest

from strategies.authoring.capabilities import capability_payload, list_capabilities, resolve_capabilities
from strategies.authoring.capability_details import capability_details, explain_composition
from strategies.authoring.fields import BASE_INPUT_FIELDS
from strategies.authoring.public_contract import public_authoring_contract


def _request(engine="legacy"):
    return {
        "run_mode": "curve",
        "portfolio_engine": engine,
        "portfolio_num_j": 1,
        "portfolio_num_i": 2,
        "target_exposure": 0.5,
        "max_positions": 2,
        "rebalance_frequency": "daily",
    }


def _inventory():
    return {
        "status": "available",
        "fields": [{"name": name, "availability": "complete"} for name in (*BASE_INPUT_FIELDS, "amount")],
    }


@pytest.mark.parametrize("name", list_capabilities())
def test_every_registered_capability_has_task_scoped_public_guidance(name):
    request = _request()
    detail = capability_details(name, request)
    raw = capability_payload(name, runtime_id="v1", portfolio_engine="legacy", run_mode="curve")
    assert detail["id"] == name and detail["configuration"] and detail["wiring"] and detail["decision_roles"]
    assert detail["availability"] == raw["runtime"]["status"]
    assert detail["execution_stage"]
    for private in ("framework_surfaces", "required_runtime_overrides", "recipes", "source_path", "backtest.", "core."):
        assert private not in json.dumps(detail)


def test_dynamic_mode_rejects_actual_incompatible_combinations():
    request = _request("target_weight")
    for name in ("nav_risk", "drawdown_risk", "index_timing", "board_timing", "board_membership", "panel_signals"):
        detail = capability_details(name, request)
        assert detail["availability"] == "unavailable"
        plan = explain_composition(["target_weight_decision", name], request, data_inventory=_inventory())
        assert plan["status"] == "unsupported" and name in plan["unsupported"]
        with pytest.raises(ValueError):
            resolve_capabilities("panel", ["target_weight_decision", name])
    detail = capability_details("time_series_rules", request)
    assert "sort_spec" not in detail["configuration"]
    assert detail["decision_roles"] == ["feature", "allocation_input"]


def test_supported_composition_is_ordered_but_does_not_invent_input_availability():
    request = _request()
    selected = ["panel_signals", "cross_section", "panel_features", "extra_price_columns"]
    plan = explain_composition(selected, request, input_fields=["amount"], data_inventory=_inventory())
    assert plan["status"] == "compatible"
    assert plan["execution_stages"] == ["data_load", "panel_features", "cross_section", "panel_signals"]
    missing = explain_composition(selected, request, input_fields=["profit"], data_inventory=_inventory())
    assert missing["status"] == "missing_inputs" and missing["missing_inputs"] == ["profit"]
    unverified = explain_composition(["index_timing"], request, data_inventory=_inventory())
    assert unverified["status"] == "requires_verification" and unverified["unverified_inputs"] == ["index"]


def test_dynamic_configuration_fields_match_the_canonical_parser():
    from strategies.advanced import PortfolioConstructionSpec

    schema = capability_details("target_weight_decision", _request("target_weight"))["configuration"][
        "portfolio_construction"
    ]
    assert set(schema) == set(PortfolioConstructionSpec.__dataclass_fields__)
    for method in schema["allocation_method"]["enum"]:
        parsed = PortfolioConstructionSpec.from_value(
            {"mode": "target_weight", "allocation_method": method, "target_exposure": 0.5, "max_positions": 2}
        )
        assert parsed.allocation_method == method and parsed.normalize_weights is False
    for bad in ({"normalize_weights": True}, {"decision_timing": "next_open"}, {"target_exposure": 2}):
        with pytest.raises(ValueError):
            PortfolioConstructionSpec.from_value({"mode": "target_weight", **bad})


def test_web_queries_use_the_same_details_and_reject_foreign_arguments(monkeypatch):
    from web.codex_runtime_port import CodexRequestError
    from web.codex_tools import StrategyTools

    task = {"request": _request()}
    inventory = _inventory()
    monkeypatch.setattr(
        "web.codex_contract.task_authoring_contract",
        lambda request: public_authoring_contract(request, data_inventory=inventory),
    )
    detail = StrategyTools._capability_read("get_capability", {"id": "cross_section"}, task)
    assert detail == capability_details("cross_section", task["request"], data_inventory=inventory)
    query = {"capability_ids": ["panel_features", "cross_section"], "input_fields": ["amount"]}
    assert StrategyTools._capability_read("explain_composition", query, task) == explain_composition(
        query["capability_ids"], task["request"], input_fields=["amount"], data_inventory=inventory
    )
    with pytest.raises(CodexRequestError):
        StrategyTools._capability_read("get_capability", {"id": "cross_section", "path": "private.py"}, task)


def test_cli_capability_and_composition_share_web_contract(monkeypatch, capsys):
    from tools.codex_strategy import main

    monkeypatch.setattr("app.authoring_inputs.inspect_task_inputs", lambda **kwargs: _inventory())
    args = ["contract", "--portfolio-engine", "legacy", "--run-mode", "curve", "--json"]
    assert main([*args, "--capability", "typed_parameters"]) == 0
    assert json.loads(capsys.readouterr().out) == capability_details(
        "typed_parameters", _request(), data_inventory=_inventory()
    )
    assert main([*args, "--compose", "panel_features,cross_section", "--input-field", "amount"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "compatible"


def test_literal_metadata_fragments_work_without_executing_candidate_code():
    from strategies.static_check import _literal_meta
    from web.codex_contract import _source_meta

    tree = ast.parse(
        "SAMPLE = {'population':'eligible'}\nBASE = {'feature_scope':'stock'}\nSTRATEGY_META = {**BASE, 'cross_section_specs':[{'method':'rank','sample':SAMPLE}]}\nclass Strategy:\n    STRATEGY_META = STRATEGY_META\n"
    )
    status, meta = _literal_meta(tree)
    assert status == "ok" and meta == _source_meta(tree)
    assert meta["cross_section_specs"][0]["sample"] == {"population": "eligible"}
    bad = ast.parse("SAMPLE = forbidden_function()\nSTRATEGY_META = {'sample': SAMPLE}\n")
    assert _literal_meta(bad)[0] == "nonliteral"
    with pytest.raises(ValueError):
        _source_meta(bad)


def test_literal_fragments_do_not_disable_future_data_checks():
    from strategies.static_check import check_strategy_source

    source = """RISK = {'enable_nv': False, 'enable_dd': False}
STRATEGY_META = {'strategy_contract_version':'2.0','execution_mode':'panel', 'feature_scope':'stock', 'portfolio_num_j':1,'portfolio_num_i':1, 'sort_spec':['-score'], 'risk_control':RISK}
class Strategy:
    STRATEGY_META = STRATEGY_META
    def compute_features(self, panel):
        return panel.shift(-1)
    def compute_signals(self, panel):
        return panel
"""
    issues = check_strategy_source(source)["issues"]
    assert any(item["code"] == "future_data_shift" for item in issues)
    assert not any(item["code"] == "nonliteral_strategy_meta" for item in issues)


def test_class_owned_literal_metadata_has_the_same_local_and_web_meaning():
    from strategies.static_check import _literal_meta
    from web.codex_contract import _source_meta

    tree = ast.parse(
        "RISK={'enable_nv': False}\nclass Strategy:\n    STRATEGY_META={'execution_mode':'panel', 'risk_control':RISK}\n"
    )
    status, meta = _literal_meta(tree)
    assert status == "ok" and _source_meta(tree) == meta
    assert meta["risk_control"] == {"enable_nv": False}
    ordered = ast.parse("N=1\nclass Strategy:\n    STRATEGY_META={'portfolio_num_i':N}\nN=2\n")
    assert _source_meta(ordered)["portfolio_num_i"] == 1


def test_real_model_fixture_is_bounded_and_requests_keep_engine_shapes(tmp_path):
    import numpy as np
    import pandas as pd

    from tools.authoring_capability_eval import materialize, read, task_request

    materialize(tmp_path)
    frame = pd.read_parquet(tmp_path / "panel.parquet")
    assert len(frame) == 12 * 320 and frame.stock_code.nunique() == 12
    assert not frame.duplicated(["stock_code", "trade_date"]).any()
    np.testing.assert_allclose(frame.amount * 1000, frame.volume * (frame.open + frame.close) / 2)
    fixture = read(tmp_path / "fixture.json")
    dynamic = task_request("account_weights", fixture)
    assert "portfolio_num_j" not in dynamic and dynamic["target_exposure"] == 0.6
    assert task_request("trend_breakout", fixture)["portfolio_num_i"] == 3


def test_dynamic_activity_uses_actual_fills_instead_of_empty_assess_segments():
    from tools.authoring_capability_eval import execution_activity

    summary = {
        "metrics": {"actual_segment_trade_count": 0},
        "diagnostics_summary": {"selection": {"observations": {"fill_count": 7}}},
    }
    assert execution_activity(summary, target_weights=True) == ("actual_fill_count", 7)
    assert execution_activity(summary, target_weights=False) == ("actual_segment_trade_count", 0)


def test_documented_eligibility_wiring_preserves_optional_mask_semantics():
    from types import SimpleNamespace

    import numpy as np

    from strategies.authoring.capability_details import composition_guidance

    wiring = composition_guidance()["panel_input_types"]["eligibility_wiring"]
    for mask, expected in ((None, [True, True]), (np.array([False, True]), [False, True])):
        scope = {"np": np, "panel": SimpleNamespace(row_count=2, universe_eligible=mask)}
        exec(wiring, scope)
        np.testing.assert_array_equal(scope["eligible"], expected)


@pytest.mark.parametrize(
    "engine,mode",
    [("legacy", "curve"), ("target_weight", "assess"), ("legacy", "single"), ("fixed_rebalance", "curve")],
)
def test_task_contract_keeps_complete_discovery_and_requests_details_on_demand(engine, mode):
    request = {**_request(engine), "run_mode": mode}
    contract = public_authoring_contract(request)
    assert {record["id"] for record in contract["capabilities"]} == set(list_capabilities())
    summary_fields = {
        "id",
        "title",
        "summary",
        "execution_stage",
        "decision_roles",
        "availability",
        "availability_reason",
    }
    for record in contract["capabilities"]:
        assert set(record) <= summary_fields
        assert record["summary"] and record["decision_roles"]
        detail = capability_details(record["id"], request)
        assert detail["configuration"] and detail["wiring"]
        assert "composition_rules" not in detail
    assert (
        not {"custom_cross_section", "cross_section", "graph_api", "timing_api", "isolation_support"} & contract.keys()
    )
    features = capability_details("panel_features", request)
    assert features["custom_cross_section"]["entry_points"]["requires_builtin_operation"] is False
    assert features["graph_api"]["SharedFeatureGraph"]
    assert capability_details("cross_section", request)["configuration"]["cross_section_specs"]["schema"]
    assert "panel_features" in contract["capability_lookup"]["when"]
    if mode == "single" or engine == "fixed_rebalance":
        assert contract["panel_api"] is None
    elif engine == "target_weight":
        assert "SignalBatch" not in contract["panel_api"]
        assert contract["panel_api"]["frame_helpers"] == ["compute_feature_batch(panel, builder, strategy_meta=meta)"]
    else:
        assert contract["panel_api"]["SignalBatch"]
    assert contract["data_inventory"]["status"] == "not_inspected"
    assert contract["iteration_feedback"]["stop_on_first_valid_target_pass"] is True


def test_capability_queries_do_not_share_mutable_schema_objects():
    first = capability_details("panel_features", _request())
    first["graph_api"].clear()
    first["custom_cross_section"]["entry_points"].clear()
    second = capability_details("panel_features", _request())
    assert second["graph_api"]["SharedFeatureGraph"]
    assert second["custom_cross_section"]["entry_points"]["metadata"]["feature_scope"] == "cross_section"
