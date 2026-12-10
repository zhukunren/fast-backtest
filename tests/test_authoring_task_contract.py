"""Shared author contracts, real source inventories and fail-closed decisions."""

import json
from types import ModuleType

import numpy as np
import pandas as pd
import pytest

from app.authoring_inputs import inspect_task_inputs, project_input_inventory
from strategies.authoring.public_contract import public_authoring_contract
from strategies.authoring.run_validity import assess_run, attach_run_validity
from tests_support.authoring_execution import execution_for_request, execution_for_summary
from web.domains.codex.requests.contract import execution_overrides, normalize_request, qualified, valid_backtest


def test_task_brief_binds_targets_input_facts_and_actual_mode():
    request = {
        "start_date": "20240101",
        "end_date": "20240628",
        "portfolio_engine": "legacy",
        "run_mode": "curve",
        "portfolio_num_j": 3,
        "portfolio_num_i": 2,
        "min_return": 3.0,
        "min_win_rate": 0.6,
    }
    inventory = {
        "status": "available",
        "fields": [
            {
                "name": "amount",
                "availability": "partial",
                "unit": "CNY_thousand",
                "last_valid_date": "20240627",
                "path": "private input path",
            }
        ],
    }
    brief = public_authoring_contract(request, data_inventory=inventory, execution=execution_for_request(request))[
        "task_brief"
    ]
    assert brief["fixed_request"] == request
    assert brief["observed_inputs"] == [
        {"name": "amount", "availability": "partial", "unit": "CNY_thousand", "last_valid_date": "20240627"}
    ]
    assert brief["required_hooks"] == ["compute_features", "compute_signals"]
    assert public_authoring_contract(
        {**request, "run_mode": "single"}, execution=execution_for_request({**request, "run_mode": "single"})
    )["task_brief"]["required_hooks"] == ["build_single_signals"]
    assert (
        public_authoring_contract(
            {**request, "portfolio_engine": "fixed_rebalance"},
            execution=execution_for_request({**request, "portfolio_engine": "fixed_rebalance"}),
        )["task_brief"]["required_hooks"]
        == []
    )


def test_cli_contract_includes_the_fixed_performance_targets(monkeypatch, capsys):
    from tools.codex_strategy import main

    monkeypatch.setattr("app.authoring_inputs.inspect_task_inputs", lambda **kwargs: {"status": "not_inspected"})
    assert main(["contract", "--min-return", "3", "--min-win-rate", ".6", "--max-drawdown", ".3", "--json"]) == 0
    brief = json.loads(capsys.readouterr().out)["task_brief"]
    fixed = brief["fixed_request"]
    assert fixed["min_return"] == 3
    assert fixed["min_win_rate"] == 0.6
    assert fixed["max_drawdown"] == 0.3
    assert brief["local_argv_template"][:5] == [
        "python",
        "tools/codex_strategy.py",
        "backtest",
        "--module",
        "<strategy_module>",
    ]
    assert brief["local_argv_template"][brief["local_argv_template"].index("--min-return") + 1] == "3.0"


def _request():
    return normalize_request(
        {"requirement": "fixture", "start_date": "20250102", "end_date": "20250106", "min_return": 0.1}
    )


def _summary(request):
    return {
        "ok": True,
        "status": "completed",
        "audit": {"status": "pass"},
        "contract_check": {"ok": True},
        "request": {
            "start_time": request["start_date"],
            "end_time": request["end_date"],
            "objective": {"min_return": 0.1},
        },
        "execution_contract": execution_overrides(request),
        "strategy_spec": {key: request[key] for key in ("portfolio_num_j", "portfolio_num_i")},
        "metrics": {"cum_return": 0.2},
        "objective": {"passed": True},
    }


def test_cli_contract_uses_public_contract_with_task_inputs(monkeypatch, capsys):
    from tools.codex_strategy import main

    seen = {}
    inventory = {"status": "empty", "row_count": 0, "fields": []}

    def inspect(**kwargs):
        seen.update(kwargs)
        return inventory

    monkeypatch.setattr("app.authoring_inputs.inspect_task_inputs", inspect)
    assert (
        main(
            [
                "contract",
                "--start-time",
                "20250102",
                "--end-time",
                "20250106",
                "--run-mode",
                "curve",
                "--portfolio-engine",
                "legacy",
                "--json",
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result == public_authoring_contract(
        seen["request"], data_inventory=inventory, execution=execution_for_request(seen["request"])
    )
    assert seen["request"]["start_date"] == "20250102"
    assert seen["cfg"].portfolio.engine == "legacy"


def test_contract_inspects_the_overridden_panel_window_universe_and_fields(monkeypatch, capsys, tmp_path):
    from tools.codex_strategy import main

    seen = {}

    def inspect(**kwargs):
        seen.update(kwargs)
        return {"status": "empty", "fields": []}

    monkeypatch.setattr("app.authoring_inputs.inspect_task_inputs", inspect)
    panel = tmp_path / "different_panel.parquet"
    assert (
        main(
            [
                "contract",
                "--start-time",
                "20240102",
                "--end-time",
                "20240301",
                "--panel-path",
                str(panel),
                "--override",
                "portfolio.engine=legacy",
                "--override",
                "run.run_mode=assess",
                "--override",
                'backtest.universe_prefixes=["300"]',
                "--override",
                "transaction_cost.enable=true",
                "--input-field",
                "amount",
                "--json",
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["data_inventory"]["status"] == "empty"
    assert str(seen["cfg"].panel.path) == str(panel)
    assert str(seen["cfg"].backtest.start_time) == "20240102"
    assert str(seen["cfg"].backtest.end_time) == "20240301"
    assert seen["cfg"].backtest.universe_prefixes == ("300",)
    assert seen["cfg"].transaction_cost.enable is True
    assert seen["request"]["run_mode"] == "assess"
    assert seen["price_columns"] == ["amount"]


@pytest.mark.parametrize("mode", ["curve", "assess"])
def test_contract_dynamic_flags_apply_the_backtest_execution_settings(mode, monkeypatch, capsys):
    from tools.agent_strategy_backtest import target_weight_execution_overrides
    from tools.codex_strategy import main

    seen = {}

    def inspect(**kwargs):
        seen.update(kwargs)
        return {"status": "not_inspected"}

    monkeypatch.setattr("app.authoring_inputs.inspect_task_inputs", inspect)
    assert main(["contract", f"--target-weight-{mode}", "--json"]) == 0
    capsys.readouterr()
    assert seen["request"]["portfolio_engine"] == "target_weight"
    assert seen["request"]["run_mode"] == mode
    for key, expected in target_weight_execution_overrides(run_mode=mode).items():
        value = seen["cfg"]
        for component in key.split("."):
            value = getattr(value, component)
        assert getattr(value, "value", value) == expected


@pytest.mark.parametrize(
    "arguments",
    [
        ["--portfolio-engine", "legacy", "--override", "portfolio.engine=target_weight"],
        ["--target-weight-curve", "--override", "run.exec_buy_timing=close"],
        ["--override", "panel.path=other.parquet"],
        ["--override", "paths.data_root=elsewhere"],
        ["--override", "tushare.token=secret"],
    ],
)
def test_contract_rejects_conflicting_or_protected_overrides(arguments, monkeypatch):
    from tools.codex_strategy import main

    def unexpected(**kwargs):
        pytest.fail("rejected requests must not inspect inputs")

    monkeypatch.setattr("app.authoring_inputs.inspect_task_inputs", unexpected)
    with pytest.raises(SystemExit) as error:
        main(["contract", *arguments])
    assert error.value.code == 2


@pytest.mark.parametrize("audit", ["pass", "warn"])
@pytest.mark.parametrize("advice", ["inspect_protocol_evidence", "promotion_review"])
def test_ordinary_valid_target_pass_stops_without_formal_research(audit, advice):
    summary = _summary(_request())
    summary["audit"] = {"status": audit}
    summary.update(suggested_next_action=advice, promotable=True)
    attach_run_validity(summary, resolved_execution=execution_for_summary(summary))
    assert summary["run_valid"] is True
    assert summary["targets_met"] is True
    assert summary["suggested_decision"] == "stop"
    assert summary["suggested_next_action"] == "stop_and_preserve"
    assert summary["promotable"] is summary["promotion_ready"] is False
    assert summary["audit"]["status"] == audit


@pytest.mark.parametrize("promotion_marker", ["promotion_check", "static_check_profile", "static_profile"])
def test_explicit_promotion_keeps_its_formal_advice(promotion_marker):
    summary = _summary(_request())
    if promotion_marker == "static_profile":
        summary["static_check"] = {"profile": "promotion"}
    else:
        summary["request"][promotion_marker] = True if promotion_marker == "promotion_check" else "promotion"
    summary["suggested_next_action"] = "promotion_review"
    attach_run_validity(summary, resolved_execution=execution_for_summary(summary))
    assert summary["suggested_next_action"] == "promotion_review"


@pytest.mark.parametrize("state", ["invalid", "unmet", "no_targets"])
def test_stop_advice_requires_a_valid_requested_target_pass(state):
    summary = _summary(_request())
    if state == "invalid":
        summary["audit"]["status"] = "fail"
    elif state == "unmet":
        summary["metrics"]["cum_return"] = -0.1
    else:
        summary["request"]["objective"] = {}
        summary["objective"]["passed"] = None
    attach_run_validity(summary, resolved_execution=execution_for_summary(summary))
    assert summary.get("suggested_next_action") != "stop_and_preserve"


@pytest.mark.parametrize("fault", ["future", "audit", "contract", "runtime", "none"])
def test_local_and_web_share_validity_and_never_trust_a_stored_pass(fault):
    request = _request()
    summary = _summary(request)
    summary.update(run_valid=True, qualified=True, targets_met=True)
    if fault == "future":
        summary["static_check"] = {"reports": [{"issues": [{"severity": "error", "code": "future_data_shift"}]}]}
    elif fault == "audit":
        summary["audit"] = {"status": "fail"}
    elif fault == "contract":
        summary["contract_check"] = {"ok": False}
    elif fault == "runtime":
        summary["ok"] = False
    assessment = assess_run(summary, resolved_execution=execution_for_summary(summary))
    assert assessment["run_valid"] is (fault == "none")
    assert valid_backtest(summary, request) == assessment["run_valid"]
    assert qualified(summary, request) == assessment["qualified"]
    if fault != "none":
        assert assessment["targets_met"] is None
        assert assessment["iteration_status"] == "invalid"


@pytest.mark.parametrize("value", [True, "1", float("nan"), float("inf"), 10**400, -0.1])
def test_targets_are_rechecked_against_actual_finite_metrics(value):
    request = _request()
    summary = _summary(request)
    summary["metrics"]["cum_return"] = value
    assert not qualified(summary, request)
    assert assess_run(summary, resolved_execution=execution_for_summary(summary))["targets_met"] is False


def test_fixed_request_mismatch_is_invalid_even_when_metrics_pass():
    request = _request()
    summary = _summary(request)
    summary["execution_contract"]["transaction_cost.enable"] = False
    assert not valid_backtest(summary, request)
    assert (
        "execution_mismatch"
        in assess_run(
            summary,
            request=request,
            execution_overrides=execution_overrides(request),
            resolved_execution=execution_for_summary(summary, request),
        )["invalid_reasons"]
    )


def test_inventory_scans_only_task_rows_and_preserves_missingness(tmp_path):
    from config import apply_config_overrides, get_config

    path = tmp_path / "panel.parquet"
    dates = pd.to_datetime(["2025-01-01", "2025-01-02", "2025-01-03", "2025-01-06"])
    frame = pd.DataFrame({"trade_date": list(dates) * 2, "stock_code": ["300001.SZ"] * 4 + ["300002.SZ"] * 4})
    for name in ("open", "high", "low", "close", "volume"):
        frame[name] = 10.0
    frame["amount"] = [99, None, np.inf, 10, 99, 99, 99, 99]
    frame["net_mf_amount"] = np.nan
    frame.to_parquet(path, index=False)
    path.with_suffix(".manifest.json").write_text(
        json.dumps(
            {
                "rows": 8,
                "stocks": 2,
                "columns": list(frame.columns),
                "min_trade_date": "20250101",
                "max_trade_date": "20250106",
            }
        ),
        encoding="utf-8",
    )
    cfg = apply_config_overrides(get_config(), {"panel.path": str(path), "panel.source": "parquet"})
    request = _request()
    result = inspect_task_inputs(cfg=cfg, request=request, stock_codes=["300001.SZ"], price_columns=["amount"])
    assert result["status"] == "available", result
    assert result["row_count"] == 3 and result["stock_count"] == 1
    fields = {item["name"]: item for item in result["fields"]}
    assert (
        fields["amount"]["null_count"] == fields["amount"]["nonfinite_count"] == fields["amount"]["usable_count"] == 1
    )
    assert fields["amount"]["first_valid_date"] == "20250106"
    assert fields["amount"]["unit"] == "CNY_thousand"
    assert fields["amount"]["requested"]
    assert fields["net_mf_amount"]["availability"] == "all_missing"
    assert fields["float_share"]["availability"] == "absent"
    assert str(tmp_path) not in json.dumps(result)
    public = project_input_inventory({**result, "secret": str(tmp_path)})
    assert project_input_inventory(public) == public
    assert str(tmp_path) not in json.dumps(public)
    # A changed physical source invalidates the cached inspection.
    frame["amount"] = 12.0
    frame.to_parquet(path, index=False)
    changed = inspect_task_inputs(cfg=cfg, request=request, stock_codes=["300001.SZ"])
    assert next(item for item in changed["fields"] if item["name"] == "amount")["availability"] == "complete"


class _FixtureWorker:
    """Repository-owned fixture transport; does not claim OS isolation."""

    def call(self, op, **request):
        from strategies.isolation import worker
        from strategies.isolation.protocol import MessageAssembler, message_frames

        def transport(value):
            assembler = MessageAssembler(max_array_bytes=1024**2)
            result = None
            for frame in message_frames(value):
                result = assembler.feed(frame)
            return result

        if op == "load":
            request = {
                **request,
                "source": request["source"].replace(
                    "from strategies.api import", "from strategies.isolation.public_api import"
                ),
            }
            self.strategy, manifest = worker._load_candidate(request, None)
            return manifest
        if op == "reset":
            self.strategy.reset_runtime_state()
            return {}
        return transport(worker._compute_candidate(transport(request), self.strategy, op))


@pytest.mark.parametrize("empty", [False, True])
def test_graphless_public_hook_uses_same_executor_and_financial_checks(empty):
    from backtest.engines.decision_program_executor import DecisionProgramExecutor
    from core.panel_native import PricePanel
    from strategies.descriptor import LoadedStrategyDescriptor
    from strategies.isolation.adapter import isolated_descriptor

    source = public_authoring_contract(_request(), execution=execution_for_request(_request()))["example"]
    assert "Strategy.FEATURE_GRAPH =" not in source
    if empty:
        source = source.replace("columns={'score': np.zeros(panel.row_count, dtype='float64')}", "columns={}")
        source = source.replace(
            "dtype=bool), columns={})", "dtype=bool), columns={'score': np.zeros(panel.row_count)})"
        )
    frame = pd.DataFrame({"stock_code": ["300001.SZ"] * 4, "trade_date": pd.bdate_range("2025-01-02", periods=4)})
    for name in ("open", "high", "low", "close", "volume"):
        frame[name] = np.arange(4, dtype=float) + 10
    panel = PricePanel.from_frame(frame)
    module = ModuleType("fixture_strategy")
    exec(source, module.__dict__)
    local = LoadedStrategyDescriptor.build(module_path="fixture_strategy", strategy=module.Strategy(), module=module)
    remote = isolated_descriptor(source=source, session=_FixtureWorker(), owner="fixture_strategy")
    results = []
    for descriptor in (local, remote):
        executor = DecisionProgramExecutor(
            descriptor=descriptor, strategy=descriptor.strategy, spec=descriptor.spec, profile_timing=False, timings={}
        )
        results.append(executor.execute(panel))
    np.testing.assert_array_equal(results[0].buy_raw, results[1].buy_raw)
    np.testing.assert_array_equal(results[0].column_store.column("score"), results[1].column_store.column("score"))


@pytest.mark.parametrize("fault", ["future", "overwrite", "signal_dtype"])
def test_graphless_isolated_hook_still_rejects_financial_faults(fault):
    from backtest.engines.decision_program_executor import DecisionProgramExecutor
    from core.exceptions import DataValidationError
    from core.panel_native import PricePanel
    from strategies.isolation.adapter import isolated_descriptor

    source = public_authoring_contract(_request(), execution=execution_for_request(_request()))["example"]
    if fault == "future":
        source = source.replace(
            "np.zeros(panel.row_count, dtype='float64')", "np.full(panel.row_count, panel.column('close')[-1])"
        )
    elif fault == "overwrite":
        source = source.replace("columns={'score':", "columns={'close':")
    else:
        source = source.replace(
            "buy_raw=np.zeros(panel.row_count, dtype=bool)", "buy_raw=np.zeros(panel.row_count, dtype=int)"
        )
    frame = pd.DataFrame({"stock_code": ["300001.SZ"] * 4, "trade_date": pd.bdate_range("2025-01-02", periods=4)})
    for name in ("open", "high", "low", "close", "volume"):
        frame[name] = np.arange(4, dtype=float) + 10
    descriptor = isolated_descriptor(source=source, session=_FixtureWorker(), owner="fixture_strategy")
    executor = DecisionProgramExecutor(
        descriptor=descriptor, strategy=descriptor.strategy, spec=descriptor.spec, profile_timing=False, timings={}
    )
    with pytest.raises(DataValidationError, match="isolated_financial_contract_failed"):
        executor.execute(PricePanel.from_frame(frame))
