from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs
from backtest.slot_broker_risk_fills import build_slot_broker_risk_fill_result
from core.contracts.execution import ExecutionPolicy
from strategies.spec import get_strategy_risk_config, get_strategy_spec
from tests_support.panel_native_fixtures import build_trade_segments_from_frames
from tests_support.slot_broker_engine import DummyStrategy, make_slot_like_cfg

pytestmark = pytest.mark.integration

DATES = pd.bdate_range("2024-01-02", periods=8)


def _frames():
    frames = {}
    for name, code, exit_price in (("slot_a", "AAA.SZ", 12.0), ("slot_b", "BBB.SZ", 8.0)):
        prices = [10.0, 10.0, exit_price, exit_price, 10.0, 10.0, 10.0, 10.0]
        frames[name] = pd.DataFrame(
            {
                "trade_date": DATES,
                "stock_code": code,
                "open": prices,
                "high": prices,
                "low": prices,
                "close": prices,
                "volume": 10000.0,
                "direction": ["buy", "", "sell", "", "", "buy", "", ""],
            }
        )
    return frames


def _run(frames=None, *, enabled=True, engine="slot_broker", risk=False, costs=False, volume_limit=False, cfg=None):
    frames = _frames() if frames is None else frames
    base = make_slot_like_cfg(engine)
    cfg = cfg or replace(
        base,
        portfolio=replace(
            base.portfolio,
            rebalance_on_reentry=enabled,
            initial_capital=2000.0,
            cash_buffer_pct=0.0,
            max_gross_exposure=1.0,
            max_single_position_pct=1.0,
            lot_size=1,
            allow_partial_fill=True,
        ),
        transaction_cost=replace(
            base.transaction_cost,
            enable=costs,
            commission_rate=0.001,
            min_commission=1.0,
            stamp_duty_rate=0.001,
            slippage_bps=0.0,
        ),
        trade_constraints=replace(
            base.trade_constraints,
            enable_no_trade_day=True,
            enable_limit=False,
            enable_volume_limit=volume_limit,
            max_participation_rate=1.0,
        ),
    )
    risk_cfg = replace(get_strategy_risk_config(module=DummyStrategy), enable_nv=risk, enable_dd=False)
    return merge_net_value_result_from_trading_dfs(
        frames,
        accounting_mode="cash",
        collect_ledger_artifacts=engine == "slot_broker",
        trade_days=DATES,
        execution_policy=ExecutionPolicy(
            buy_timing="next_open", sell_timing="next_open", shift_t1_sell=True, allow_intraday=False
        ),
        cfg=cfg,
        spec=SimpleNamespace(portfolio_num_j=1, portfolio_num_i=2),
        risk_cfg=risk_cfg,
    )


@pytest.mark.parametrize("engine", ["slot", "slot_broker"])
def test_reentry_equalizes_current_cash_and_preserves_portfolio_value(engine):
    result = _run(engine=engine)
    a, b = result.processed_dfs["slot_a"], result.processed_dfs["slot_b"]
    assert a["cash"].iloc[3:6].tolist() == [1200.0] * 3
    assert b["cash"].iloc[3:6].tolist() == [800.0] * 3
    assert a["cash_transfer"].tolist() == [0.0] * 6 + [-200.0, 0.0]
    assert b["cash_transfer"].tolist() == [0.0] * 6 + [200.0, 0.0]
    assert a["shares"].iloc[6] == b["shares"].iloc[6] == 100
    assert a["daily_return"].iloc[6] == b["daily_return"].iloc[6] == 0.0
    assert result.merged_df["avg_net_value"].tolist() == pytest.approx([1.0] * 8)
    if engine == "slot_broker":
        fills = result.portfolio_fills_df
        buys = fills.loc[(fills["side"] == "buy") & (fills["trade_date"] == DATES[6])]
        assert buys["cash_before"].tolist() == [1000.0, 1000.0]
        assert len(fills) == 6  # Transfers are not stock orders or fills.


def test_switch_off_keeps_independent_slot_balances():
    result = _run(enabled=False)
    assert result.processed_dfs["slot_a"]["shares"].iloc[6] == 120
    assert result.processed_dfs["slot_b"]["shares"].iloc[6] == 80
    assert "cash_transfer" not in result.processed_dfs["slot_a"]


@pytest.mark.parametrize("delayed_second_entry", [False, True])
def test_idle_slots_receive_cash_and_staggered_entry_does_not_rebalance_twice(delayed_second_entry):
    frames = _frames()
    frames["slot_b"].loc[5, "direction"] = ""
    if delayed_second_entry:
        frames["slot_b"].loc[6, "direction"] = "buy"
    result = _run(frames)
    b = result.processed_dfs["slot_b"]
    assert b["cash"].iloc[6] == 1000.0
    assert b["shares"].iloc[6] == 0
    assert b["cash_rebalanced"].sum() == 1
    assert b["shares"].iloc[7] == (100 if delayed_second_entry else 0)


def test_pending_partial_sell_prevents_transfer_even_when_another_slot_buys():
    frames = _frames()
    frames["slot_b"].loc[3, "volume"] = 0.0
    frames["slot_b"].loc[4:7, "volume"] = 20.0
    result = _run(frames, volume_limit=True)
    b = result.processed_dfs["slot_b"]
    assert b["shares"].iloc[6] > 0
    assert all(not frame["cash_rebalanced"].any() for frame in result.processed_dfs.values())
    assert result.processed_dfs["slot_a"]["shares"].iloc[6] == 120


def test_same_day_sale_is_not_available_to_the_opening_reentry():
    frames = _frames()
    frames["slot_b"].loc[3:5, "volume"] = 0.0
    result = _run(frames)
    assert result.processed_dfs["slot_b"]["shares"].iloc[5] == 100
    assert result.processed_dfs["slot_b"]["shares"].iloc[6] == 0
    assert not result.processed_dfs["slot_a"]["cash_rebalanced"].any()


@pytest.mark.parametrize("risk", [False, True])
def test_costs_and_shadow_ledger_balance_using_actual_cash(risk):
    result = _run(costs=True, risk=risk)
    frames = result.processed_dfs
    expected_budget = sum(frame["cash"].iloc[5] for frame in frames.values()) / 2
    assert expected_budget < 1000.0
    for frame in frames.values():
        assert frame["cash"].min() >= 0.0
        assert frame["cash"].iloc[5] + frame["cash_transfer"].iloc[6] == pytest.approx(expected_budget)
        assert frame["equity"].iloc[6] == pytest.approx(expected_budget - frame["total_cost"].iloc[6])
    assert sum(frame["cash_transfer"].iloc[6] for frame in frames.values()) == pytest.approx(0.0)
    assert result.cost_summary_df is not None
    assert result.merged_df["avg_net_value"].iloc[6] < result.merged_df["avg_net_value"].iloc[5]


def test_transfer_is_excluded_from_risk_returns_and_does_not_reset_risk_state():
    result = _run(risk=True)
    a, b = result.processed_dfs["slot_a"], result.processed_dfs["slot_b"]
    assert a["cash_transfer"].iloc[6] == -200.0
    assert b["cash_transfer"].iloc[6] == 200.0
    assert b["risk_state"].iloc[6] == b["risk_state"].iloc[5]
    assert a["daily_return"].iloc[6] == b["daily_return"].iloc[6] == pytest.approx(0.0)
    assert result.merged_df["avg_net_value"].iloc[6] == pytest.approx(1.0)


def test_unsorted_frames_missing_idle_days_and_dictionary_order_are_deterministic():
    expected = _run()
    frames = _frames()
    frames = {name: frames[name].drop(index=[4]).iloc[::-1] for name in reversed(frames)}
    result = _run(frames)
    pd.testing.assert_frame_equal(result.merged_df, expected.merged_df)
    pd.testing.assert_frame_equal(result.portfolio_fills_df, expected.portfolio_fills_df)


def test_incomplete_slot_set_cannot_redistribute_only_active_slots():
    with pytest.raises(ValueError, match="all configured slots"):
        _run({"slot_a": _frames()["slot_a"]})


def test_rebalances_again_after_a_second_complete_exit():
    frames = _frames()
    for name, exit_price in (("slot_a", 20.0), ("slot_b", 5.0)):
        frames[name]["direction"] = ["buy", "", "sell", "", "buy", "sell", "buy", ""]
        frames[name].loc[6, ["open", "high", "low", "close"]] = exit_price
    result = _run(frames)
    a, b = result.processed_dfs["slot_a"], result.processed_dfs["slot_b"]
    assert a.loc[a["cash_rebalanced"], "cash_transfer"].tolist() == [-200.0, -750.0]
    assert b.loc[b["cash_rebalanced"], "cash_transfer"].tolist() == [200.0, 750.0]
    assert a["shares"].iloc[-1] == b["shares"].iloc[-1] == 125


def test_future_prices_do_not_change_earlier_transfers_or_fills():
    expected = _run()
    frames = _frames()
    frames["slot_a"].loc[7, ["open", "high", "low", "close"]] = 100.0
    result = _run(frames)
    for name in frames:
        pd.testing.assert_frame_equal(result.processed_dfs[name].iloc[:7], expected.processed_dfs[name].iloc[:7])
    pd.testing.assert_frame_equal(result.portfolio_fills_df, expected.portfolio_fills_df)


def test_no_cost_comparison_rebalances_its_own_cash():
    with_cost = _run(costs=True)
    no_cost = _run(costs=False)
    summary = with_cost.cost_summary_df.set_index("portfolio")
    for name, frame in no_cost.processed_dfs.items():
        assert summary.loc[name, "net_value_pre_cost"] == pytest.approx(frame["net_value"].iloc[-1])


def test_shadow_ledger_uses_actual_inventory_even_when_raw_slots_are_flat():
    raw = _run()
    raw_frames = raw.processed_dfs
    risk_frames = {}
    fills = {}
    for name, frame in raw_frames.items():
        risk_frames[name] = frame.assign(effective_position_ratio=frame["utilization_rate"])
        fills[name] = raw.portfolio_fills_df.loc[raw.portfolio_fills_df["slot_id"] == name].copy()
    # Only 20 of B's 100 shares sold in this actual account. The raw account's
    # transfer must not authorize a transfer out of this still-invested account.
    sell = fills["slot_b"]["side"] == "sell"
    fills["slot_b"].loc[sell, ["qty", "cash_delta"]] = [20, 160.0]
    result = build_slot_broker_risk_fill_result(
        raw_processed_dfs=raw_frames,
        risk_processed_dfs=risk_frames,
        strategy_fills_dfs=fills,
        initial_slot_capital=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=None,
        rebalance_on_reentry=True,
    )
    assert result.daily_accounting_by_slot["slot_b"]["shares"].iloc[5] > 0
    assert not any(frame["cash_rebalanced"].any() for frame in result.daily_accounting_by_slot.values())
    assert result.fills_df["order_id"].is_unique


def test_config_override_runs_through_real_signal_allocation():
    from config import apply_config_overrides

    cfg = apply_config_overrides(
        make_slot_like_cfg(),
        {
            "portfolio.rebalance_on_reentry": "1",
            "portfolio.initial_capital": 2000.0,
            "portfolio.cash_buffer_pct": 0.0,
            "portfolio.max_single_position_pct": 1.0,
            "portfolio.max_gross_exposure": 1.0,
            "portfolio.lot_size": 1,
            "portfolio.enable_group_diversify": False,
            "portfolio.slot_assignment_mode": "fixed",
            "portfolio.empty_reentry_mode": "fill_all",
            "transaction_cost.enable": False,
            "trade_constraints.enable_limit": False,
            "trade_constraints.enable_volume_limit": False,
        },
    )
    assert cfg.portfolio.rebalance_on_reentry is True
    frames = {frame["stock_code"].iloc[0]: frame for frame in _frames().values()}
    signals = pd.concat([frame.loc[frame["direction"] == "buy"] for frame in frames.values()], ignore_index=True)
    signals = signals[["trade_date", "stock_code", "direction"]]
    spec = get_strategy_spec(
        module=SimpleNamespace(STRATEGY_META={"sort_spec": ["stock_code"], "portfolio_num_j": 1, "portfolio_num_i": 2})
    )
    allocation = build_trade_segments_from_frames(
        signal_df=signals,
        price_frames=frames,
        trade_days=DATES,
        cfg=cfg,
        spec=spec,
        execution_policy=ExecutionPolicy(
            buy_timing="next_open", sell_timing="next_open", shift_t1_sell=True, allow_intraday=False
        ),
    )
    result = _run(allocation.trading_dfs, cfg=cfg)
    transfers = [frame["cash_transfer"].sum() for frame in result.processed_dfs.values()]
    assert transfers == pytest.approx([-200.0, 200.0])
    assert len(result.portfolio_fills_df) == 6
