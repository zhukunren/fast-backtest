from __future__ import annotations

import logging
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.artifacts import ArtifactPolicy
from backtest.decisions import DecisionBatch, DecisionIdentity, TargetWeightDecision, TargetWeightDecisionArtifacts
from backtest.engines import EngineResult, LedgerAssessmentSource, SegmentAssessmentSource
from backtest.orchestration import BacktestOrchestrator
from backtest.panel_native import ColumnStore
from backtest.pipeline_result import SignalPipelineResult
from backtest.result import AssessPayload, CurvePayload, RebalanceExecutionArtifacts, SinglePayload
from core.exceptions import DataSourceError, DataValidationError
from tests.support.backtest_execution import build_test_context, compute_test_backtest
from tests.support.panel_native_fixtures import make_panel_selection, make_quote_store
from tests.support.run_result_factory import ledger_execution, vectorized_execution

pytestmark = pytest.mark.integration


def _make_cfg(tmp_path: Path, *, mode: str = "curve", engine: str = "legacy"):
    return SimpleNamespace(
        run=SimpleNamespace(
            run_mode=mode,
            profile_timing=False,
            build_topn_trade_segments_report=False,
            plot_net_value=False,
            quiet=True,
            compute_metrics=False,
        ),
        backtest=SimpleNamespace(default_stock_code="000001.SZ"),
        portfolio=SimpleNamespace(
            engine=engine, initial_capital=1_000_000.0, lot_size=100, cash_buffer_pct=0.0, allow_partial_fill=True
        ),
        performance=SimpleNamespace(net_value_jit=False),
        transaction_cost=SimpleNamespace(
            enable=False,
            commission_rate=0.0,
            min_commission=0.0,
            stamp_duty_rate=0.0,
            slippage_bps=0.0,
            include_buy_commission=True,
            include_sell_commission=True,
        ),
        trade_constraints=SimpleNamespace(),
        strategy=SimpleNamespace(module="strategy_library.builtin.__not_loaded__"),
        fixed_rebalance=SimpleNamespace(symbol_type="stock", rebalance_frequency="monthly"),
        tushare=SimpleNamespace(exchange="SSE", token="test-token"),
        paths=SimpleNamespace(
            repo_root=tmp_path,
            signal_data=tmp_path / "signal_data",
            return_date=tmp_path / "return_date",
            return_date_with_returns=tmp_path / "return_date_with_returns",
            net_value_unique_date=tmp_path / "net_value_unique_date",
        ),
    )


def _make_spec():
    return SimpleNamespace(top_n=1, sort_spec=[("score", False)], portfolio_num_j=1, portfolio_num_i=1)


def _make_policy():
    return SimpleNamespace(
        buy_timing="next_open", sell_timing="signal_close", shift_t1_sell=False, allow_intraday=False
    )


def _make_risk_policy():
    return SimpleNamespace(enabled=False)


def _identity_panel(panel: pd.DataFrame) -> pd.DataFrame:
    return panel


_PANEL_STRATEGY = SimpleNamespace(compute_features=lambda panel: None, compute_signals=lambda panel: None)
_PANEL_DESCRIPTOR = SimpleNamespace(strategy=_PANEL_STRATEGY, contract=object())
_SINGLE_STRATEGY = SimpleNamespace(build_single_signals=_identity_panel)


def _panel_runtime_kwargs() -> dict[str, object]:
    return {"strategy": _PANEL_STRATEGY, "strategy_descriptor": _PANEL_DESCRIPTOR}


def _pipeline_with_topn(*, stock_codes: tuple[object, ...] = ("000001.SZ",)) -> SignalPipelineResult:
    trade_days = pd.DatetimeIndex(["2024-01-02", "2024-01-03"])
    topn_df = pd.DataFrame(
        {
            "trade_date": [trade_days[0]] * len(stock_codes),
            "stock_code": list(stock_codes),
            "direction": ["buy"] * len(stock_codes),
            "score": list(range(len(stock_codes), 0, -1)),
        }
    )
    valid_codes = sorted(
        {str(code).strip().upper() for code in stock_codes if code is not None and str(code).strip()}, key=str.casefold
    )
    price_frames = {
        code: pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": [code] * len(trade_days),
                "open": [10.0, 10.1],
                "high": [10.2, 10.3],
                "low": [9.9, 10.0],
                "close": [10.1, 10.2],
                "volume": [1000.0, 1000.0],
            }
        )
        for code in valid_codes
    }
    native_selected = topn_df.loc[
        topn_df["stock_code"].notna() & topn_df["stock_code"].astype(str).str.strip().ne("")
    ].drop_duplicates(["trade_date", "stock_code"])
    panel, selection = make_panel_selection(price_frames, native_selected)
    return SignalPipelineResult(
        selection=selection, price_panel=panel, column_store=ColumnStore(panel), trade_days=trade_days
    )


def _pipeline_without_topn() -> SignalPipelineResult:
    trade_days = pd.DatetimeIndex(["2024-01-02", "2024-01-03"])
    price_frame = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["000001.SZ"] * len(trade_days),
            "open": [10.0, 10.1],
            "high": [10.2, 10.3],
            "low": [9.9, 10.0],
            "close": [10.1, 10.2],
            "volume": [1000.0, 1000.0],
        }
    )
    empty = pd.DataFrame(columns=["trade_date", "stock_code", "score"])
    candidate = pd.DataFrame({"trade_date": [trade_days[0]], "stock_code": ["000001.SZ"], "score": [1.0]})
    panel, selection = make_panel_selection({"000001.SZ": price_frame}, empty, candidate_df=candidate)
    return SignalPipelineResult(
        selection=selection, price_panel=panel, column_store=ColumnStore(panel), trade_days=trade_days
    )


class _RecordingEngine:
    def __init__(self, *, engine_id: str, execution, assessment_source=None) -> None:
        self.engine_id = engine_id
        self.execution = execution
        self.assessment_source = assessment_source
        self.requests = []

    def run(self, request):
        self.requests.append(request)
        return EngineResult(
            engine_id=self.engine_id,
            execution=self.execution,
            diagnostics={"engine": self.engine_id},
            assessment_source=self.assessment_source,
        )


def test_assessment_sources_expose_algorithm_inputs_without_engine_names() -> None:
    assert set(SegmentAssessmentSource.__dataclass_fields__) == {
        "trading_frames",
        "accounting_mode",
        "quote_store",
        "corporate_actions",
        "trade_days",
    }
    assert set(LedgerAssessmentSource.__dataclass_fields__) == {
        "equity_curve",
        "fills_df",
        "risk_fills_df",
        "trade_segments_df",
    }
    assert "assessment_source" in EngineResult.__dataclass_fields__


@pytest.mark.parametrize(
    ("mode", "engine", "spec", "risk_policy", "panel_contract", "message"),
    [
        ("unknown", "legacy", _make_spec(), _make_risk_policy(), True, "unsupported run mode"),
        ("assess", "fixed_rebalance", None, _make_risk_policy(), False, "only supports curve"),
        ("curve", "legacy", _make_spec(), None, True, "explicit risk policy"),
        ("curve", "legacy", None, _make_risk_policy(), True, "strategy spec"),
        ("curve", "legacy", _make_spec(), _make_risk_policy(), False, "loaded strategy descriptor"),
    ],
)
def test_orchestrator_validates_route_contracts(
    tmp_path: Path, mode: str, engine: str, spec, risk_policy, panel_contract: bool, message: str
) -> None:
    cfg = _make_cfg(tmp_path, mode=mode, engine=engine)
    with pytest.raises(DataValidationError, match=message):
        ctx = build_test_context(
            cfg=cfg,
            spec=spec,
            execution_policy=_make_policy(),
            risk_cfg=risk_policy,
            **(_panel_runtime_kwargs() if panel_contract else {}),
        )
        BacktestOrchestrator(ctx=ctx, start_time="20240101", end_time="20240131")


def test_curve_mode_builds_explicit_engine_request_and_discriminated_result(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, mode="curve", engine="slot")
    cfg.run.profile_timing = True
    spec = _make_spec()
    policy = _make_policy()
    risk_policy = _make_risk_policy()
    pipeline = _pipeline_with_topn()
    equity_curve = pd.DataFrame({"trade_date": pipeline.trade_days, "sum_net_value": [1.0, 1.1]})
    execution = vectorized_execution(
        equity_curve=equity_curve,
        trading_frames={"df_1_1": pd.DataFrame({"trade_date": pipeline.trade_days})},
        processed_frames={"df_1_1": pd.DataFrame({"trade_date": pipeline.trade_days})},
    )
    engine = _RecordingEngine(engine_id="slot", execution=execution)

    with (
        patch("backtest.orchestration.runner.SignalDecisionPipeline.run", return_value=pipeline),
        patch("backtest.orchestration.runner.compose_engine", return_value=engine) as compose_mock,
    ):
        result = compute_test_backtest(
            "20240101",
            "20240131",
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_policy,
            run_id="curve-run",
            **_panel_runtime_kwargs(),
        )

    assert compose_mock.call_args.args == ("slot",)
    assert isinstance(result.payload, CurvePayload)
    assert result.payload.execution is execution
    assert result.payload.equity_curve is equity_curve
    assert result.payload.metrics is not None
    assert result.payload.metrics.final_net_value == pytest.approx(1.1)
    assert result.request.mode == "curve"
    assert result.request.engine_id == "slot"
    assert result.request.signal_stock_count == 1
    assert result.identity.run_id == "curve-run"
    assert result.diagnostics.values["signal_pipeline"] == pipeline.selection.diagnostics
    assert result.diagnostics.values["engine"] == "slot"
    assert result.payload.decision_artifacts.backtest_summary_df is None
    assert {"decision_build", "engine_run", "result_projection"}.issubset(result.timings_sec)
    assert all(result.timings_sec[name] > 0 for name in ("decision_build", "engine_run", "result_projection"))

    assert len(engine.requests) == 1
    request = engine.requests[0]
    assert isinstance(request.decision, DecisionBatch)
    assert request.engine_spec.engine_id == "slot"
    assert request.engine_spec.calculation.account_model == "cash_slots"
    assert request.engine_spec.calculation.kind == "aggregate"
    assert request.engine_spec.supports_reentry_rebalance is True
    assert not hasattr(request.run_spec, "mode")
    assert request.engine_spec.strategy_spec is spec
    assert request.execution_policy is policy
    assert request.risk_policy is risk_policy
    assert request.services.net_value_runtime is not None
    assert request.decision.trade_days.tolist() == pipeline.trade_days.tolist()
    assert request.decision.quote_store.trade_days.tolist() == pipeline.trade_days.tolist()
    assert result.diagnostics.values["execution_profile"] == {
        "engine_id": "slot",
        "data_scope": "universe",
        "decision_kind": "signal",
        "decision_source": "strategy",
        "account_model": "cash_slots",
        "calculation_kind": "aggregate",
        "report_kind": "curve",
        "api_version": 1,
        "supports_reentry_rebalance": True,
    }


def test_execution_consumes_the_prepared_route_after_config_mode_and_engine_change(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, mode="curve", engine="slot")
    ctx = build_test_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=_make_risk_policy(),
        **_panel_runtime_kwargs(),
    )
    cfg.run.run_mode = "assess"
    cfg.portfolio.engine = "broker"
    runtime = BacktestOrchestrator(ctx=ctx, start_time="20240101", end_time="20240131")
    pipeline = _pipeline_with_topn()
    execution = vectorized_execution(
        equity_curve=pd.DataFrame({"trade_date": pipeline.trade_days, "sum_net_value": [1.0, 1.1]})
    )
    engine = _RecordingEngine(engine_id="slot", execution=execution)
    with (
        patch("backtest.orchestration.runner.SignalDecisionPipeline.run", return_value=pipeline),
        patch("backtest.orchestration.runner.compose_engine", return_value=engine) as compose_mock,
    ):
        result = runtime.run()
    compose_mock.assert_called_once_with("slot", catalog=None, execution=ctx.execution)
    assert isinstance(result.payload, CurvePayload)
    assert result.request.mode == "curve"
    assert engine.requests[0].engine_spec.calculation is ctx.execution.calculation
    assert result.diagnostics.values["execution_profile"]["account_model"] == "cash_slots"


def test_curve_mode_returns_explicit_empty_payload_without_composing_engine(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    pipeline = _pipeline_without_topn()

    with (
        patch("backtest.orchestration.runner.SignalDecisionPipeline.run", return_value=pipeline),
        patch("backtest.orchestration.runner.compose_engine") as compose_mock,
    ):
        result = compute_test_backtest(
            "20240101",
            "20240131",
            cfg=cfg,
            spec=_make_spec(),
            execution_policy=_make_policy(),
            risk_cfg=_make_risk_policy(),
            **_panel_runtime_kwargs(),
        )

    assert isinstance(result.payload, CurvePayload)
    assert result.payload.equity_curve is None
    assert result.payload.metrics is None
    assert result.diagnostics.values["signal_pipeline"] == pipeline.selection.diagnostics
    assert result.payload.execution is None
    assert result.request.signal_stock_count == 1
    assert result.payload.decision_artifacts.backtest_summary_df is None
    compose_mock.assert_not_called()


def test_assess_mode_passes_strategy_and_risk_fills_explicitly(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, mode="assess", engine="broker")
    pipeline = _pipeline_with_topn(stock_codes=("000001.SZ", None, "000001.SZ"))
    equity_curve = pd.DataFrame(
        {"trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]), "sum_net_value": [1.0, 0.99]}
    )
    fills_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["000001.SZ"],
            "side": ["buy"],
            "qty": [100],
            "price": [10.0],
        }
    )
    risk_fills_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-03"]),
            "stock_code": ["000001.SZ"],
            "side": ["sell"],
            "qty": [100],
            "price": [9.9],
            "source": ["risk"],
        }
    )
    execution = ledger_execution(equity_curve=equity_curve, fills_df=fills_df, risk_fills_df=risk_fills_df)
    engine = _RecordingEngine(
        engine_id="broker",
        execution=execution,
        assessment_source=LedgerAssessmentSource(
            equity_curve=equity_curve, fills_df=fills_df, risk_fills_df=risk_fills_df
        ),
    )
    summary_df = pd.DataFrame({"评估股票数": [1], "交易笔数": [1]})

    with (
        patch("backtest.orchestration.runner.SignalDecisionPipeline.run", return_value=pipeline),
        patch("backtest.orchestration.runner.compose_engine", return_value=engine),
        patch.object(BacktestOrchestrator, "_evaluate_topn_segments", return_value=(pd.DataFrame(), pd.DataFrame())),
        patch("backtest.evaluation.assess.build_assess_summary_from_broker", return_value=summary_df) as summary_mock,
    ):
        result = compute_test_backtest(
            "20240101",
            "20240131",
            cfg=cfg,
            spec=_make_spec(),
            execution_policy=_make_policy(),
            risk_cfg=_make_risk_policy(),
            **_panel_runtime_kwargs(),
        )

    assert isinstance(result.payload, AssessPayload)
    assert result.payload.summary_df is summary_df
    assert result.diagnostics.values["signal_pipeline"] == pipeline.selection.diagnostics
    assert result.diagnostics.values["engine"] == "broker"
    assert result.request.signal_stock_count == 1
    kwargs = summary_mock.call_args.kwargs
    assert kwargs["fills_df"] is fills_df
    assert kwargs["risk_fills_df"] is risk_fills_df
    assert kwargs["assess_stock_count"] == 1


def test_assess_mode_without_topn_does_not_compose_engine(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, mode="assess", engine="broker")
    pipeline = _pipeline_without_topn()

    with (
        patch("backtest.orchestration.runner.SignalDecisionPipeline.run", return_value=pipeline),
        patch("backtest.orchestration.runner.compose_engine") as compose_mock,
    ):
        result = compute_test_backtest(
            "20240101",
            "20240131",
            cfg=cfg,
            spec=_make_spec(),
            execution_policy=_make_policy(),
            risk_cfg=_make_risk_policy(),
            **_panel_runtime_kwargs(),
        )

    assert isinstance(result.payload, AssessPayload)
    assert result.payload.summary_df is None
    assert result.diagnostics.values["signal_pipeline"] == pipeline.selection.diagnostics
    assert result.payload.execution is None
    compose_mock.assert_not_called()


def test_single_mode_returns_single_payload_without_composing_portfolio_engine(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, mode="single")
    frame = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]), "close": [10.0, 10.5]})

    with (
        patch("backtest.runners.single.compute_single_stock", return_value=SinglePayload(frame=frame)),
        patch("backtest.orchestration.runner.compose_engine") as compose_mock,
    ):
        result = compute_test_backtest(
            "20240101",
            "20240131",
            cfg=cfg,
            spec=_make_spec(),
            execution_policy=_make_policy(),
            risk_cfg=None,
            strategy=_SINGLE_STRATEGY,
        )

    assert isinstance(result.payload, SinglePayload)
    assert result.payload.frame is frame
    assert result.request.engine_id is None
    assert result.request.signal_stock_count == 1
    compose_mock.assert_not_called()


def test_fixed_rebalance_bypasses_signal_pipeline_and_strategy_contract(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, engine="fixed_rebalance")
    trade_days = pd.DatetimeIndex(["2024-01-02", "2024-01-03"])
    quote_store = make_quote_store(
        {
            "510300.SH": pd.DataFrame(
                {
                    "trade_date": trade_days,
                    "open": [10.0, 10.1],
                    "high": [10.2, 10.3],
                    "low": [9.9, 10.0],
                    "close": [10.1, 10.2],
                    "volume": [1000.0, 1000.0],
                }
            )
        }
    )
    decision = TargetWeightDecision(
        identity=DecisionIdentity(source="fixed_rebalance"),
        target_weights={"510300.SH": 1.0},
        symbol_type="etf",
        rebalance_frequency="monthly",
        rebalance_dates=(),
        buy_price_col="open",
        sell_price_col="open",
        mark_price_col="close",
        normalize_weights=True,
        quote_store=quote_store,
        artifacts=TargetWeightDecisionArtifacts(target_weights={"510300.SH": 1.0}),
        trade_days=trade_days,
    )
    equity_curve = pd.DataFrame({"trade_date": quote_store.trade_days, "sum_net_value": [1.0, 1.02]})
    execution = RebalanceExecutionArtifacts(
        equity_curve=equity_curve,
        orders_df=pd.DataFrame(),
        fills_df=pd.DataFrame(),
        daily_state_df=equity_curve,
        positions_df=pd.DataFrame(),
    )
    engine = _RecordingEngine(engine_id="fixed_rebalance", execution=execution)

    with (
        patch("backtest.signal.inputs.get_trade_days", return_value=list(trade_days)) as calendar_mock,
        patch("backtest.runners.fixed_rebalance.build_target_weight_decision", return_value=decision) as decision_mock,
        patch("backtest.orchestration.runner.compose_engine", return_value=engine),
        patch(
            "backtest.orchestration.runner.SignalDecisionPipeline.run",
            side_effect=AssertionError("fixed_rebalance must bypass signal pipeline"),
        ),
    ):
        result = compute_test_backtest(
            "20240101",
            "20240131",
            cfg=cfg,
            spec=None,
            execution_policy=_make_policy(),
            risk_cfg=_make_risk_policy(),
            **_panel_runtime_kwargs(),
        )

    assert isinstance(result.payload, CurvePayload)
    assert result.payload.execution is execution
    assert result.payload.metrics is not None
    assert result.payload.metrics.final_net_value == pytest.approx(1.02)
    assert result.request.signal_stock_count == 1
    assert engine.requests[0].decision is decision
    assert engine.requests[0].engine_spec.strategy_spec is None
    assert calendar_mock.call_count == 1
    assert decision_mock.call_args.kwargs["trade_days"] == list(trade_days)


def test_fixed_rebalance_requires_local_calendar_before_quote_loading(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, engine="fixed_rebalance")
    cfg.tushare.token = ""

    with patch(
        "backtest.runners.fixed_rebalance.build_target_weight_decision",
        side_effect=AssertionError("quote loading must not start without a calendar"),
    ) as decision_mock:
        with pytest.raises(DataSourceError, match="trade_calendar\\.csv"):
            compute_test_backtest(
                "20240101",
                "20240131",
                cfg=cfg,
                spec=None,
                execution_policy=_make_policy(),
                risk_cfg=_make_risk_policy(),
            )

    decision_mock.assert_not_called()


def test_curve_plotting_receives_explicit_equity_curve(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    cfg.run.plot_net_value = True
    pipeline = _pipeline_with_topn()
    equity_curve = pd.DataFrame({"trade_date": pipeline.trade_days, "sum_net_value": [1.0, 1.05]})
    engine = _RecordingEngine(engine_id="legacy", execution=vectorized_execution(equity_curve=equity_curve))

    with (
        patch("backtest.orchestration.runner.SignalDecisionPipeline.run", return_value=pipeline),
        patch("backtest.orchestration.runner.compose_engine", return_value=engine),
        patch("strategies.spec.write_complete_strategy_spec"),
        patch("backtest.artifacts.runtime.write_run_result_artifacts"),
        patch("backtest.netvalue.plot.plot_net_value") as plot_mock,
    ):
        compute_test_backtest(
            "20240101",
            "20240131",
            cfg=cfg,
            spec=_make_spec(),
            execution_policy=_make_policy(),
            risk_cfg=_make_risk_policy(),
            artifact_policy=ArtifactPolicy.FULL,
            **_panel_runtime_kwargs(),
        )

    assert plot_mock.call_args.args == (equity_curve,)


def test_output_boundary_receives_only_run_result(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    cfg.run.profile_timing = True
    pipeline = _pipeline_without_topn()

    with (
        patch("backtest.orchestration.runner.SignalDecisionPipeline.run", return_value=pipeline),
        patch("strategies.spec.write_complete_strategy_spec"),
        patch("backtest.reporting.artifact_outputs.write_run_result_outputs") as output_mock,
    ):
        result = compute_test_backtest(
            "20240101",
            "20240131",
            cfg=cfg,
            spec=_make_spec(),
            execution_policy=_make_policy(),
            risk_cfg=_make_risk_policy(),
            artifact_policy=ArtifactPolicy.FULL,
            **_panel_runtime_kwargs(),
        )

    assert output_mock.call_args.kwargs["cfg"] is cfg
    assert isinstance(output_mock.call_args.kwargs["result"], type(result))
    assert result.timings_sec["artifact_projection"] > 0


def test_artifact_policy_none_and_full_preserve_financial_results(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    pipeline = _pipeline_with_topn()
    equity_curve = pd.DataFrame({"trade_date": pipeline.trade_days, "sum_net_value": [1.0, 1.075]})
    execution = vectorized_execution(
        equity_curve=equity_curve,
        trading_frames={"df_1_1": pd.DataFrame({"trade_date": pipeline.trade_days})},
        processed_frames={"df_1_1": pd.DataFrame({"trade_date": pipeline.trade_days})},
    )
    engine = _RecordingEngine(engine_id="legacy", execution=execution)

    common = {
        "cfg": cfg,
        "spec": _make_spec(),
        "execution_policy": _make_policy(),
        "risk_cfg": _make_risk_policy(),
        **_panel_runtime_kwargs(),
    }
    with (
        patch("backtest.orchestration.runner.SignalDecisionPipeline.run", return_value=pipeline),
        patch("backtest.orchestration.runner.compose_engine", return_value=engine),
        patch(
            "backtest.panel_native.projection.project_selection_frame",
            side_effect=AssertionError("ArtifactPolicy.NONE projected selected signals"),
        ),
        patch(
            "backtest.panel_native.projection.project_daily_summary",
            side_effect=AssertionError("ArtifactPolicy.NONE projected daily summary"),
        ),
    ):
        none_result = compute_test_backtest("20240101", "20240131", artifact_policy=ArtifactPolicy.NONE, **common)

    with (
        patch("backtest.orchestration.runner.SignalDecisionPipeline.run", return_value=pipeline),
        patch("backtest.orchestration.runner.compose_engine", return_value=engine),
        patch("strategies.spec.write_complete_strategy_spec"),
        patch("backtest.artifacts.runtime.write_run_result_artifacts"),
    ):
        full_result = compute_test_backtest("20240101", "20240131", artifact_policy=ArtifactPolicy.FULL, **common)

    assert isinstance(none_result.payload, CurvePayload)
    assert isinstance(full_result.payload, CurvePayload)
    pd.testing.assert_frame_equal(none_result.payload.equity_curve, full_result.payload.equity_curve, check_exact=True)
    assert none_result.payload.metrics == full_result.payload.metrics
    assert none_result.diagnostics.values["signal_pipeline"] == pipeline.selection.diagnostics
    assert full_result.diagnostics.values["signal_pipeline"] == pipeline.selection.diagnostics
    assert none_result.payload.execution is full_result.payload.execution
    assert none_result.request.signal_stock_count == full_result.request.signal_stock_count
    assert none_result.payload.decision_artifacts.selected_df is None
    assert none_result.payload.decision_artifacts.daily_summary_df is None
    assert isinstance(full_result.payload.decision_artifacts.selected_df, pd.DataFrame)
    assert isinstance(full_result.payload.decision_artifacts.daily_summary_df, pd.DataFrame)
    assert "artifacts" not in engine.requests[0].decision.__dataclass_fields__


def test_summary_metrics_do_not_log_execution_metrics_from_stock_rows(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    logger = logging.getLogger("test_summary_metrics")
    ctx = build_test_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=_make_risk_policy(),
        logger=logger,
        **_panel_runtime_kwargs(),
    )
    orchestrator = BacktestOrchestrator(ctx=ctx, start_time="20240101", end_time="20240131")
    names: list[str] = []

    with patch(
        "backtest.orchestration.runner.log_metric", side_effect=lambda name, logger=None, **kwargs: names.append(name)
    ):
        orchestrator._print_backtest_summary_stats(
            [{"交易笔数": 2, "收益率为正的交易笔数": 1, "单笔平均收益率*交易笔数": 0.1, "实际交易段交易笔数": 999}]
        )

    assert names == ["signal_stock_count", "trade_count", "avg_trade_return", "win_rate"]
