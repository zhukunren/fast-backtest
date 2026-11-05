"""Shared author contracts, real source inventories and fail-closed decisions."""

import json
from types import ModuleType

import numpy as np
import pandas as pd
import pytest

from app.authoring_inputs import inspect_task_inputs, project_input_inventory
from strategies.authoring.public_contract import public_authoring_contract
from strategies.authoring.run_validity import assess_run
from web.codex_contract import execution_overrides, normalize_request, qualified, valid_backtest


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
    assert result == public_authoring_contract(seen["request"], data_inventory=inventory)
    assert seen["request"]["start_date"] == "20250102"
    assert seen["cfg"].portfolio.engine == "legacy"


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
    assessment = assess_run(summary)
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
    assert assess_run(summary)["targets_met"] is False


def test_fixed_request_mismatch_is_invalid_even_when_metrics_pass():
    request = _request()
    summary = _summary(request)
    summary["execution_contract"]["transaction_cost.enable"] = False
    assert not valid_backtest(summary, request)
    assert (
        "execution_mismatch"
        in assess_run(summary, request=request, execution_overrides=execution_overrides(request))["invalid_reasons"]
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

    source = public_authoring_contract(_request())["example"]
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

    source = public_authoring_contract(_request())["example"]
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
