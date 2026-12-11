from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.engines import EngineRequest, EngineRuntimeConfig, EngineServices, EngineSpec, RunSpec
from backtest.engines.contracts import SHARED_LEDGER
from backtest.engines.target_weight import TargetWeightPreset
from backtest.evaluation.assess import build_assess_summary_from_broker
from backtest.ledger_contracts import validate_risk_event_links
from backtest.orchestration.assessment_projection import project_ledger_assessment
from backtest.target_weight.risk import TargetWeightRisk
from backtest.target_weight.runner import run_target_weight_program
from config import apply_config_overrides
from core.contracts.execution import get_execution_policy
from strategies.spec import RiskControlSpec
from tests.portfolio.test_dynamic_target_runner import _dated_targets, _frame, _program


def _policy(**updates):
    return replace(
        RiskControlSpec(
            enable_nv=False,
            enable_dd=True,
            warn_dd=-0.1,
            danger_dd=-0.4,
            lock_dd=-0.8,
            nv_warn=0.9,
            nv_danger=0.6,
            nv_clear=0.2,
            nv_ratios=(1.0, 0.5, 0.25, 0.0),
            dd_ratios=(1.0, 0.5, 0.25, 0.0),
        ),
        **updates,
    )


def _run(frame, targets, *, policy=None, frequency="daily", calendar=None, overrides=None):
    program, cfg, strategy = _program(frame, _dated_targets(targets), frequency=frequency, calendar=calendar)
    if overrides:
        cfg = apply_config_overrides(cfg, overrides)
    result = run_target_weight_program(
        program,
        runtime_config=cfg,
        start_time="20250106",
        end_time=pd.Timestamp(max(frame.trade_date)).strftime("%Y%m%d"),
        risk_policy=policy or _policy(),
    )
    return result, strategy


def test_risk_cap_scales_new_rotation_instead_of_keeping_overweight_holding():
    risk = TargetWeightRisk(_policy(), 100_000.0)
    risk.observe(pd.Timestamp("2025-01-06"), 80_000.0)
    result, forced = risk.target({"000002.SZ": 1.0}, {"000001.SZ": 0.9}, reduction_pending=True)
    assert risk.cap == 0.5 and not forced
    assert result == {"000002.SZ": 0.5}


@pytest.mark.parametrize("kind", ["nav", "drawdown", "both"])
def test_close_observed_risk_reduces_the_real_account_at_next_open(kind):
    dates = ["2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08"]
    prices = _frame(dates, opens={day: 8.0 for day in dates[2:]}, closes={day: 8.0 for day in dates[1:]})
    policy = _policy(enable_nv=kind != "drawdown", enable_dd=kind != "nav")
    result, strategy = _run(prices, {dates[0]: {"000001.SZ": 1.0}}, policy=policy)
    assert result.fills_df.side.tolist() == ["buy"]
    assert result.fills_df.qty.tolist() == [1000]
    assert result.risk_fills_df.side.tolist() == ["sell"]
    assert result.risk_fills_df.qty.tolist() == [500]
    assert pd.Timestamp(result.risk_fills_df.trade_date.iloc[0]) == pd.Timestamp("2025-01-07")
    assert result.equity_curve.equity.tolist() == [8000.0, 8000.0, 8000.0]
    assert result.equity_curve.cash.tolist() == [0.0, 4000.0, 4000.0]
    assert result.positions_df.qty.tolist() == [500]
    first_close = next(context for context in strategy.observed if context.decision_date == pd.Timestamp(dates[1]))
    assert first_close.positions == {"000001.SZ": 1000}  # The reduction has not traded yet.
    feedback = first_close.execution_feedback[-1]
    assert feedback["kind"] == "account_risk" and feedback["final_position_ratio"] == 0.5
    validate_risk_event_links(
        result.risk_control_events_df.to_dict(orient="records"), result.risk_fills_df.to_dict(orient="records")
    )


def test_assess_counts_a_filled_loss_when_the_entry_day_close_triggers_liquidation():
    days = ["2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08", "2025-01-09"]
    prices = _frame(
        days, opens={days[2]: 10.5, days[3]: 10.5, days[4]: 9.66}, closes={days[2]: 10.5, days[3]: 9.66, days[4]: 9.66}
    )
    risk = _policy(warn_dd=-0.03, danger_dd=-0.05, lock_dd=-0.07)
    targets = {days[0]: {"000001.SZ": 1.0}, days[1]: {}, days[2]: {"000001.SZ": 1.0}}
    result, _ = _run(prices, targets, policy=risk)
    assert result.risk_fills_df.side.tolist() == ["sell"]
    assert result.equity_curve.final_position_ratio.tolist() == [1.0, 1.0, 0.0, 0.0]
    row = build_assess_summary_from_broker(
        SimpleNamespace(risk_cfg=risk, logger=None),
        merged_df=result.equity_curve,
        assess_stock_count=1,
        fills_df=result.fills_df,
        risk_fills_df=result.risk_fills_df,
    ).iloc[0]

    assert row["交易笔数"] == row["未加权交易笔数"] == 2
    assert row["胜率"] == 0.5
    assert row["控仓加权交易权重"] == 2.0
    assert row["单笔平均收益率"] == pytest.approx((0.05 - 0.08) / 2)


def test_assess_first_open_uses_the_cap_from_the_prewindow_decision():
    days = ["2025-01-03", "2025-01-06", "2025-01-07"]
    risk = _policy(dd_ratios=(0.6, 0.5, 0.25, 0.0))
    result, _ = _run(_frame(days), {days[0]: {"000001.SZ": 1.0}, days[1]: {}}, policy=risk)
    assert result.fills_df.qty.tolist() == [600, 600]
    row = build_assess_summary_from_broker(
        SimpleNamespace(risk_cfg=risk, logger=None),
        merged_df=result.equity_curve,
        assess_stock_count=1,
        fills_df=result.fills_df,
        risk_fills_df=result.risk_fills_df,
    ).iloc[0]
    assert row["交易笔数"] == 1
    assert row["控仓加权交易权重"] == pytest.approx(0.6)


def test_combined_risk_takes_the_stricter_absolute_cap_without_double_cash_scaling():
    dates = ["2025-01-03", "2025-01-06", "2025-01-07"]
    frame = _frame(dates, opens={dates[2]: 8.0}, closes={dates[1]: 8.0, dates[2]: 8.0})
    result, _ = _run(
        frame, {dates[0]: {"000001.SZ": 1.0}}, policy=_policy(enable_nv=True, nv_ratios=(1.0, 0.4, 0.2, 0.0))
    )
    assert result.risk_fills_df.qty.tolist() == [600]
    assert result.positions_df.qty.tolist() == [400]
    assert result.equity_curve.final_position_ratio.tolist() == [0.4, 0.4]
    # A target already below the cap keeps its full stated weight.
    result, _ = _run(frame, {dates[0]: {"000001.SZ": 0.3}}, policy=_policy(nv_warn=1.1, enable_nv=True))
    assert result.fills_df.qty.tolist() == [300]
    assert result.risk_fills_df.empty


def test_weekly_provider_is_not_called_on_extra_risk_observation_days():
    dates = ["2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08"]
    frame = _frame(dates, opens={day: 8.0 for day in dates[2:]}, closes={day: 8.0 for day in dates[1:]})
    result, strategy = _run(frame, {dates[0]: {"000001.SZ": 1.0}}, frequency="week_end")
    assert [context.decision_date for context in strategy.observed] == [pd.Timestamp(dates[0])]
    assert result.risk_fills_df.qty.tolist() == [500]


def test_risk_recovery_does_not_restore_old_buys_and_new_target_can_resume():
    dates = ["2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08", "2025-01-09"]
    frame = _frame(
        dates,
        opens={dates[2]: 8.0, dates[3]: 12.0, dates[4]: 12.0},
        closes={dates[1]: 8.0, dates[2]: 12.0, dates[3]: 12.0, dates[4]: 12.0},
    )
    result, _ = _run(frame, {dates[0]: {"000001.SZ": 1.0}, dates[3]: {"000001.SZ": 1.0}})
    assert pd.to_datetime(result.fills_df.trade_date).dt.strftime("%Y-%m-%d").tolist() == [dates[1], dates[4]]
    assert result.fills_df.qty.tolist() == [1000, 300]
    assert result.equity_curve.final_position_ratio.tolist() == [0.5, 1.0, 1.0, 1.0]


def test_risk_reduction_cancels_retryable_buy_intent_before_eligibility_recovers():
    dates = ["2025-01-03", "2025-01-06", "2025-01-07"]
    first = _frame(dates, closes={dates[1]: 6.0, dates[2]: 6.0}, opens={dates[2]: 6.0})
    second = _frame(dates, opens={dates[1]: 11.0}).assign(stock_code="000002.SZ")
    result, _ = _run(
        pd.concat([first, second], ignore_index=True),
        {dates[0]: {"000001.SZ": 0.6, "000002.SZ": 0.4}},
        overrides={"trade_constraints.enable_limit": True},
    )
    assert result.fills_df.stock_code.tolist() == ["000001.SZ"]
    pending = result.intents_df.loc[result.intents_df.stock_code.eq("000002.SZ")].iloc[0]
    assert pending.status == "cancelled" and pending.reason == "risk_cap_reduced"


@pytest.mark.parametrize("missing", [False, True])
def test_blocked_risk_reduction_retries_its_frozen_quantity_without_replacement(missing):
    dates = ["2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08"]
    frame = _frame(dates, opens={dates[2]: 7.2, dates[3]: 8.0}, closes={day: 8.0 for day in dates[1:]})
    if missing:
        frame = frame.loc[frame.trade_date.ne(pd.Timestamp(dates[2]))]
    result, _ = _run(
        frame, {dates[0]: {"000001.SZ": 1.0}}, calendar=dates, overrides={"trade_constraints.enable_limit": True}
    )
    assert result.risk_orders_df.target_id.nunique() == 1
    assert result.risk_orders_df.attempt.tolist() == [1, 2]
    assert result.risk_orders_df.iloc[0].reason == ("missing_quote" if missing else "limit_locked")
    assert result.risk_fills_df.qty.tolist() == [500]
    assert pd.Timestamp(result.risk_fills_df.trade_date.iloc[0]) == pd.Timestamp(dates[3])


def test_author_clear_target_is_not_relaxed_by_risk_cap():
    dates = ["2025-01-03", "2025-01-06", "2025-01-07"]
    frame = _frame(dates, opens={dates[2]: 8.0}, closes={dates[1]: 8.0, dates[2]: 8.0})
    result, _ = _run(frame, {dates[0]: {"000001.SZ": 1.0}, dates[1]: {}})
    assert result.fills_df.side.tolist() == ["buy", "sell"]
    assert result.fills_df.qty.tolist() == [1000, 1000]
    assert result.risk_fills_df.empty and result.positions_df.empty


def test_overnight_relative_price_gaps_cannot_turn_forced_reduction_into_risk_buys():
    dates = ["2025-01-03", "2025-01-06", "2025-01-07"]
    first = _frame(dates, opens={dates[2]: 1.0}, closes={dates[1]: 8.0, dates[2]: 1.0})
    second = _frame(dates, opens={dates[2]: 15.0}, closes={dates[1]: 8.0, dates[2]: 15.0}).assign(
        stock_code="000002.SZ"
    )
    result, _ = _run(pd.concat([first, second], ignore_index=True), {dates[0]: {"000001.SZ": 0.5, "000002.SZ": 0.5}})
    assert result.risk_fills_df.side.tolist() == ["sell"]
    assert result.risk_fills_df.stock_code.tolist() == ["000002.SZ"]
    assert result.positions_df.set_index("stock_code").loc["000001.SZ", "qty"] == 500


def test_risk_events_preserve_execution_order_when_event_ids_have_two_digits():
    dates = ["2025-01-03", "2025-01-06", "2025-01-07"]
    frames = [
        _frame(dates, opens={dates[2]: 8.0}, closes={dates[1]: 8.0, dates[2]: 8.0}).assign(stock_code=f"{index:06d}.SZ")
        for index in range(1, 13)
    ]
    result, _ = _run(
        pd.concat(frames, ignore_index=True),
        {dates[0]: {f"{index:06d}.SZ": 1 / 12 for index in range(1, 13)}},
        overrides={"portfolio.lot_size": 1},
    )
    events = result.risk_control_events_df.loc[result.risk_control_events_df.event_type.eq("reduce")]
    assert len(events) == 12
    assert events.order_id.tolist() == result.risk_fills_df.order_id.tolist()


def test_future_prices_cannot_change_prior_risk_orders_or_account():
    dates = ["2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08"]
    frame = _frame(dates, opens={day: 8.0 for day in dates[2:]}, closes={day: 8.0 for day in dates[1:]})
    changed = frame.copy()
    changed.loc[changed.trade_date.eq(pd.Timestamp(dates[3])), ["open", "high", "low", "close"]] *= 10
    original, _ = _run(frame, {dates[0]: {"000001.SZ": 1.0}})
    mutated, _ = _run(changed, {dates[0]: {"000001.SZ": 1.0}})

    def cutoff(data):
        return data.loc[pd.to_datetime(data.trade_date) <= dates[2]].reset_index(drop=True)

    for field in ("risk_orders_df", "risk_fills_df", "equity_curve"):
        expected, actual = getattr(original, field), getattr(mutated, field)
        pd.testing.assert_frame_equal(cutoff(expected), cutoff(actual))


@pytest.mark.parametrize("fees", [False, True])
def test_preset_assessment_reuses_the_live_risk_ledger_and_fee_cashflows(fees):
    dates = ["2025-01-03", "2025-01-06", "2025-01-07"]
    frame = _frame(dates, opens={dates[2]: 8.0}, closes={dates[1]: 8.0, dates[2]: 8.0})
    program, cfg, _ = _program(frame, _dated_targets({dates[0]: {"000001.SZ": 1.0}}))
    cfg = apply_config_overrides(
        cfg,
        {
            "portfolio.engine": "target_weight",
            "run.run_mode": "assess",
            "run.exec_buy_timing": "next_open",
            "run.exec_sell_timing": "next_open",
            "run.exec_shift_t1": True,
            "run.exec_allow_intraday": False,
            "transaction_cost.enable": fees,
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
        risk_policy=_policy(),
        services=EngineServices(),
    )
    computed = TargetWeightPreset().run(request)
    projected = project_ledger_assessment(computed)
    assert projected.execution.risk_fills_df is computed.execution.risk_fills_df
    assert not computed.execution.risk_fills_df.empty
    assert not projected.execution.trade_segments_df.empty
    equity = computed.execution.equity_curve.iloc[-1]
    assert equity.equity == pytest.approx(equity.cash + equity.position_value)
    if fees:
        assert computed.execution.risk_fills_df.total_cost.sum() > 0
