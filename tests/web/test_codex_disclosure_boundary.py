from __future__ import annotations

import json
from pathlib import Path
from types import ModuleType

import numpy as np
import pandas as pd
import pytest

from backtest.engines.contracts import resolve_execution
from strategies.authoring.capabilities import capability_payload
from strategies.authoring.capability_details import capability_details
from strategies.authoring.public_contract import public_authoring_contract
from tests.support.authoring_execution import execution_for_request
from web.domains.codex.execution.process_environment import sdk_process_environment
from web.domains.codex.requests.contract import normalize_request
from web.domains.codex.requests.result_projection import candidate_feedback, public_error, public_run, summary_feedback


def _request(**values):
    return normalize_request(
        {"requirement": "daily trend", "start_date": "20250102", "end_date": "20250331", "min_return": 0, **values}
    )


@pytest.mark.parametrize("mode", ["panel", "target_weight", "single"])
@pytest.mark.parametrize("closes", [(10.0, 11.0, 12.0, 13.0), (13.0, 11.0, 14.0, 9.0)])
def test_public_examples_compile_with_the_real_descriptor_and_remain_neutral(mode, closes):
    from backtest.panel_native import ColumnStore, PanelView, PricePanel
    from strategies.descriptor import LoadedStrategyDescriptor
    from strategies.installation_validation import validate_strategy_source

    request = _request()
    if mode == "target_weight":
        request = _request(portfolio_engine="target_weight")
    elif mode == "single":
        request = _request(run_mode="single", min_return=None, single_stock_code="300001.SZ")
    contract = public_authoring_contract(request, execution=execution_for_request(request))
    source = contract["example"]
    validate_strategy_source(source)
    module = ModuleType("reviewed_public_example")
    exec(compile(source, "public_example.py", "exec"), module.__dict__)
    descriptor = LoadedStrategyDescriptor.build(
        module_path="reviewed_public_example", strategy=module.Strategy(), module=module
    )
    assert descriptor.plan.execution_mode == ("single" if mode == "single" else "panel")
    if mode != "single":
        assert descriptor.plan.feature_plan is not None

    close = np.asarray(closes)
    frame = pd.DataFrame(
        {
            "trade_date": pd.bdate_range("2025-01-02", periods=len(close)),
            "stock_code": "300001.SZ",
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": 100_000.0,
        }
    )
    if mode == "single":
        signals = descriptor.strategy.build_single_signals(frame)
        assert not signals["buy_signal_raw"].any()
        assert not signals["sell_signal_raw"].any()
    else:
        panel = PricePanel.from_frame(frame)
        store = ColumnStore(panel)
        store.register_features(descriptor.strategy.compute_features(PanelView(panel, store)))
        if mode == "target_weight":
            assert not store.column("eligible").any()
        else:
            buy, sell = store.register_signals(descriptor.strategy.compute_signals(PanelView(panel, store)))
            assert not buy.any()
            assert not sell.any()


def test_public_contract_retains_all_capabilities_but_not_implementation_locations():
    request = _request(portfolio_engine="target_weight")
    public = public_authoring_contract(request, execution=execution_for_request(request))
    actual = capability_payload(
        runtime_id="v1",
        portfolio_engine="target_weight",
        run_mode="curve",
        execution=resolve_execution("target_weight", "curve"),
    )
    assert {item["id"] for item in public["capabilities"]} == {item["id"] for item in actual["capabilities"]}
    assert (
        next(item for item in public["capabilities"] if item["id"] == "target_weight_decision")["availability"]
        == "available"
    )
    encoded = json.dumps(public)
    for forbidden in (
        "framework_surfaces",
        "required_runtime_overrides",
        "recipe",
        "source_path",
        "strategies/",
        "backtest.",
        "core.",
        "data.",
    ):
        assert forbidden not in encoded


@pytest.mark.parametrize("engine", ["legacy", "slot", "slot_broker", "broker", "target_weight"])
@pytest.mark.parametrize("mode", ["curve", "assess"])
def test_timing_guidance_distinguishes_engine_support_from_unverified_inputs(engine, mode):
    request = _request(portfolio_engine=engine, run_mode=mode, min_return=None, min_win_rate=0.5)
    original = json.dumps(request, sort_keys=True)
    contract = public_authoring_contract(request, execution=execution_for_request(request))
    timing = contract["timing_selection"]
    constraints = timing["request_constraints"]
    assert constraints["portfolio_engine"] == engine
    assert constraints["run_mode"] == mode
    assert constraints["data_availability"] == "not_inspected"
    assert constraints["market_scope"] == "configured_panel_universe"
    assert constraints["index_board_timing"]["status"] == (
        "unsupported" if engine == "target_weight" else "requires_data"
    )
    capabilities = {item["id"]: item for item in contract["capabilities"]}
    for capability_id in ("index_timing", "board_timing"):
        assert capabilities[capability_id]["availability"] == (
            "unavailable" if engine == "target_weight" else "available"
        )
        if engine == "target_weight":
            assert capabilities[capability_id]["availability_reason"] == constraints["index_board_timing"]["reason"]
    actual = capability_payload(
        runtime_id="v1", portfolio_engine=engine, run_mode=mode, execution=resolve_execution(engine, mode)
    )
    assert set(capabilities) == {item["id"] for item in actual["capabilities"]}
    # Selection guidance carries no ready-made investment formulas in the default prompt.
    assert "examples" not in timing
    design = contract["strategy_design"]
    assert design["record_in"] == "description.profile.buy_logic"
    assert design["mandatory_comparison_runs"] is False
    custom = capability_details("panel_features", request, execution=execution_for_request(request))[
        "custom_cross_section"
    ]
    assert custom["availability"] == "requires_inputs"
    assert custom["data_availability"] == "not_inspected"
    assert custom["builtins_are_exhaustive"] is False
    assert custom["entry_points"]["metadata"] == {"execution_mode": "panel", "feature_scope": "cross_section"}
    assert custom["entry_points"]["requires_builtin_operation"] is False
    assert contract["iteration_feedback"]["fixed_conditions"] is True
    assert contract["iteration_feedback"]["same_strategy"] is True
    assert contract["iteration_feedback"]["stop_on_first_valid_target_pass"] is True
    assert contract["iteration_feedback"]["mandatory_comparison_runs"] is False
    assert json.dumps(request, sort_keys=True) == original


def test_single_timing_guidance_does_not_advertise_a_full_market_panel():
    request = _request(run_mode="single", min_return=None, single_stock_code="300001.SZ")
    constraints = public_authoring_contract(request, execution=execution_for_request(request))["timing_selection"][
        "request_constraints"
    ]
    assert constraints["market_scope"] == "stock_history_only"
    assert constraints["data_availability"] == "not_inspected"
    assert constraints["index_board_timing"]["status"] == "requires_path_verification"
    assert (
        capability_details("panel_features", request, execution=execution_for_request(request))["custom_cross_section"][
            "availability"
        ]
        == "unsupported"
    )
    capabilities = {
        item["id"]: item
        for item in public_authoring_contract(request, execution=execution_for_request(request))["capabilities"]
    }
    assert capabilities["cross_section"]["availability"] == "unavailable"


def test_fixed_rebalance_does_not_advertise_a_custom_feature_hook():
    # Fixed allocations bypass SDK authoring and do not have a panel example;
    # validate the mode boundary without sending them through that unused path.
    request = _request(portfolio_engine="fixed_rebalance", target_weights={"300001.SZ": 1.0})
    custom = capability_details("panel_features", request, execution=execution_for_request(request))[
        "custom_cross_section"
    ]
    assert public_authoring_contract(request, execution=execution_for_request(request))["example"] is None
    assert custom["availability"] == "unsupported"
    assert custom["data_availability"] == "not_inspected"


def test_feedback_omits_private_fields_and_nonfinite_metrics():
    private_marker = "private_file.py:47 unpublished_internal_detail"
    summary = {
        "status": "failed",
        "reason": "causality failure " + private_marker,
        "failure_stage": private_marker,
        "audit": {"status": "fail", "traceback": private_marker},
        "metrics": {"cum_return": 0.1, "max_drawdown": float("nan"), "secret": private_marker, "trade_count": True},
        "objective": {"passed": True, "unmet": [private_marker]},
        "request": {"path": private_marker},
        "strategy_spec": {"source": private_marker},
    }
    result = summary_feedback(summary, _request(min_return=0.2), valid=False, qualified=False)
    assert private_marker not in json.dumps(result)
    assert result["metrics"] == {"cum_return": 0.1}
    assert result["objective"] == {"passed": False, "unmet": ["min_return"]}
    assert result["failure_stage"] == "causality"
    assert result["performance_analysis_allowed"] is False


def test_metric_aliases_prefer_actual_segments_and_remain_stable_on_public_reprojection():
    summary = {
        "status": "completed",
        "metrics": {
            "annualized_return": 0.12,
            "annual_return": 99.0,
            "sharpe": 0.8,
            "sharpe_ratio": 99.0,
            "actual_segment_trade_count": 0,
            "trade_count": 99,
            "actual_segment_avg_trade_return": -0.01,
            "cum_return": 0.10,
        },
    }
    feedback = summary_feedback(summary, _request(), valid=True, qualified=False)
    assert feedback["metrics"] == {
        "annual_return": 0.12,
        "sharpe_ratio": 0.8,
        "trade_count": 0,
        "avg_trade_return": -0.01,
        "cum_return": 0.10,
    }
    public = public_run({"request": _request(), "results": [feedback]})["results"][0]
    assert public["metrics"] == feedback["metrics"]
    assert public["diagnostics_summary"] == feedback["diagnostics_summary"]


@pytest.mark.parametrize("bad", [None, True, "12", float("nan"), float("inf"), 10**400])
def test_invalid_canonical_metric_never_falls_back_to_a_different_legacy_measure(bad):
    result = summary_feedback(
        {"metrics": {"actual_segment_trade_count": bad, "trade_count": 999}}, _request(), valid=False, qualified=False
    )
    assert "trade_count" not in result["metrics"]


def test_diagnostic_projection_is_bounded_idempotent_and_does_not_leak_private_fields():
    private = "private_source.py secret-runtime-value"
    summary = {
        "status": "completed",
        "diagnostics_summary": {
            "path": private,
            "selection": {"basis": private, "observations": {"trade_count": 12, "fill_count": True, "secret": private}},
            "timing": {
                "observations": {
                    "index_timing_enabled": False,
                    "board_timing_enabled": "true",
                    "blocked_candidate_count": float("inf"),
                }
            },
            "holding": {"observations": {"mean_span_sessions": float("nan"), "exit_reason": private}},
            "cost": {"observations": {"commission": 0.0, "total_cost": private}},
        },
    }
    result = summary_feedback(summary, _request(), valid=True, qualified=False)
    diagnostics = result["diagnostics_summary"]
    assert private not in json.dumps(result, allow_nan=False)
    assert diagnostics["selection"]["status"] == "partial"
    assert diagnostics["selection"]["observations"]["trade_count"] == 12
    assert diagnostics["selection"]["observations"]["fill_count"] is None
    assert diagnostics["timing"]["observations"]["index_timing_enabled"] is False
    assert diagnostics["timing"]["observations"]["board_timing_enabled"] is None
    assert diagnostics["holding"]["status"] == "not_collected"
    assert diagnostics["cost"]["observations"]["commission"] == 0.0
    again = public_run({"request": _request(), "results": [result]})["results"][0]
    assert again["diagnostics_summary"] == diagnostics
    assert again["performance_analysis_allowed"] is True


def test_old_persisted_runs_do_not_leak_private_nested_data():
    private = "repository_source_and_runtime_configuration"
    public = public_run(
        {
            "task_id": "codex-" + "a" * 32,
            "error": private,
            "thread_id": private,
            "owner_token": private,
            "current": private,
            "status": "failed",
            "request": {**_request(), "source_path": private, "configuration": private},
            "results": [{"error": private, "failure_stage": private, "objective": {"unmet": [private]}}],
        }
    )
    assert private not in json.dumps(public)
    assert "thread_id" not in public and "owner_token" not in public


def test_exception_feedback_never_echoes_private_text():
    private_marker = "/private/project/config.ini private-token"
    for exception in (
        ValueError(private_marker),
        RuntimeError(private_marker),
        TimeoutError(private_marker),
        MemoryError(private_marker),
    ):
        assert private_marker not in public_error(exception)
        assert private_marker not in json.dumps(candidate_feedback(exception))
    try:
        compile("def broken(:", "strategy.py", "exec")
    except SyntaxError as exc:
        assert candidate_feedback(exc)["diagnostic"]["line"] == 1


def test_conversation_actions_are_business_flags_without_private_session_identity():
    task = {
        "public_contract_version": "web-strategy-authoring-v1",
        "thread_id": "private-thread",
        "native_tools_version": "strategy-tools-v1",
        "request": {"portfolio_engine": "slot_broker"},
        "status": "generating",
        "running": True,
    }
    assert public_run(task)["can_steer"] is True and public_run(task)["can_continue"] is False
    assert public_run({**task, "running": False})["can_continue"] is True
    assert public_run({**task, "running": False, "native_tools_version": None})["can_continue"] is False
    assert "private-thread" not in json.dumps(public_run(task))
    for ending in (
        {"tool_qualified": True},
        {"tool_validated": True},
        {"cancellation_requested": True},
        {"status": "backtesting"},
    ):
        assert public_run({**task, **ending})["can_steer"] is False
    fixed = public_run({**task, "request": {"portfolio_engine": "fixed_rebalance"}})
    assert fixed["can_steer"] is False and fixed["can_continue"] is False
    assert public_run({**task, "running": False, "thread_id": None})["can_continue"] is False


def test_sdk_environment_does_not_inherit_host_secrets_or_plugin_configuration(tmp_path):
    env = sdk_process_environment(
        executable=Path("C:/sdk/python.exe"),
        workspace=tmp_path,
        environ={
            "DATABASE_PASSWORD": "secret",
            "OPENAI_API_KEY": "secret",
            "WEB_ADMIN_TOKEN": "secret",
            "PYTHONPATH": "/private/repository",
            "CODEX_HOME": "/operator/config",
            "PATH": "/private/tools",
        },
    )
    encoded = json.dumps(env)
    assert "secret" not in encoded and "/private" not in encoded and "/operator" not in encoded
    assert "CODEX_HOME" not in env
    assert env["HOME"] == str(tmp_path)


def test_project_and_backtest_controls_inherit_only_their_runtime_settings(tmp_path, monkeypatch):
    from web.domains.codex.execution.process_environment import (
        backtest_process_environment,
        project_process_environment,
    )

    private = {"WEB_ADMIN_TOKEN", "WEB_ACCESS_TOKEN", "WEB_CODEX_USERS_FILE", "TUSHARE_TOKEN", "DATABASE_PASSWORD"}
    for name in sorted(private, key=str.casefold):
        monkeypatch.setenv(name, "fixture-private")
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-provider")
    monkeypatch.setenv("PRICE_PANEL_PATH", str(tmp_path / "panel.parquet"))
    project = project_process_environment(executable=tmp_path / "python", workspace=tmp_path)
    backtest = backtest_process_environment()
    assert not private.intersection(project) and not private.intersection(backtest)
    assert project["OPENAI_API_KEY"] == "fixture-provider" and "OPENAI_API_KEY" not in backtest
    assert backtest["PRICE_PANEL_PATH"] == str(tmp_path / "panel.parquet")


def test_account_home_migrates_only_credentials_and_never_legacy_context(tmp_path, monkeypatch):
    from web.domains.codex.execution import sdk_process as bridge

    repository = tmp_path / "repository"
    legacy = repository / ".local_tools" / "codex_home"
    legacy.mkdir(parents=True)
    (legacy / "auth.json").write_text('{"fixture":"oauth"}', encoding="utf-8")
    (legacy / "config.toml").write_text("private_configuration", encoding="utf-8")
    (legacy / "history.jsonl").write_text("private_conversation", encoding="utf-8")
    monkeypatch.setattr(bridge, "ROOT", repository)
    monkeypatch.setattr(bridge, "cache_root", lambda: tmp_path / "cache")
    monkeypatch.delenv("WEB_CODEX_HOME", raising=False)
    home = bridge.account_home()
    assert not home.is_relative_to(repository)
    assert sorted(path.name for path in home.iterdir()) == ["auth.json"]
    assert (home / "auth.json").read_bytes() == (legacy / "auth.json").read_bytes()
    (home / "auth.json").write_text('{"fixture":"existing"}', encoding="utf-8")
    assert bridge.account_home() == home
    assert "existing" in (home / "auth.json").read_text(encoding="utf-8")
    monkeypatch.setenv("WEB_CODEX_HOME", str(repository / "configured_home"))
    with pytest.raises(RuntimeError):
        bridge.account_home()


def test_new_candidate_and_durable_artifacts_are_outside_repository(tmp_path, monkeypatch):
    from web.domains.codex import service

    repository = tmp_path / "repository"
    monkeypatch.setattr(service.runs, "ROOT", repository)
    monkeypatch.setattr(service.runs, "temporary_workspace_dir", lambda *args: tmp_path / "drafts")
    monkeypatch.setattr(service.runs, "cache_root", lambda: tmp_path / "cache")
    monkeypatch.setattr(service.runs, "get_run", lambda task: {"artifact_storage_version": 2})
    monkeypatch.setattr(service.runs, "run_state", lambda task: None)
    source, artifacts = service.runs.paths("codex-" + "a" * 32)
    assert not source.is_relative_to(repository) and not artifacts.is_relative_to(repository)
    monkeypatch.setattr(service.runs, "cache_root", lambda: repository / "unsafe_cache")
    with pytest.raises(service.CodexRequestError):
        service.runs.paths("codex-" + "a" * 32)
