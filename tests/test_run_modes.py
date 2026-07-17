from __future__ import annotations

import logging
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.context import create_backtest_context
from backtest.decisions import (
    DecisionIdentity,
    MarketDataView,
    TargetWeightDecision,
    TargetWeightDecisionArtifacts,
)
from backtest.engines import (
    ENGINE_IDS,
    EngineResult,
    LedgerAssessmentSource,
    SegmentAssessmentSource,
    compose_engine,
)
from backtest.orchestration import BacktestOrchestrator, run_backtest
from backtest.pipeline_result import SignalPipelineResult
from backtest.result import (
    AssessPayload,
    CurvePayload,
    RebalanceExecutionArtifacts,
    SinglePayload,
)
from core.exceptions import DataValidationError
from core.portfolio_engine import PORTFOLIO_ENGINE_IDS
from tests_support.run_result_factory import ledger_execution, vectorized_execution


pytestmark = pytest.mark.integration


def _make_cfg(
    tmp_path: Path,
    *,
    mode: str = "curve",
    engine: str = "legacy",
    fast_pipeline: bool = True,
):
    return SimpleNamespace(
        run=SimpleNamespace(
            run_mode=mode,
            profile_timing=False,
            fast_pipeline=fast_pipeline,
            build_topn_trade_segments_report=False,
            plot_net_value=False,
            quiet=True,
            compute_metrics=False,
        ),
        backtest=SimpleNamespace(default_stock_code="000001.SZ"),
        portfolio=SimpleNamespace(
            engine=engine,
            initial_capital=1_000_000.0,
            lot_size=100,
            cash_buffer_pct=0.0,
            allow_partial_fill=True,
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
        fixed_rebalance=SimpleNamespace(
            symbol_type="stock",
            rebalance_frequency="monthly",
        ),
        paths=SimpleNamespace(
            repo_root=tmp_path,
            signal_data=tmp_path / "signal_data",
            return_date=tmp_path / "return_date",
            return_date_with_returns=tmp_path / "return_date_with_returns",
            net_value_unique_date=tmp_path / "net_value_unique_date",
        ),
    )


def _make_spec():
    return SimpleNamespace(
        top_n=1,
        sort_spec=[("score", False)],
        portfolio_num_j=1,
        portfolio_num_i=1,
    )


def _make_policy():
    return SimpleNamespace(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )


def _make_risk_policy():
    return SimpleNamespace(enabled=False)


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
    return SignalPipelineResult.with_topn(
        stock_results=[{"stock_code": str(code)} for code in stock_codes],
        topn_df=topn_df,
        trade_days=trade_days,
        backtest_summary_df=pd.DataFrame({"metric": ["signal_count"], "value": [len(stock_codes)]}),
        candidate_df=topn_df.copy(),
        price_frames={},
        diagnostics={"pipeline": "ok"},
    )


def _pipeline_without_topn() -> SignalPipelineResult:
    return SignalPipelineResult.without_topn(
        stock_results=[{"stock_code": "000001.SZ"}],
        backtest_summary_df=pd.DataFrame({"metric": ["signal_count"], "value": [1]}),
        diagnostics={"pipeline": "empty"},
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


def test_engine_catalog_is_static_and_rejects_unknown_ids() -> None:
    assert ENGINE_IDS is PORTFOLIO_ENGINE_IDS
    assert ENGINE_IDS == ("legacy", "slot", "slot_broker", "broker", "fixed_rebalance")
    assert [compose_engine(engine_id).engine_id for engine_id in ENGINE_IDS] == list(ENGINE_IDS)

    with pytest.raises(DataValidationError, match="unsupported portfolio engine"):
        compose_engine("dynamic_plugin")


def test_assessment_sources_expose_algorithm_inputs_without_engine_names() -> None:
    assert set(SegmentAssessmentSource.__dataclass_fields__) == {
        "trading_frames",
        "accounting_mode",
    }
    assert set(LedgerAssessmentSource.__dataclass_fields__) == {
        "equity_curve",
        "fills_df",
        "risk_fills_df",
    }
    assert "assessment_source" in EngineResult.__dataclass_fields__


@pytest.mark.parametrize(
    ("mode", "engine", "spec", "trade_func", "risk_policy", "message"),
    [
        ("unknown", "legacy", _make_spec(), lambda frame: frame, _make_risk_policy(), "unsupported run mode"),
        ("assess", "fixed_rebalance", None, None, _make_risk_policy(), "only supports curve"),
        ("curve", "legacy", _make_spec(), lambda frame: frame, None, "explicit risk policy"),
        ("curve", "legacy", None, lambda frame: frame, _make_risk_policy(), "strategy spec"),
        ("curve", "legacy", _make_spec(), None, _make_risk_policy(), "trade function"),
    ],
)
def test_orchestrator_validates_route_contracts(
    tmp_path: Path,
    mode: str,
    engine: str,
    spec,
    trade_func,
    risk_policy,
    message: str,
) -> None:
    cfg = _make_cfg(tmp_path, mode=mode, engine=engine)
    ctx = create_backtest_context(
        cfg=cfg,
        spec=spec,
        execution_policy=_make_policy(),
        risk_cfg=risk_policy,
    )

    with pytest.raises(DataValidationError, match=message):
        BacktestOrchestrator(
            ctx=ctx,
            start_time="20240101",
            end_time="20240131",
            trade_func=trade_func,
        )


def test_curve_mode_builds_explicit_engine_request_and_discriminated_result(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, mode="curve", engine="slot")
    cfg.run.profile_timing = True
    spec = _make_spec()
    policy = _make_policy()
    risk_policy = _make_risk_policy()
    pipeline = _pipeline_with_topn()
    equity_curve = pd.DataFrame(
        {
            "trade_date": pipeline.trade_days,
            "sum_net_value": [1.0, 1.1],
        }
    )
    execution = vectorized_execution(
        equity_curve=equity_curve,
        trading_frames={"df_1_1": pd.DataFrame({"trade_date": pipeline.trade_days})},
        processed_frames={"df_1_1": pd.DataFrame({"trade_date": pipeline.trade_days})},
    )
    engine = _RecordingEngine(engine_id="slot", execution=execution)
    runtime_cache = object()

    with patch(
        "backtest.orchestration.runner.SignalDecisionPipeline.run",
        return_value=pipeline,
    ), patch(
        "backtest.orchestration.runner.compose_engine",
        return_value=engine,
    ) as compose_mock:
        result = run_backtest(
            "20240101",
            "20240131",
            trade_func=lambda frame: frame,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_policy,
            runtime_cache=runtime_cache,
            run_id="curve-run",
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
    assert result.payload.decision_artifacts.backtest_summary_df is pipeline.backtest_summary_df
    assert {"decision_build", "engine_run", "result_projection"}.issubset(result.timings_sec)
    assert all(result.timings_sec[name] > 0 for name in ("decision_build", "engine_run", "result_projection"))

    assert len(engine.requests) == 1
    request = engine.requests[0]
    assert request.engine_spec.engine_id == "slot"
    assert request.engine_spec.strategy_spec is spec
    assert request.execution_policy is policy
    assert request.risk_policy is risk_policy
    assert request.services.runtime_cache is runtime_cache
    assert request.market_data.trade_days.tolist() == pipeline.trade_days.tolist()


def test_curve_mode_returns_explicit_empty_payload_without_composing_engine(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    pipeline = _pipeline_without_topn()

    with patch(
        "backtest.orchestration.runner.SignalDecisionPipeline.run",
        return_value=pipeline,
    ), patch("backtest.orchestration.runner.compose_engine") as compose_mock:
        result = run_backtest(
            "20240101",
            "20240131",
            trade_func=lambda frame: frame,
            cfg=cfg,
            spec=_make_spec(),
            execution_policy=_make_policy(),
            risk_cfg=_make_risk_policy(),
        )

    assert isinstance(result.payload, CurvePayload)
    assert result.payload.equity_curve is None
    assert result.payload.metrics is None
    assert result.payload.execution is None
    assert result.request.signal_stock_count == 1
    assert result.payload.decision_artifacts.backtest_summary_df is pipeline.backtest_summary_df
    compose_mock.assert_not_called()


def test_assess_mode_passes_strategy_and_risk_fills_explicitly(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, mode="assess", engine="broker")
    pipeline = _pipeline_with_topn(stock_codes=("000001.SZ", None, "000001.SZ"))
    equity_curve = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "sum_net_value": [1.0, 0.99],
        }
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
    execution = ledger_execution(
        equity_curve=equity_curve,
        fills_df=fills_df,
        risk_fills_df=risk_fills_df,
    )
    engine = _RecordingEngine(
        engine_id="broker",
        execution=execution,
        assessment_source=LedgerAssessmentSource(
            equity_curve=equity_curve,
            fills_df=fills_df,
            risk_fills_df=risk_fills_df,
        ),
    )
    summary_df = pd.DataFrame({"评估股票数": [1], "交易笔数": [1]})

    with patch(
        "backtest.orchestration.runner.SignalDecisionPipeline.run",
        return_value=pipeline,
    ), patch(
        "backtest.orchestration.runner.compose_engine",
        return_value=engine,
    ), patch.object(
        BacktestOrchestrator,
        "_evaluate_topn_segments",
        return_value=(pd.DataFrame(), pd.DataFrame()),
    ), patch(
        "backtest.evaluation.assess.build_assess_summary_from_broker",
        return_value=summary_df,
    ) as summary_mock:
        result = run_backtest(
            "20240101",
            "20240131",
            trade_func=lambda frame: frame,
            cfg=cfg,
            spec=_make_spec(),
            execution_policy=_make_policy(),
            risk_cfg=_make_risk_policy(),
        )

    assert isinstance(result.payload, AssessPayload)
    assert result.payload.summary_df is summary_df
    assert result.request.signal_stock_count == 1
    kwargs = summary_mock.call_args.kwargs
    assert kwargs["fills_df"] is fills_df
    assert kwargs["risk_fills_df"] is risk_fills_df
    assert kwargs["assess_stock_count"] == 1


def test_assess_mode_without_topn_does_not_compose_engine(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, mode="assess", engine="broker")

    with patch(
        "backtest.orchestration.runner.SignalDecisionPipeline.run",
        return_value=_pipeline_without_topn(),
    ), patch("backtest.orchestration.runner.compose_engine") as compose_mock:
        result = run_backtest(
            "20240101",
            "20240131",
            trade_func=lambda frame: frame,
            cfg=cfg,
            spec=_make_spec(),
            execution_policy=_make_policy(),
            risk_cfg=_make_risk_policy(),
        )

    assert isinstance(result.payload, AssessPayload)
    assert result.payload.summary_df is None
    assert result.payload.execution is None
    compose_mock.assert_not_called()


def test_single_mode_returns_single_payload_without_composing_portfolio_engine(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, mode="single")
    frame = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "close": [10.0, 10.5],
        }
    )

    with patch("backtest.single_runner.run_single_stock", return_value=frame), patch(
        "backtest.orchestration.runner.compose_engine"
    ) as compose_mock:
        result = run_backtest(
            "20240101",
            "20240131",
            trade_func=lambda data: data,
            cfg=cfg,
            spec=_make_spec(),
            execution_policy=_make_policy(),
            risk_cfg=None,
        )

    assert isinstance(result.payload, SinglePayload)
    assert result.payload.frame is frame
    assert result.request.engine_id is None
    assert result.request.signal_stock_count == 1
    compose_mock.assert_not_called()


def test_fixed_rebalance_bypasses_signal_pipeline_and_strategy_contract(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, engine="fixed_rebalance")
    market_data = MarketDataView.from_frames(
        trade_days=pd.DatetimeIndex(["2024-01-02", "2024-01-03"]),
        price_frames={},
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
        market_data=market_data,
        artifacts=TargetWeightDecisionArtifacts(target_weights={"510300.SH": 1.0}),
    )
    equity_curve = pd.DataFrame(
        {
            "trade_date": market_data.trade_days,
            "sum_net_value": [1.0, 1.02],
        }
    )
    execution = RebalanceExecutionArtifacts(
        equity_curve=equity_curve,
        orders_df=pd.DataFrame(),
        fills_df=pd.DataFrame(),
        daily_state_df=equity_curve,
        positions_df=pd.DataFrame(),
    )
    engine = _RecordingEngine(engine_id="fixed_rebalance", execution=execution)

    with patch(
        "backtest.fixed_rebalance_runner.build_target_weight_decision",
        return_value=decision,
    ), patch(
        "backtest.orchestration.runner.compose_engine",
        return_value=engine,
    ), patch(
        "backtest.orchestration.runner.SignalDecisionPipeline.run",
        side_effect=AssertionError("fixed_rebalance must bypass signal pipeline"),
    ):
        result = run_backtest(
            "20240101",
            "20240131",
            trade_func=None,
            cfg=cfg,
            spec=None,
            execution_policy=_make_policy(),
            risk_cfg=_make_risk_policy(),
        )

    assert isinstance(result.payload, CurvePayload)
    assert result.payload.execution is execution
    assert result.payload.metrics is not None
    assert result.payload.metrics.final_net_value == pytest.approx(1.02)
    assert result.request.signal_stock_count == 1
    assert engine.requests[0].decision is decision
    assert engine.requests[0].engine_spec.strategy_spec is None


def test_curve_plotting_receives_explicit_equity_curve(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    cfg.run.plot_net_value = True
    pipeline = _pipeline_with_topn()
    equity_curve = pd.DataFrame(
        {"trade_date": pipeline.trade_days, "sum_net_value": [1.0, 1.05]}
    )
    engine = _RecordingEngine(
        engine_id="legacy",
        execution=vectorized_execution(equity_curve=equity_curve),
    )

    with patch(
        "backtest.orchestration.runner.SignalDecisionPipeline.run",
        return_value=pipeline,
    ), patch(
        "backtest.orchestration.runner.compose_engine",
        return_value=engine,
    ), patch("backtest.netvalue.plot.plot_net_value") as plot_mock:
        run_backtest(
            "20240101",
            "20240131",
            trade_func=lambda frame: frame,
            cfg=cfg,
            spec=_make_spec(),
            execution_policy=_make_policy(),
            risk_cfg=_make_risk_policy(),
        )

    assert plot_mock.call_args.args == (equity_curve,)


def test_output_boundary_receives_only_run_result(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, fast_pipeline=False)
    cfg.run.profile_timing = True
    pipeline = _pipeline_without_topn()

    with patch(
        "backtest.orchestration.runner.SignalDecisionPipeline.run",
        return_value=pipeline,
    ), patch("core.strategy_spec.write_strategy_spec"), patch(
        "backtest.reporting.artifact_outputs.write_run_result_outputs"
    ) as output_mock:
        result = run_backtest(
            "20240101",
            "20240131",
            trade_func=lambda frame: frame,
            cfg=cfg,
            spec=_make_spec(),
            execution_policy=_make_policy(),
            risk_cfg=_make_risk_policy(),
        )

    assert output_mock.call_args.kwargs == {"cfg": cfg, "result": result}
    assert result.timings_sec["artifact_projection"] > 0


def test_summary_metrics_do_not_log_execution_metrics_from_stock_rows(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    logger = logging.getLogger("test_summary_metrics")
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=_make_risk_policy(),
        logger=logger,
    )
    orchestrator = BacktestOrchestrator(
        ctx=ctx,
        start_time="20240101",
        end_time="20240131",
        trade_func=lambda frame: frame,
    )
    names: list[str] = []

    with patch(
        "backtest.orchestration.runner.log_metric",
        side_effect=lambda name, logger=None, **kwargs: names.append(name),
    ):
        orchestrator._print_backtest_summary_stats(
            [
                {
                    "交易笔数": 2,
                    "收益率为正的交易笔数": 1,
                    "单笔平均收益率*交易笔数": 0.1,
                    "实际交易段交易笔数": 999,
                }
            ]
        )

    assert names == ["signal_stock_count", "trade_count", "avg_trade_return", "win_rate"]
