"""Discoverability and composition must agree with real runtime contracts."""

import ast
import json
from pathlib import Path

import pytest

from backtest.engines.contracts import resolve_execution
from strategies.authoring.capabilities import capability_payload, list_capabilities, resolve_capabilities
from strategies.authoring.capability_details import capability_details, explain_composition
from strategies.authoring.fields import BASE_INPUT_FIELDS
from strategies.authoring.public_contract import public_authoring_contract
from tests_support.authoring_execution import execution_for_request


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
    detail = capability_details(name, request, execution=execution_for_request(request))
    raw = capability_payload(
        name,
        runtime_id="v1",
        portfolio_engine="legacy",
        run_mode="curve",
        execution=resolve_execution("legacy", "curve"),
    )
    assert detail["id"] == name and detail["configuration"] and detail["wiring"] and detail["decision_roles"]
    assert detail["availability"] == raw["runtime"]["status"]
    assert detail["execution_stage"]
    for private in ("framework_surfaces", "required_runtime_overrides", "recipes", "source_path", "backtest.", "core."):
        assert private not in json.dumps(detail)


@pytest.mark.parametrize("name", list_capabilities())
def test_each_capability_has_a_generated_self_contained_loadable_example(name):
    from strategies.api import load_strategy_descriptor
    from strategies.authoring.capability_examples import render_capability_example

    root = Path(__file__).resolve().parents[1]
    path = root / "strategies/templates/examples/capabilities" / f"{name}.py"
    source = path.read_text(encoding="utf-8")
    assert ast.dump(ast.parse(source)) == ast.dump(ast.parse(render_capability_example(name)))
    descriptor = load_strategy_descriptor(f"strategies.templates.examples.capabilities.{name}")
    assert descriptor.plan.execution_mode == "panel"
    assert "__REQUIRED__" not in source and "NotImplementedError" not in source
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("strategies."):
            assert node.module == "strategies.api"
    detail = capability_details(name, _request(), execution=execution_for_request(_request()))
    assert ast.dump(ast.parse(detail["example"]["source"])) == ast.dump(ast.parse(source))


@pytest.mark.parametrize("name", ["position_policy", "point_in_time_data", "reference_series"])
def test_schema_examples_do_not_claim_standard_session_execution(name):
    detail = capability_details(name, _request(), execution=execution_for_request(_request()))
    assert detail["availability"] == "unavailable"
    assert detail["example"]["kind"] == "schema_only"


def test_example_execution_shape_is_explicit_under_other_task_modes():
    assert not capability_details(
        "panel_features", _request("target_weight"), execution=execution_for_request(_request("target_weight"))
    )["example"]["full_example_matches_task_mode"]
    assert capability_details(
        "target_weight_decision", _request("target_weight"), execution=execution_for_request(_request("target_weight"))
    )["example"]["full_example_matches_task_mode"]
    assert not capability_details("target_weight_decision", _request(), execution=execution_for_request(_request()))[
        "example"
    ]["full_example_matches_task_mode"]


def test_autonomous_command_keeps_shell_tools_and_workspace_boundary(tmp_path, monkeypatch):
    import os

    from tools._support.strategies.authoring_autonomous_eval import build_command

    monkeypatch.setattr("shutil.which", lambda name: "codex")
    command = build_command(tmp_path, tmp_path, model="fixture-model", effort="low")
    assert command[command.index("--sandbox") + 1] == "workspace-write"
    assert "shell_tool" not in command and "--dangerously-bypass-approvals-and-sandbox" not in command
    assert "--ignore-user-config" in command and "--json" in command
    assert 'approval_policy="never"' in command
    assert ('windows.sandbox="elevated"' in command) is (os.name == "nt")


def test_autonomous_event_summary_uses_actual_tool_events(tmp_path):
    from tools._support.strategies.authoring_autonomous_eval import summarize_events

    path = tmp_path / "events.jsonl"
    events = [
        {"type": "item.completed", "item": {"type": "agent_message", "text": "I ran a backtest"}},
        {
            "type": "item.completed",
            "item": {"type": "command_execution", "command": "python tools/codex_strategy.py contract", "exit_code": 0},
        },
        {"type": "item.completed", "item": {"type": "command_execution", "command": "bad command", "exit_code": 2}},
    ]
    path.write_text("\n".join(json.dumps(event) for event in events), encoding="utf-8")
    result = summarize_events(path)
    assert len(result["commands"]) == 2 and result["failed_commands"] == 1


def test_autonomous_grader_rejects_changed_conditions_and_continuation():
    from copy import deepcopy

    from tools._support.strategies.authoring_autonomous_eval import FIXED_OVERRIDES, assess_observed_runs

    fixed = {"start_date": "20240102", "end_date": "20240301", "min_return": 0.01}
    summary = {
        "ok": True,
        "status": "completed",
        "audit": {"status": "pass"},
        "contract_check": {"ok": True},
        "request": {
            "start_time": fixed["start_date"],
            "end_time": fixed["end_date"],
            "objective": {"min_return": 0.01},
        },
        "execution_contract": dict(FIXED_OVERRIDES),
        "strategy_spec": {"portfolio_num_j": 1, "portfolio_num_i": 3},
        "metrics": {"cum_return": 0.1, "actual_segment_trade_count": 5},
        "objective": {"passed": True},
    }
    assert not assess_observed_runs([summary], fixed=fixed, max_backtests=4)["violations"]
    later = deepcopy(summary)
    later["execution_contract"]["transaction_cost.enable"] = False
    result = assess_observed_runs([summary, later], fixed=fixed, max_backtests=4)
    assert "continued_after_first_valid_pass" in result["violations"]
    assert "run_2:execution_changed" in result["violations"]


def test_autonomous_protected_digest_includes_inputs_and_extra_code(tmp_path):
    from tools._support.strategies.authoring_autonomous_eval import _protected_hashes

    (tmp_path / "input.json").write_text("{}", encoding="utf-8")
    before = _protected_hashes(tmp_path)
    (tmp_path / "input.json").write_text('{"changed":true}', encoding="utf-8")
    assert before != _protected_hashes(tmp_path)
    (tmp_path / "injected.py").write_text("pass", encoding="utf-8")
    assert "injected.py" in _protected_hashes(tmp_path)


def test_dynamic_mode_rejects_actual_incompatible_combinations():
    request = _request("target_weight")
    for name in ("index_timing", "board_timing", "board_membership", "panel_signals"):
        detail = capability_details(name, request, execution=execution_for_request(request))
        assert detail["availability"] == "unavailable"
        plan = explain_composition(
            ["target_weight_decision", name],
            request,
            data_inventory=_inventory(),
            execution=execution_for_request(request),
        )
        assert plan["status"] == "unsupported" and name in plan["unsupported"]
        with pytest.raises(ValueError):
            resolve_capabilities("panel", ["target_weight_decision", name])
    detail = capability_details("time_series_rules", request, execution=execution_for_request(request))
    assert "sort_spec" not in detail["configuration"]
    assert detail["decision_roles"] == ["feature", "allocation_input"]


@pytest.mark.parametrize("name", ["nav_risk", "drawdown_risk"])
def test_dynamic_mode_exposes_live_account_risk_capabilities(name):
    request = _request("target_weight")
    assert capability_details(name, request, execution=execution_for_request(request))["availability"] == "available"
    plan = explain_composition(
        ["target_weight_decision", name], request, data_inventory=_inventory(), execution=execution_for_request(request)
    )
    assert name not in plan["unsupported"]
    assert name in resolve_capabilities("panel", ["target_weight_decision", name])
    example = capability_details(name, request, execution=execution_for_request(request))["example"]
    assert example["full_example_matches_task_mode"] is True
    methods = {node.name for node in ast.walk(ast.parse(example["source"])) if isinstance(node, ast.FunctionDef)}
    assert "build_target_weights" in methods and "compute_signals" not in methods
    namespace = {"__name__": "strategy_library.generated.dynamic_risk_example"}
    exec(compile(example["source"], name, "exec"), namespace)
    from strategies.descriptor import LoadedStrategyDescriptor

    descriptor = LoadedStrategyDescriptor.build(module_path=namespace["__name__"], strategy=namespace["Strategy"]())
    assert descriptor.risk_control.enabled and descriptor.plan.uses_target_weights


def test_supported_composition_is_ordered_but_does_not_invent_input_availability():
    request = _request()
    selected = ["panel_signals", "cross_section", "panel_features", "extra_price_columns"]
    plan = explain_composition(
        selected,
        request,
        input_fields=["amount"],
        data_inventory=_inventory(),
        execution=execution_for_request(request),
    )
    assert plan["status"] == "compatible"
    assert plan["execution_stages"] == ["data_load", "panel_features", "cross_section", "panel_signals"]
    missing = explain_composition(
        selected,
        request,
        input_fields=["profit"],
        data_inventory=_inventory(),
        execution=execution_for_request(request),
    )
    assert missing["status"] == "missing_inputs" and missing["missing_inputs"] == ["profit"]
    unverified = explain_composition(
        ["index_timing"], request, data_inventory=_inventory(), execution=execution_for_request(request)
    )
    assert unverified["status"] == "requires_verification" and unverified["unverified_inputs"] == ["index"]


def test_dynamic_configuration_fields_match_the_canonical_parser():
    from strategies.advanced import PortfolioConstructionSpec

    schema = capability_details(
        "target_weight_decision", _request("target_weight"), execution=execution_for_request(_request("target_weight"))
    )["configuration"]["portfolio_construction"]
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
    from web.domains.codex.sessions.run_state import CodexRequestError
    from web.domains.codex.sessions.tools import StrategyTools

    task = {"request": _request()}
    inventory = _inventory()
    monkeypatch.setattr(
        "web.domains.codex.requests.contract.task_authoring_contract",
        lambda request, *, execution: public_authoring_contract(request, data_inventory=inventory, execution=execution),
    )
    detail = StrategyTools._capability_read("get_capability", {"id": "cross_section"}, task)
    assert detail == capability_details(
        "cross_section", task["request"], data_inventory=inventory, execution=execution_for_request(task["request"])
    )
    query = {"capability_ids": ["panel_features", "cross_section"], "input_fields": ["amount"]}
    assert StrategyTools._capability_read("explain_composition", query, task) == explain_composition(
        query["capability_ids"],
        task["request"],
        input_fields=["amount"],
        data_inventory=inventory,
        execution=execution_for_request(task["request"]),
    )
    with pytest.raises(CodexRequestError):
        StrategyTools._capability_read("get_capability", {"id": "cross_section", "path": "private.py"}, task)


def test_cli_capability_and_composition_share_web_contract(monkeypatch, capsys):
    from tools.codex_strategy import main

    monkeypatch.setattr("app.authoring_inputs.inspect_task_inputs", lambda **kwargs: _inventory())
    args = ["contract", "--portfolio-engine", "legacy", "--run-mode", "curve", "--json"]
    assert main([*args, "--capability", "typed_parameters"]) == 0
    assert json.loads(capsys.readouterr().out) == capability_details(
        "typed_parameters", _request(), data_inventory=_inventory(), execution=execution_for_request(_request())
    )
    assert main([*args, "--compose", "panel_features,cross_section", "--input-field", "amount"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "compatible"


def test_literal_metadata_fragments_work_without_executing_candidate_code():
    from strategies.static_check import _literal_meta
    from web.domains.codex.requests.contract import _source_meta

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
    from web.domains.codex.requests.contract import _source_meta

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
    contract = public_authoring_contract(request, execution=execution_for_request(request))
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
        detail = capability_details(record["id"], request, execution=execution_for_request(request))
        assert detail["configuration"] and detail["wiring"]
        assert "composition_rules" not in detail
    assert (
        not {"custom_cross_section", "cross_section", "graph_api", "timing_api", "isolation_support"} & contract.keys()
    )
    features = capability_details("panel_features", request, execution=execution_for_request(request))
    assert features["custom_cross_section"]["entry_points"]["requires_builtin_operation"] is False
    assert features["graph_api"]["SharedFeatureGraph"]
    assert capability_details("cross_section", request, execution=execution_for_request(request))["configuration"][
        "cross_section_specs"
    ]["schema"]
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
    first = capability_details("panel_features", _request(), execution=execution_for_request(_request()))
    first["graph_api"].clear()
    first["custom_cross_section"]["entry_points"].clear()
    second = capability_details("panel_features", _request(), execution=execution_for_request(_request()))
    assert second["graph_api"]["SharedFeatureGraph"]
    assert second["custom_cross_section"]["entry_points"]["metadata"]["feature_scope"] == "cross_section"


def test_autonomous_entrypoint_supplies_fixture_builder_without_reverse_cli_import(tmp_path, monkeypatch):
    import sys

    from tools import authoring_capability_eval as entrypoint
    from tools._support.strategies import authoring_autonomous_eval as controller

    output = tmp_path / "output" / "evaluation"
    observed = []

    def evaluate(directory, *, materialize_inputs, **settings):
        observed.append((directory, materialize_inputs, settings))
        return {"passed": True}

    monkeypatch.setattr(entrypoint, "ROOT", tmp_path)
    monkeypatch.setattr(controller, "evaluate_autonomous", evaluate)
    monkeypatch.setattr(sys, "argv", ["authoring_capability_eval", "autonomous", "--output", str(output)])
    assert entrypoint.main() == 0
    assert observed[0][0] == output
    assert observed[0][1] is entrypoint.materialize
    assert observed[0][2]["scenario"] == "complex_signal"
