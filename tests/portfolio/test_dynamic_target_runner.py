from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.corporate_actions import CorporateActionSchedule
from backtest.decisions import DecisionIdentity, TargetWeightProgramDecision
from backtest.engines import EngineRequest, EngineRuntimeConfig, EngineServices, EngineSpec, RunSpec
from backtest.engines.contracts import SHARED_LEDGER
from backtest.engines.target_weight import TargetWeightPreset
from backtest.evaluation.assess_broker_projection import build_assess_trades_from_broker_fills
from backtest.orchestration.assessment_projection import project_ledger_assessment
from backtest.panel_native import ColumnStore, PricePanel
from backtest.target_weight.runner import TargetWeightRunner, run_target_weight_program
from config import apply_config_overrides, get_config
from core.contracts.execution import get_execution_policy
from core.exceptions import DataValidationError
from strategies.advanced import PortfolioConstructionSpec
from strategies.api import BaseStrategy, FeatureBatch, LoadedStrategyDescriptor
from strategies.target_weights import ResolvedPortfolioPolicy

pytestmark = pytest.mark.unit


class LedgerFixtureStrategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "portfolio_construction": {"mode": "target_weight"},
    }
    TARGET_WEIGHT_INPUT_FIELDS = ("close", "score")

    def __init__(self, decide, frequency):
        self.STRATEGY_META = {
            **self.STRATEGY_META,
            "portfolio_construction": {"mode": "target_weight", "rebalance_frequency": frequency},
        }
        self.decide = decide
        self.observed = []

    def compute_features(self, panel):
        return FeatureBatch(columns={"score": panel.column("close").copy()})

    def build_target_weights(self, context):
        self.observed.append(context)
        return self.decide(context)


def _frame(dates, *, opens=None, closes=None, volume=None):
    frame = pd.DataFrame(
        [
            {
                "stock_code": "000001.SZ",
                "trade_date": pd.Timestamp(day),
                "open": (opens or {}).get(day, 10.0),
                "close": (closes or {}).get(day, 10.0),
                "high": max((opens or {}).get(day, 10.0), (closes or {}).get(day, 10.0)) + 1.0,
                "low": min((opens or {}).get(day, 10.0), (closes or {}).get(day, 10.0)) - 1.0,
                "volume": (volume or {}).get(day, 100_000.0),
            }
            for day in dates
        ]
    )
    frame.sort_values("trade_date", kind="mergesort", inplace=True)
    # The synthetic series has no corporate actions and starts at a known 10.
    frame["pre_close"] = frame["close"].shift(1).fillna(10.0)
    return frame


def _program(frame, decide, *, frequency="daily", calendar=None):
    cfg = apply_config_overrides(
        get_config(reload=True),
        {
            "portfolio.initial_capital": 10_000.0,
            "portfolio.lot_size": 100,
            "portfolio.max_positions": 0,
            "portfolio.max_single_position_pct": 1.0,
            "portfolio.max_gross_exposure": 1.0,
            "portfolio.cash_buffer_pct": 0.0,
            "portfolio.allow_partial_fill": True,
            "transaction_cost.enable": False,
            "trade_constraints.enable_no_trade_day": True,
            "trade_constraints.enable_limit": False,
            "trade_constraints.enable_volume_limit": False,
        },
    )
    panel = PricePanel.from_frame(frame.sort_values(["stock_code", "trade_date"]).reset_index(drop=True))
    store = ColumnStore(panel)
    store.register("score", panel.columns["close"].copy(), owner="fixture")
    strategy = LedgerFixtureStrategy(decide, frequency)
    descriptor = LoadedStrategyDescriptor.build(module_path="tests.target_runner_fixture", strategy=strategy)
    construction = PortfolioConstructionSpec.from_value(strategy.STRATEGY_META["portfolio_construction"])
    program = TargetWeightProgramDecision(
        identity=DecisionIdentity(source="strategy"),
        plan=descriptor.plan,
        price_panel=panel,
        column_store=store,
        quote_store=panel.quote_store(),
        trade_days=pd.DatetimeIndex(calendar)
        if calendar is not None
        else pd.DatetimeIndex(sorted(frame.trade_date.unique())),
        policy=ResolvedPortfolioPolicy.resolve(cfg.portfolio, construction),
        parameters={},
    )
    return program, cfg, strategy


def _dated_targets(targets):
    return lambda context: targets.get(context.decision_date.date().isoformat())


def _dates(frame):
    return pd.to_datetime(frame.trade_date).dt.strftime("%Y-%m-%d").tolist()


def test_dynamic_target_records_ex_date_equity_and_keeps_bonus_lots_locked():
    dates = ["2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08", "2025-01-09"]
    code = "000001.SZ"
    raw_ex_prices = dict.fromkeys(dates[2:], 5.0)
    program, cfg, _ = _program(
        _frame(dates, opens=raw_ex_prices, closes=raw_ex_prices), _dated_targets({dates[0]: {code: 0.8}, dates[2]: {}})
    )
    events = pd.DataFrame(
        [
            {
                "stock_code": code,
                "event_id": "split",
                "available_at": dates[0],
                "effective_from": dates[0],
                "record_date": dates[1],
                "ex_date": dates[2],
                "pay_date": dates[2],
                "share_credit_date": dates[3],
                "share_trade_date": dates[4],
                "cash_per_share": 0,
                "bonus_per_share": 1,
            }
        ]
    )
    runtime = replace(
        EngineRuntimeConfig.from_app_config(cfg),
        corporate_actions=CorporateActionSchedule.compile(events, dates, [code]),
    )
    result = run_target_weight_program(program, runtime_config=runtime, start_time="20250106", end_time="20250109")
    assert result.equity_curve["equity"].tolist() == pytest.approx([10_000.0] * 4)
    assert result.fills_df.qty.tolist() == [800, 800, 800]
    assert _dates(result.fills_df) == [dates[1], dates[3], dates[4]]
    assert sum(row["bonus_qty"] for row in result.corporate_actions) == 800


def test_prior_close_target_executes_next_open_and_receives_actual_close_account():
    program, cfg, strategy = _program(
        _frame(["2025-01-03", "2025-01-06", "2025-01-07"], closes={"2025-01-03": 5.0, "2025-01-06": 12.0}),
        _dated_targets({"2025-01-03": {"000001.SZ": 0.3}}),
    )
    result = run_target_weight_program(program, runtime_config=cfg, start_time="20250106", end_time="20250107")
    assert _dates(result.fills_df) == ["2025-01-06"]
    assert result.fills_df.qty.tolist() == [300]
    assert result.fills_df.raw_price.tolist() == [10.0]
    assert result.equity_curve.cash.tolist() == [7000.0, 7000.0]
    assert result.equity_curve.equity.tolist() == [10_600.0, 10_000.0]
    prior, first_close = strategy.observed[:2]
    assert prior.decision_date == pd.Timestamp("2025-01-03")
    assert prior.market_slice.close.tolist() == [5.0]
    assert prior.actual_weights == {}
    assert first_close.positions == {"000001.SZ": 300}
    assert first_close.actual_weights == {"000001.SZ": 3600.0 / 10_600.0}
    assert first_close.last_target_weights == {"000001.SZ": 0.3}
    assert first_close.cash == 7000.0
    assert first_close.sellable_quantities == {"000001.SZ": 0}


def test_first_day_without_prior_data_stays_cash_until_its_next_open():
    program, cfg, strategy = _program(
        _frame(["2025-01-06", "2025-01-07", "2025-01-08"]),
        _dated_targets({"2025-01-06": {"000001.SZ": 0.3}}),
        calendar=pd.to_datetime(["2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08"]),
    )
    result = run_target_weight_program(program, runtime_config=cfg, start_time="20250106", end_time="20250107")
    assert _dates(result.fills_df) == ["2025-01-07"]
    assert result.equity_curve.cash.tolist() == [10_000.0, 7000.0]
    assert result.equity_curve.position_count.tolist() == [0, 1]
    assert strategy.observed[0].decision_date == pd.Timestamp("2025-01-06")


def test_declarative_daily_allocation_survives_a_missing_held_quote_and_recovers():
    class Declarative(BaseStrategy):
        STRATEGY_META = {
            "strategy_contract_version": "2.0",
            "execution_mode": "panel",
            "portfolio_construction": {
                "mode": "target_weight",
                "allocation_method": "equal_weight",
                "target_exposure": 0.3,
            },
        }

        def compute_features(self, panel):
            return FeatureBatch(columns={"eligible": np.ones(panel.row_count, dtype=bool)})

    program, cfg, _ = _program(
        _frame(["2025-01-03", "2025-01-06", "2025-01-08", "2025-01-09"]),
        lambda context: {},
        calendar=pd.to_datetime(["2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08", "2025-01-09"]),
    )
    program.column_store.register("eligible", np.ones(program.price_panel.row_count, dtype=bool), owner="fixture")
    descriptor = LoadedStrategyDescriptor.build(module_path="tests.declarative_runner_fixture", strategy=Declarative())
    construction = PortfolioConstructionSpec.from_value(Declarative.STRATEGY_META["portfolio_construction"])
    program = replace(
        program, plan=descriptor.plan, policy=ResolvedPortfolioPolicy.resolve(cfg.portfolio, construction)
    )
    result = run_target_weight_program(program, runtime_config=cfg, start_time="20250106", end_time="20250109")
    assert _dates(result.fills_df) == ["2025-01-06", "2025-01-08", "2025-01-09"]
    assert result.fills_df.side.tolist() == ["buy", "sell", "buy"]
    assert result.fills_df.qty.tolist() == [300, 300, 300]
    assert result.equity_curve.cash.tolist() == [7000.0, 7000.0, 10_000.0, 7000.0]
    assert result.equity_curve.equity.tolist() == [10_000.0] * 4
    assert result.equity_curve.stale_price_count.tolist() == [0, 1, 0, 0]


def test_daily_targets_add_reduce_and_clear_against_actual_inventory():
    program, cfg, _ = _program(
        _frame(["2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08", "2025-01-09"]),
        _dated_targets(
            {
                "2025-01-03": {"000001.SZ": 0.3},
                "2025-01-06": {"000001.SZ": 0.5},
                "2025-01-07": {"000001.SZ": 0.2},
                "2025-01-08": {},
            }
        ),
    )
    result = run_target_weight_program(program, runtime_config=cfg, start_time="20250106", end_time="20250109")
    assert result.fills_df.side.tolist() == ["buy", "buy", "sell", "sell"]
    assert result.fills_df.qty.tolist() == [300, 200, 300, 200]
    assert result.equity_curve.cash.tolist() == [7000.0, 5000.0, 8000.0, 10_000.0]
    assert result.equity_curve.equity.tolist() == [10_000.0] * 4
    assert result.positions_df.empty
    assert [sum(position["qty"] for position in day["positions"]) for day in result.daily_position_snapshots] == [
        300,
        500,
        200,
        0,
    ]
    assert result.intents_df.status.tolist() == ["filled"] * 4


def test_none_keeps_unfinished_intent_and_retries_on_the_next_session():
    program, cfg, strategy = _program(
        _frame(["2025-01-03", "2025-01-06", "2025-01-07"], opens={"2025-01-06": 0.0}),
        _dated_targets({"2025-01-03": {"000001.SZ": 0.3}}),
    )
    result = run_target_weight_program(program, runtime_config=cfg, start_time="20250106", end_time="20250107")
    assert _dates(result.fills_df) == ["2025-01-07"]
    assert result.fills_df.qty.tolist() == [300]
    assert result.orders_df.reason.tolist() == ["no_trade_day", ""]
    assert result.intents_df.target_id.tolist() == ["target_1"]
    assert result.intents_df.attempts.tolist() == [2]
    assert result.targets_df.action.tolist() == ["replace", "hold", "hold"]
    assert strategy.observed[1].actual_weights == {}
    assert strategy.observed[1].last_target_weights == {"000001.SZ": 0.3}
    assert strategy.observed[1].execution_feedback[0]["remaining_qty"] == 300


def test_completed_weekly_target_does_not_trade_daily_drift():
    dates = [
        "2025-01-02",
        "2025-01-03",
        "2025-01-06",
        "2025-01-07",
        "2025-01-08",
        "2025-01-09",
        "2025-01-10",
        "2025-01-13",
    ]
    program, cfg, strategy = _program(
        _frame(dates, opens={"2025-01-07": 12.0, "2025-01-08": 14.0, "2025-01-09": 16.0, "2025-01-10": 18.0}),
        lambda context: {"000001.SZ": 0.3},
        frequency="week_end",
    )
    result = run_target_weight_program(program, runtime_config=cfg, start_time="20250106", end_time="20250110")
    assert _dates(result.fills_df) == ["2025-01-06"]
    assert result.positions_df.qty.tolist() == [300]
    assert result.equity_curve.cash.tolist() == [7000.0] * 5
    assert [context.decision_date for context in strategy.observed] == pd.to_datetime(
        ["2025-01-03", "2025-01-10"]
    ).tolist()
    assert result.targets_df.iloc[-1].execution_status == "outside_window"
    assert result.targets_df.iloc[-1].execution_date == pd.Timestamp("2025-01-13")


def test_final_close_cash_target_is_recorded_without_selling_after_window():
    program, cfg, _ = _program(
        _frame(["2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08"], closes={"2025-01-07": 15.0}),
        _dated_targets({"2025-01-03": {"000001.SZ": 0.3}, "2025-01-07": {}}),
    )
    result = run_target_weight_program(program, runtime_config=cfg, start_time="20250106", end_time="20250107")
    assert result.fills_df.side.tolist() == ["buy"]
    assert result.positions_df.qty.tolist() == [300]
    assert result.equity_curve.equity.tolist() == [10_000.0, 11_500.0]
    final_target = result.targets_df.iloc[-1]
    assert final_target.target_weight == 0.0
    assert final_target.execution_status == "outside_window"
    assert final_target.execution_date == pd.Timestamp("2025-01-08")


def test_last_official_day_without_successor_records_target_without_fill():
    program, cfg, _ = _program(_frame(["2025-01-06"]), lambda context: {"000001.SZ": 0.3})
    result = run_target_weight_program(program, runtime_config=cfg, start_time="20250106", end_time="20250106")
    assert result.fills_df.empty
    assert result.equity_curve.cash.tolist() == [10_000.0]
    assert result.targets_df.execution_status.tolist() == ["outside_window"]
    assert result.targets_df.execution_date.isna().all()


def test_no_scheduled_decision_keeps_canonical_empty_artifact_frames():
    program, cfg, _ = _program(
        _frame(["2025-01-03", "2025-01-06", "2025-01-07"]), lambda context: {"000001.SZ": 0.3}, frequency="month_end"
    )

    result = run_target_weight_program(program, runtime_config=cfg, start_time="20250106", end_time="20250107")

    assert result.targets_df.empty
    assert list(result.targets_df.columns) == [
        "decision_id",
        "target_id",
        "decision_date",
        "execution_date",
        "action",
        "stock_code",
        "target_weight",
        "actual_weight",
        "target_cash_weight",
        "actual_cash_weight",
        "target_turnover",
        "decision_cash",
        "decision_equity",
        "execution_status",
    ]
    assert result.intents_df.empty
    assert list(result.intents_df.columns) == [
        "intent_id",
        "target_id",
        "stock_code",
        "side",
        "initial_qty",
        "target_qty",
        "sizing_price",
        "sizing_source",
        "filled_qty",
        "attempts",
        "status",
        "reason",
        "remaining_qty",
    ]
    assert result.orders_df.empty
    assert list(result.orders_df.columns) == [
        "order_id",
        "trade_date",
        "stock_code",
        "side",
        "qty",
        "requested_qty",
        "filled_qty",
        "remaining_qty",
        "price",
        "status",
        "reason",
        "source",
        "exec_price_type",
        "note",
        "target_id",
        "intent_id",
        "attempt",
        "target_qty",
        "intent_remaining_qty",
    ]
    assert result.fills_df.empty
    assert list(result.fills_df.columns) == [
        "order_id",
        "trade_date",
        "stock_code",
        "side",
        "qty",
        "price",
        "commission",
        "stamp_tax",
        "slippage_cost",
        "total_cost",
        "cash_delta",
        "cash_before",
        "cash_after",
        "requested_qty",
        "filled_qty",
        "remaining_qty",
        "source",
        "exec_price_type",
        "note",
        "target_id",
        "intent_id",
        "attempt",
        "target_qty",
        "intent_remaining_qty",
        "raw_price",
    ]


def test_direct_target_weight_runner_rejects_daily_volume_participation_limit():
    program, cfg, _ = _program(_frame(["2025-01-03", "2025-01-06"]), _dated_targets({"2025-01-03": {"000001.SZ": 0.3}}))
    constrained = apply_config_overrides(cfg, {"trade_constraints.enable_volume_limit": True})

    with pytest.raises(DataValidationError, match="daily-volume participation"):
        run_target_weight_program(program, runtime_config=constrained, start_time="20250106", end_time="20250106")


def test_future_ohlcv_and_feature_changes_leave_earlier_targets_and_fills_unchanged():
    dates = ["2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08", "2025-01-09"]
    frame = _frame(dates)
    altered = frame.copy()
    future = altered.trade_date > "2025-01-07"
    altered.loc[future, ["open", "high", "low", "close", "volume"]] *= 10

    def decide(context):
        row = context.market_slice.iloc[0]
        return {row.stock_code: 0.3 if row.score < 50 else 0.1}

    results = []
    for prices in (frame, altered):
        program, cfg, _ = _program(prices, decide)
        results.append(
            run_target_weight_program(program, runtime_config=cfg, start_time="20250106", end_time="20250109")
        )
    original, mutated = results
    for name, date_column in (
        ("fills_df", "trade_date"),
        ("targets_df", "decision_date"),
        ("equity_curve", "trade_date"),
    ):
        expected, actual = getattr(original, name), getattr(mutated, name)
        expected = expected.loc[pd.to_datetime(expected[date_column]) <= "2025-01-07"].reset_index(drop=True)
        actual = actual.loc[pd.to_datetime(actual[date_column]) <= "2025-01-07"].reset_index(drop=True)
        pd.testing.assert_frame_equal(expected, actual)


def test_instances_are_isolated_and_repeated_run_returns_without_new_decisions_or_fills():
    program, cfg, strategy = _program(
        _frame(["2025-01-03", "2025-01-06", "2025-01-07"]), _dated_targets({"2025-01-03": {"000001.SZ": 0.3}})
    )
    first = TargetWeightRunner(program, runtime_config=cfg, start_time="20250106", end_time="20250107")
    result = first.run()
    decisions = len(strategy.observed)
    assert first.run() is result
    assert len(strategy.observed) == decisions
    assert len(first.broker.fills) == 1
    second = TargetWeightRunner(program, runtime_config=cfg, start_time="20250106", end_time="20250107")
    repeated = second.run()
    assert second.broker is not first.broker
    assert second.book is not first.book
    assert second.broker.positions["000001.SZ"] is not first.broker.positions["000001.SZ"]
    assert second.broker.cash == first.broker.cash == 7000.0
    pd.testing.assert_frame_equal(result.fills_df, repeated.fills_df)
    pd.testing.assert_frame_equal(result.targets_df, repeated.targets_df)
    pd.testing.assert_frame_equal(result.equity_curve, repeated.equity_curve)


def test_target_weight_assess_uses_the_final_actual_mark_for_open_inventory():
    program, cfg, _ = _program(
        _frame(["2025-01-03", "2025-01-06", "2025-01-07"], closes={"2025-01-07": 12.0}),
        _dated_targets({"2025-01-03": {"000001.SZ": 0.3}}),
    )
    cfg = apply_config_overrides(
        cfg,
        {
            "portfolio.engine": "target_weight",
            "run.run_mode": "assess",
            "run.signal_available_at": "after_close",
            "run.exec_buy_timing": "next_open",
            "run.exec_sell_timing": "next_open",
            "run.exec_shift_t1": True,
            "run.exec_allow_intraday": False,
            "run.exec_allow_after_hours_fixed_price_sell": False,
        },
    )
    request = EngineRequest(
        run_spec=RunSpec(start_time="20250106", end_time="20250107"),
        engine_spec=EngineSpec(
            engine_id="target_weight",
            calculation=SHARED_LEDGER,
            runtime_config=EngineRuntimeConfig.from_app_config(cfg),
            strategy_spec=object(),
        ),
        decision=program,
        execution_policy=get_execution_policy(cfg),
        risk_policy=SimpleNamespace(enabled=False),
        services=EngineServices(),
    )

    computed = TargetWeightPreset().run(request)
    outcome = project_ledger_assessment(computed)

    assert computed.execution.trade_segments_df is None
    assert outcome.execution.equity_curve is computed.execution.equity_curve
    assert outcome.execution.fills_df is computed.execution.fills_df
    assert outcome.execution.positions_df is computed.execution.positions_df
    assert outcome.assessment_source is not None
    execution = outcome.execution
    assert execution.positions_df.loc[0, "last_price"] == 12.0
    assert execution.trade_segments_df is not None
    trade = execution.trade_segments_df.iloc[0]
    assert trade["stock_code"] == "000001.SZ"
    assert trade["买入日"] == pd.Timestamp("2025-01-06")
    assert trade["卖出日"] == pd.Timestamp("2025-01-07")
    assert trade["盈亏"] == pytest.approx(0.2)
    assert execution.trade_segments_summary_df is not None
    assert int(execution.trade_segments_summary_df.loc[0, "实际交易段交易笔数"]) == 1


def test_assess_terminal_marks_preserve_partial_fill_cashflows_and_are_required():
    fills = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2", "order_3"],
            "trade_date": pd.to_datetime(["2025-01-02", "2025-01-03", "2025-01-06"]),
            "stock_code": ["000001.SZ"] * 3,
            "side": ["buy", "buy", "sell"],
            "qty": [100, 100, 100],
            "price": [10.0, 12.0, 14.0],
            "cash_delta": [-1000.0, -1200.0, 1400.0],
        }
    )

    trades = build_assess_trades_from_broker_fills(
        fills, terminal_marks={"000001.SZ": ("2025-01-07", 16.0)}, require_terminal_marks=True
    )

    assert trades.loc[0, "买入日"] == pd.Timestamp("2025-01-02")
    assert trades.loc[0, "卖出日"] == pd.Timestamp("2025-01-07")
    assert trades.loc[0, "盈亏"] == pytest.approx(3000.0 / 2200.0 - 1.0)
    with pytest.raises(DataValidationError, match="requires a terminal mark"):
        build_assess_trades_from_broker_fills(fills, require_terminal_marks=True)
