from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.evaluation.assess import (
    build_assess_summary_from_broker,
    load_assess_broker_fills,
)
from backtest.context import create_backtest_context
from backtest.engines import EngineResult, LedgerAssessmentSource
from core.exceptions import DataValidationError
from core.local_artifact_paths import pytest_workspace_root
from backtest.orchestration.runner import BacktestOrchestrator, _build_assess_stock_scope
from backtest.pipeline_result import SignalPipelineResult
from backtest.panel_native import ColumnStore
from backtest.result import AssessPayload
from tests_support.panel_native_fixtures import make_panel_selection
from tests_support.run_result_factory import ledger_execution


pytestmark = pytest.mark.integration


def _make_cfg():
    out_dir = pytest_workspace_root("tmp_assess_broker")
    return SimpleNamespace(
        run=SimpleNamespace(
            run_mode="assess",
            profile_timing=False,
            build_topn_trade_segments_report=False,
            clear_outputs=False,
            plot_net_value=False,
            quiet=True,
            compute_metrics=False,
        ),
        backtest=SimpleNamespace(default_stock_code="000001.SZ"),
        portfolio=SimpleNamespace(engine="broker", initial_capital=1000000.0),
        performance=SimpleNamespace(),
        transaction_cost=SimpleNamespace(),
        trade_constraints=SimpleNamespace(),
        strategy=SimpleNamespace(module="strategy_library.builtin.breakout_20"),
        paths=SimpleNamespace(
            signal_data=str(out_dir / "signal_data"),
            net_value_unique_date=out_dir / "net_value_unique_date",
        ),
    )


def _make_spec():
    return SimpleNamespace(top_n=1, sort_spec=[("score", False)], portfolio_num_j=1, portfolio_num_i=1)


def _make_policy():
    return SimpleNamespace(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )


def _make_ctx(cfg, spec, policy, risk_cfg):
    strategy = SimpleNamespace(
        compute_features=lambda panel: None,
        compute_signals=lambda panel: None,
    )
    return create_backtest_context(
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
        risk_cfg=risk_cfg,
        strategy=strategy,
        strategy_descriptor=SimpleNamespace(strategy=strategy),
    )


def test_assess_mode_supports_broker_and_outputs_weighted_unweighted_metrics():
    cfg = _make_cfg()
    spec = _make_spec()
    policy = _make_policy()

    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2", "order_3", "order_4"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
            "stock_code": ["000001.SZ", "000001.SZ", "000002.SZ", "000002.SZ"],
            "side": ["buy", "sell", "buy", "sell"],
            "qty": [100, 100, 100, 100],
            "price": [10.0, 11.0, 20.0, 18.0],
        }
    )
    risk_cfg = SimpleNamespace(enabled=False)
    ctx = _make_ctx(cfg, spec, policy, risk_cfg)
    top10_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-04"]),
            "stock_code": ["000001.SZ", "000002.SZ"],
            "direction": ["buy", "buy"],
        }
    )
    trade_days = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]).tolist()
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-04"]),
            "utilization_rate": [1.0, 0.0],
        }
    )
    prices = {
        code: pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": [code] * len(trade_days),
                "open": [10.0] * len(trade_days),
                "high": [10.0] * len(trade_days),
                "low": [10.0] * len(trade_days),
                "close": [10.0] * len(trade_days),
                "volume": [1000.0] * len(trade_days),
            }
        )
        for code in ("000001.SZ", "000002.SZ")
    }
    panel, selection = make_panel_selection(prices, top10_df)
    pipeline_result = SignalPipelineResult(
        selection=selection,
        price_panel=panel,
        column_store=ColumnStore(panel),
        trade_days=pd.DatetimeIndex(trade_days),
    )
    execution = ledger_execution(equity_curve=merged_df, fills_df=fills_df)
    engine = SimpleNamespace(
        run=lambda request: EngineResult(
            engine_id="broker",
            execution=execution,
            diagnostics={},
            assessment_source=LedgerAssessmentSource(
                equity_curve=merged_df,
                fills_df=fills_df,
                risk_fills_df=pd.DataFrame(),
            ),
        )
    )
    with patch(
        "backtest.orchestration.runner.SignalDecisionPipeline.run",
        return_value=pipeline_result,
    ), patch(
        "backtest.orchestration.runner.compose_engine",
        return_value=engine,
    ), patch.object(
        BacktestOrchestrator,
        "_evaluate_topn_segments",
        return_value=(pd.DataFrame(), pd.DataFrame()),
    ):
        runner = BacktestOrchestrator(
            ctx=ctx,
            start_time="20240101",
            end_time="20240131",
        )
        result = runner.run()

    assert isinstance(result.payload, AssessPayload)
    out = result.payload.summary_df

    assert isinstance(out, pd.DataFrame)
    assert int(out.loc[0, "评估股票数"]) == 2
    assert int(out.loc[0, "交易笔数"]) == 1
    assert int(out.loc[0, "未加权交易笔数"]) == 2
    assert int(out.loc[0, "收益率为正的交易笔数"]) == 1
    assert int(out.loc[0, "收益率为负的交易笔数"]) == 0
    assert int(out.loc[0, "收益率为0的交易笔数"]) == 0
    assert float(out.loc[0, "胜率"]) == 1.0
    assert abs(float(out.loc[0, "未加权平均每笔收益率"]) - 0.0) < 1e-12
    assert abs(float(out.loc[0, "按股票等权平均单笔收益率"]) - 0.0) < 1e-12
    assert abs(float(out.loc[0, "单笔平均收益率"]) - 0.1) < 1e-12
    assert abs(float(out.loc[0, "控仓加权交易权重"]) - 1.0) < 1e-12


def test_build_assess_stock_scope_normalizes_unique_codes():
    dates = pd.DatetimeIndex(["2024-01-02", "2024-01-03"])
    prices = {
        code: pd.DataFrame(
            {
                "trade_date": dates,
                "open": [10.0, 10.0],
                "high": [10.0, 10.0],
                "low": [10.0, 10.0],
                "close": [10.0, 10.0],
                "volume": [100.0, 100.0],
            }
        )
        for code in ("000001.SZ", "000002.SZ")
    }
    selected = pd.DataFrame(
        {
            "trade_date": [dates[0], dates[0], dates[0]],
            "stock_code": ["000001.SZ", "000002.SZ", "000001.SZ"],
        }
    )
    panel, selection = make_panel_selection(prices, selected)

    codes, count = _build_assess_stock_scope(selection, panel.quote_store())

    assert codes == {"000001.SZ", "000002.SZ"}
    assert count == 2


def test_assess_broker_requires_explicit_fills_df():
    with pytest.raises(DataValidationError):
        load_assess_broker_fills(fills_df=None)


def test_assess_broker_applies_risk_cfg_weighting_to_trade_weights():
    cfg = _make_cfg()
    spec = _make_spec()
    policy = _make_policy()
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2", "order_3", "order_4"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-03", "2024-01-04"]),
            "stock_code": ["000001.SZ", "000001.SZ", "000002.SZ", "000002.SZ"],
            "side": ["buy", "sell", "buy", "sell"],
            "qty": [100, 100, 100, 100],
            "price": [10.0, 11.0, 20.0, 18.0],
        }
    )
    risk_cfg = SimpleNamespace(
        enabled=True,
        nv_warn=0.9,
        nv_danger=0.8,
        nv_clear=0.5,
        warn_dd=-1.0,
        danger_dd=-2.0,
        lock_dd=-3.0,
        nv_ratios=(1.0, 0.8, 0.5, 0.0),
        dd_ratios=(1.0, 1.0, 1.0, 1.0),
    )
    ctx = _make_ctx(cfg, spec, policy, risk_cfg)
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "net_value": [1.0, 0.79, 0.79],
            "utilization_rate": [1.0, 1.0, 1.0],
        }
    )
    out = build_assess_summary_from_broker(
        ctx,
        merged_df=merged_df,
        assess_stock_count=2,
        fills_df=fills_df,
    )

    assert isinstance(out, pd.DataFrame)
    assert int(out.loc[0, "交易笔数"]) == 2
    assert int(out.loc[0, "未加权交易笔数"]) == 2
    assert float(out.loc[0, "胜率"]) == 0.5
    assert abs(float(out.loc[0, "未加权平均每笔收益率"]) - 0.0) < 1e-12
    assert abs(float(out.loc[0, "按股票等权平均单笔收益率"]) - 0.0) < 1e-12
    assert abs(float(out.loc[0, "单笔平均收益率"]) - (0.05 / 1.5)) < 1e-12
    assert abs(float(out.loc[0, "控仓加权交易权重"]) - 1.5) < 1e-12


def test_assess_broker_keeps_unclosed_trade_as_neutral_return():
    cfg = _make_cfg()
    spec = _make_spec()
    policy = _make_policy()
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1"],
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["000001.SZ"],
            "side": ["buy"],
            "qty": [100],
            "price": [10.0],
        }
    )
    risk_cfg = SimpleNamespace(enabled=False)
    ctx = _make_ctx(cfg, spec, policy, risk_cfg)
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "utilization_rate": [1.0],
        }
    )
    out = build_assess_summary_from_broker(
        ctx,
        merged_df=merged_df,
        assess_stock_count=1,
        fills_df=fills_df,
    )

    assert isinstance(out, pd.DataFrame)
    assert int(out.loc[0, "交易笔数"]) == 1
    assert int(out.loc[0, "未加权交易笔数"]) == 1
    assert int(out.loc[0, "收益率为0的交易笔数"]) == 1
    assert float(out.loc[0, "胜率"]) == 0.0
    assert abs(float(out.loc[0, "单笔平均收益率"])) < 1e-12
    assert abs(float(out.loc[0, "未加权平均每笔收益率"])) < 1e-12
    assert abs(float(out.loc[0, "按股票等权平均单笔收益率"])) < 1e-12


def test_assess_broker_prefers_existing_final_position_ratio():
    cfg = _make_cfg()
    spec = _make_spec()
    policy = _make_policy()
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2", "order_3", "order_4"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-03", "2024-01-04"]),
            "stock_code": ["000001.SZ", "000001.SZ", "000002.SZ", "000002.SZ"],
            "side": ["buy", "sell", "buy", "sell"],
            "qty": [100, 100, 100, 100],
            "price": [10.0, 11.0, 20.0, 18.0],
        }
    )
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=True,
        enable_dd=True,
        nv_warn=0.95,
        nv_danger=0.9,
        nv_clear=0.8,
        warn_dd=-0.05,
        danger_dd=-0.1,
        lock_dd=-0.2,
        nv_ratios=(1.0, 0.8, 0.5, 0.3),
        dd_ratios=(1.0, 0.8, 0.5, 0.3),
    )
    ctx = _make_ctx(cfg, spec, policy, risk_cfg)
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "net_value": [1.0, 0.79, 0.79],
            "final_position_ratio": [1.0, 1.0, 1.0],
        }
    )
    out = build_assess_summary_from_broker(
        ctx,
        merged_df=merged_df,
        assess_stock_count=2,
        fills_df=fills_df,
    )

    assert isinstance(out, pd.DataFrame)
    assert abs(float(out.loc[0, "控仓加权交易权重"]) - 2.0) < 1e-12


def test_assess_broker_prefers_effective_position_ratio_over_final_position_ratio():
    cfg = _make_cfg()
    spec = _make_spec()
    policy = _make_policy()
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["000001.SZ", "000001.SZ"],
            "side": ["buy", "sell"],
            "qty": [100, 100],
            "price": [10.0, 11.0],
        }
    )
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=True,
        enable_dd=True,
        nv_warn=0.95,
        nv_danger=0.9,
        nv_clear=0.8,
        warn_dd=-0.05,
        danger_dd=-0.1,
        lock_dd=-0.2,
        nv_ratios=(1.0, 0.8, 0.5, 0.3),
        dd_ratios=(1.0, 0.8, 0.5, 0.3),
    )
    ctx = _make_ctx(cfg, spec, policy, risk_cfg)
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "final_position_ratio": [1.0, 1.0],
            "effective_position_ratio": [0.6, 0.0],
        }
    )

    out = build_assess_summary_from_broker(
        ctx,
        merged_df=merged_df,
        assess_stock_count=1,
        fills_df=fills_df,
    )

    assert isinstance(out, pd.DataFrame)
    assert abs(float(out.loc[0, "控仓加权交易权重"]) - 0.6) < 1e-12
    assert abs(float(out.loc[0, "单笔平均收益率"]) - 0.1) < 1e-12


def test_assess_broker_rebuild_respects_enable_flags():
    cfg = _make_cfg()
    spec = _make_spec()
    policy = _make_policy()
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2", "order_3", "order_4"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-03", "2024-01-04"]),
            "stock_code": ["000001.SZ", "000001.SZ", "000002.SZ", "000002.SZ"],
            "side": ["buy", "sell", "buy", "sell"],
            "qty": [100, 100, 100, 100],
            "price": [10.0, 11.0, 20.0, 18.0],
        }
    )
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=False,
        enable_dd=False,
        nv_warn=0.95,
        nv_danger=0.9,
        nv_clear=0.8,
        warn_dd=-0.05,
        danger_dd=-0.1,
        lock_dd=-0.2,
        nv_ratios=(1.0, 0.8, 0.5, 0.3),
        dd_ratios=(1.0, 0.8, 0.5, 0.3),
    )
    ctx = _make_ctx(cfg, spec, policy, risk_cfg)
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "net_value": [1.0, 0.79, 0.79],
        }
    )
    out = build_assess_summary_from_broker(
        ctx,
        merged_df=merged_df,
        assess_stock_count=2,
        fills_df=fills_df,
    )

    assert isinstance(out, pd.DataFrame)
    assert abs(float(out.loc[0, "控仓加权交易权重"]) - 2.0) < 1e-12


def test_assess_broker_outputs_stock_equal_average_trade_return():
    cfg = _make_cfg()
    spec = _make_spec()
    policy = _make_policy()
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2", "order_3", "order_4", "order_5", "order_6"],
            "trade_date": pd.to_datetime(
                ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06", "2024-01-07"]
            ),
            "stock_code": ["000001.SZ", "000001.SZ", "000001.SZ", "000001.SZ", "000002.SZ", "000002.SZ"],
            "side": ["buy", "sell", "buy", "sell", "buy", "sell"],
            "qty": [100, 100, 100, 100, 100, 100],
            "price": [10.0, 11.0, 10.0, 12.0, 20.0, 20.0],
        }
    )
    risk_cfg = SimpleNamespace(enabled=False)
    ctx = _make_ctx(cfg, spec, policy, risk_cfg)

    out = build_assess_summary_from_broker(
        ctx,
        merged_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "utilization_rate": [1.0]}),
        assess_stock_count=2,
        fills_df=fills_df,
    )

    assert isinstance(out, pd.DataFrame)
    assert int(out.loc[0, "未加权交易笔数"]) == 3
    assert abs(float(out.loc[0, "未加权平均每笔收益率"]) - 0.10) < 1e-12
    assert abs(float(out.loc[0, "按股票等权平均单笔收益率"]) - 0.075) < 1e-12
