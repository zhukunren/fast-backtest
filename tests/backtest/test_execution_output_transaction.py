from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import app.backtest_session_service as session_service
from app.runtime_host import CancellationToken, RuntimeCancelledError, RuntimeHost
from app.runtime_request import SessionRequest
from backtest.artifacts import current_pointer_path, has_pending_generation, resolve_current_generation
from backtest.artifacts.runtime import project_run_result_artifacts
from backtest.context import RunControl, prepare_backtest
from backtest.orchestration import run_prepared_backtest
from backtest.result import SinglePayload
from config import apply_config_overrides
from core.contracts.execution import get_execution_policy
from strategies.api import load_strategy_descriptor
from tests.backtest import test_prepared_backtest as preparation_fixtures
from tests.support.run_result_factory import single_result
from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result

offline_inputs = preparation_fixtures.offline_inputs


def _prepare(cfg, *, artifact_policy="full"):
    descriptor = load_strategy_descriptor(cfg.strategy.module)
    fixed = cfg.portfolio.engine == "fixed_rebalance"
    return prepare_backtest(
        cfg=cfg,
        spec=None if fixed else descriptor.spec,
        execution_policy=get_execution_policy(cfg),
        risk_cfg=descriptor.risk_control,
        strategy=None if fixed else descriptor.strategy,
        strategy_descriptor=None if fixed else descriptor,
        artifact_policy=artifact_policy,
    )


def _output_tree(cfg):
    root = Path(cfg.paths.signal_data).parent
    return [
        (path.relative_to(root).as_posix(), path.read_bytes() if path.is_file() else None)
        for path in sorted(root.rglob("*"), key=lambda path: str(path).casefold())
    ]


@pytest.mark.parametrize("artifact_policy", ["none", "full"])
@pytest.mark.parametrize(
    ("engine", "mode"),
    [
        (engine, mode)
        for engine in ("legacy", "slot", "slot_broker", "broker", "target_weight")
        for mode in ("curve", "assess")
    ]
    + [("fixed_rebalance", "curve")],
)
def test_prepared_computation_has_no_output_side_effects(offline_inputs, monkeypatch, engine, mode, artifact_policy):
    cfg = apply_config_overrides(
        offline_inputs,
        {
            "portfolio.engine": engine,
            "run.run_mode": mode,
            "run.plot_net_value": True,
            "strategy.module": (
                "strategy_library.builtin.target_weight_smoke"
                if engine == "target_weight"
                else offline_inputs.strategy.module
            ),
        },
    )
    prepared = _prepare(cfg, artifact_policy=artifact_policy)
    before = _output_tree(cfg)

    def forbidden(*args, **kwargs):
        pytest.fail("computation reached output locking, publication or plotting")

    monkeypatch.setattr("backtest.artifacts.output_run_lock", forbidden)
    monkeypatch.setattr("core.runtime.output_lock.output_run_lock", forbidden)
    monkeypatch.setattr("backtest.artifacts.write_run_result_artifacts", forbidden)
    monkeypatch.setattr("backtest.artifacts.runtime.write_run_result_artifacts", forbidden)
    monkeypatch.setattr("backtest.netvalue.plot.plot_net_value", forbidden)
    monkeypatch.setattr("strategies.spec.write_complete_strategy_spec", forbidden)
    result = run_prepared_backtest(prepared, run_id="compute-only")
    assert result.payload is not None
    assert _output_tree(cfg) == before


def test_one_calculation_supports_cli_and_web_projections(offline_inputs, monkeypatch):
    from web.exporter import WebPayloadProjection, build_net_value_payload, use_web_payload_projection

    prepared = _prepare(offline_inputs)
    result = run_prepared_backtest(prepared, run_id="shared-result")
    expected = financial_digest_from_result(result)

    def unexpected_recompute(*args, **kwargs):
        pytest.fail("a result projection attempted to run the engine")

    monkeypatch.setattr("backtest.orchestration.runner.BacktestOrchestrator.run", unexpected_recompute)
    projected = project_run_result_artifacts(
        cfg=prepared.cfg,
        result=result,
        strategy_descriptor=prepared.strategy_descriptor,
        control=RunControl(),
        defer_publish=False,
    )
    assert projected.payload is result.payload
    assert financial_digest_from_result(projected) == expected
    assert resolve_current_generation(Path(prepared.cfg.paths.signal_data).parent).generation_id == "shared-result"
    projection = WebPayloadProjection(result)
    with use_web_payload_projection(projection):
        first = build_net_value_payload(result)
        second = build_net_value_payload(result)
    assert first is second
    assert first is not None
    assert financial_digest_from_result(result) == expected


def test_single_computation_returns_reusable_frames_without_writing_or_plotting(tmp_path, monkeypatch):
    from backtest.runners.single import compute_single_stock

    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    signal = pd.DataFrame({"trade_date": dates, "direction": ["buy", "sell"]})
    price = pd.DataFrame({"trade_date": dates, "close": [10.0, 11.0]})
    trades = pd.DataFrame({"买入日": [dates[0]], "卖出日": [dates[1]]})
    calls = []

    def one_stock(*args, **kwargs):
        calls.append(kwargs)
        assert kwargs["write_outputs"] is False
        return {
            "equity_curve": pd.DataFrame({"trade_date": dates, "equity": [1.0, 1.1]}),
            "signal_df": signal,
            "price_df": price,
            "trades_df": trades,
        }

    def forbidden(*args, **kwargs):
        pytest.fail("single computation wrote or displayed output")

    cfg = SimpleNamespace(
        backtest=SimpleNamespace(default_stock_code="300001.SZ"),
        strategy=SimpleNamespace(module="test.single"),
        run=SimpleNamespace(plot_net_value=True),
        paths=SimpleNamespace(signal_data=tmp_path / "signal_data"),
    )
    monkeypatch.setattr("backtest.runners.single.backtest_one_stock", one_stock)
    monkeypatch.setattr("backtest.netvalue.plot.plot_net_value", forbidden)
    monkeypatch.setattr("backtest.reporting.single_stock_outputs.write_single_stock_outputs", forbidden)
    payload = compute_single_stock(
        cfg=cfg, spec=object(), start_time="20240102", end_time="20240103", execution_policy=object()
    )
    assert len(calls) == 1
    assert payload.signal_df is signal and payload.price_df is price and payload.trades_df is trades
    assert not list(tmp_path.iterdir())


def test_single_csv_projection_uses_result_frames_and_never_stale_files(tmp_path):
    from backtest.reporting.artifact_outputs import write_run_result_outputs

    cfg = SimpleNamespace(
        backtest=SimpleNamespace(default_stock_code="300001.SZ"),
        paths=SimpleNamespace(
            signal_data=tmp_path / "signal_data", stock_data=tmp_path / "stock_data", trade_data=tmp_path / "trade_data"
        ),
    )
    frame = pd.DataFrame({"value": [42]})
    result = single_result(frame=frame)
    result = replace(result, payload=SinglePayload(frame, frame, frame, frame))
    first = write_run_result_outputs(cfg=cfg, result=result)
    assert {source.catalog_key for source in first} == {"single_signal", "single_price", "single_trades"}
    for source in first:
        pd.testing.assert_frame_equal(pd.read_csv(source.path), frame)
    empty = replace(result, payload=SinglePayload(frame))
    assert write_run_result_outputs(cfg=cfg, result=empty) == ()


def test_single_result_frames_match_the_existing_single_stock_exports(tmp_path):
    from backtest.reporting.artifact_outputs import write_run_result_outputs
    from backtest.runners.one_stock import backtest_one_stock
    from backtest.runners.single import compute_single_stock
    from config import get_config
    from strategies.protocol import StrategyPlan
    from tests.backtest.test_e2e_smoke_single_mode import _prepare_sample_data, _with_env

    sample = tmp_path / "single-inputs"
    _prepare_sample_data(sample)
    with _with_env(sample):
        cfg = apply_config_overrides(get_config(reload=True), {"panel.daily_fields": ()})
        descriptor = load_strategy_descriptor(cfg.strategy.module)

        def signals(frame):
            out = frame.sort_values("trade_date", kind="mergesort").reset_index(drop=True).copy()
            out["score"] = 0.0
            out["buy_signal_raw"] = False
            out["sell_signal_raw"] = False
            out.loc[1, "buy_signal_raw"] = True
            out.loc[len(out) - 2, "sell_signal_raw"] = True
            return out

        strategy = SimpleNamespace(build_single_signals=signals)
        plan = StrategyPlan.compile(module_path="test.single", strategy=strategy, execution_mode="single")
        common = {
            "cfg": cfg,
            "spec": descriptor.spec,
            "strategy": strategy,
            "strategy_plan": plan,
            "execution_policy": get_execution_policy(cfg),
        }
        reference = backtest_one_stock(
            cfg.backtest.default_stock_code, "20250102", "20250131", return_payload=True, write_outputs=True, **common
        )
        paths = [
            Path(cfg.paths.signal_data) / f"{cfg.backtest.default_stock_code}_signal.csv",
            Path(cfg.paths.stock_data) / f"{cfg.backtest.default_stock_code}_data.csv",
            Path(cfg.paths.trade_data) / f"{cfg.backtest.default_stock_code}_trades.csv",
        ]
        expected = {path: path.read_bytes() for path in paths}
        payload = compute_single_stock(
            start_time="20250102", end_time="20250131", include_artifact_details=True, **common
        )
        assert payload.frame is not None
        assert payload.frame["sum_net_value"].tolist() == reference["equity_curve"]["equity"].tolist()
        result = replace(single_result(frame=payload.frame), payload=payload)
        sources = write_run_result_outputs(cfg=cfg, result=result)
        assert {source.path for source in sources} == set(expected)
        assert {source.path: source.path.read_bytes() for source in sources} == expected


@pytest.mark.parametrize("interruption", ["projection", "diagnostics", "cancel", "publication"])
def test_session_output_failure_keeps_previous_generation(offline_inputs, monkeypatch, interruption):
    import app.session_metadata as metadata
    from app.diagnostics_service import BacktestDiagnosticsService

    host = RuntimeHost(memory_budget_bytes=64 * 1024**2)
    root = Path(offline_inputs.paths.signal_data).parent
    original_stage = session_service.stage_session_result
    captured = []
    original_error = OSError("output transaction interrupted")

    def stage(ctx, result):
        assert not has_pending_generation(root, ctx.run_id)
        projected = original_stage(ctx, result)
        assert has_pending_generation(root, ctx.run_id)
        captured.append(ctx)
        if interruption == "projection":
            raise original_error
        if interruption == "cancel":
            assert host.cancel(ctx.run_id)
        return projected

    def fail(*args, **kwargs):
        raise original_error

    try:
        initial = session_service.run_backtest_session(
            SessionRequest.from_config(offline_inputs, artifact_policy="full"),
            runtime_host=host,
            print_summary=False,
            raw_print=lambda *_: None,
        )
        pointer = current_pointer_path(root).read_bytes()
        monkeypatch.setattr(session_service, "stage_session_result", stage)
        if interruption == "diagnostics":
            monkeypatch.setattr(BacktestDiagnosticsService, "collect_and_write", fail)
        elif interruption == "publication":
            monkeypatch.setattr(metadata, "publish_artifact_generation", fail)
        with pytest.raises(RuntimeCancelledError if interruption == "cancel" else OSError) as raised:
            session_service.run_backtest_session(
                SessionRequest.from_config(offline_inputs, artifact_policy="full"),
                runtime_host=host,
                print_summary=False,
                raw_print=lambda *_: None,
            )
        if interruption != "cancel":
            assert raised.value is original_error
        assert len(captured) == 1
        ctx = captured[0]
        assert ctx.meta["extra"]["status"] == ("cancelled" if interruption == "cancel" else "failed")
        assert not has_pending_generation(root, ctx.run_id)
        assert current_pointer_path(root).read_bytes() == pointer
        assert resolve_current_generation(root).generation_id == initial.ctx.run_id
        assert host.budget.stats()["used_memory_bytes"] == 0
    finally:
        host.close()


def test_cancelled_projection_does_not_create_output_directory(tmp_path):
    cfg = SimpleNamespace(paths=SimpleNamespace(signal_data=tmp_path / "absent" / "signal_data"))
    token = CancellationToken()
    token.cancel()
    result = single_result()
    result = replace(result, identity=replace(result.identity, strategy_name=None))
    with pytest.raises(RuntimeCancelledError):
        project_run_result_artifacts(
            cfg=cfg,
            result=result,
            strategy_descriptor=None,
            control=RunControl(cancellation_check=token.raise_if_cancelled, completion_check=token.begin_completion),
            defer_publish=False,
        )
    assert not (tmp_path / "absent").exists()
