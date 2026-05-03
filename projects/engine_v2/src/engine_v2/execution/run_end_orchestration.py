"""Shared run-end orchestration helpers for next-open execution policies."""
from __future__ import annotations

from typing import Any, Sequence

from engine_v2.domain.cashflow import PendingCashBucket
from engine_v2.domain.fills import Fill
from engine_v2.domain.positions import PositionLot
from engine_v2.domain.rejections import OrderRejection

from .attempt_orchestration import _AttemptRuntimeState
from .cash_margin_closeout import _trade_dates_after


def finalize_long_only_run_end(
    *,
    policy: Any,
    runtime_state: _AttemptRuntimeState,
    run_trade_dates: Sequence[str],
    calendar_trade_dates: Sequence[str],
    market_data,
    settled_cash: float,
    pending_proceeds: tuple[PendingCashBucket, ...],
    open_positions: dict[str, float],
    intraday_credit_used: float,
    intraday_credit_limit: float,
    margin_loan: float,
    max_margin_loan: float,
    margin_interest_daily_rate: float,
    settlement_lag: int,
    long_maintenance_margin_ratio: float,
    house_maintenance_margin_buffer_ratio: float,
    remaining_liquidity_by_bar: dict[tuple[str, str, str], float],
    fills: list[Fill],
    rejections: list[OrderRejection],
) -> None:
    """Roll long-only state through the remaining run dates and apply forced closeouts."""
    if (
        runtime_state.active_execution_date is None
        or not run_trade_dates
        or runtime_state.active_execution_date not in run_trade_dates
    ):
        return

    for trade_date in _trade_dates_after(
        trade_dates=run_trade_dates,
        start_date=runtime_state.active_execution_date,
        end_date=run_trade_dates[-1],
    ):
        settled_cash, pending_proceeds, intraday_credit_used, margin_loan = policy._roll_cash_state_to_execution_date(
            settled_cash=settled_cash,
            pending_proceeds=pending_proceeds,
            intraday_credit_used=intraday_credit_used,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            from_date=runtime_state.active_execution_date,
            to_date=trade_date,
            trade_dates=calendar_trade_dates,
            margin_interest_daily_rate=margin_interest_daily_rate,
        )
        runtime_state.active_execution_date = trade_date
        (
            settled_cash,
            pending_proceeds,
            open_positions,
            intraday_credit_used,
            margin_loan,
            forced_liquidation_fills,
            forced_liquidation_rejections,
            remaining_liquidity_by_bar,
        ) = policy._apply_forced_maintenance_liquidations_for_date(
            trade_date=trade_date,
            market_data=market_data,
            settled_cash=settled_cash,
            pending_proceeds=pending_proceeds,
            open_positions=open_positions,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            trade_dates=calendar_trade_dates,
            settlement_lag=settlement_lag,
            long_maintenance_margin_ratio=long_maintenance_margin_ratio,
            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            remaining_liquidity_by_bar=remaining_liquidity_by_bar,
        )
        fills.extend(forced_liquidation_fills)
        rejections.extend(forced_liquidation_rejections)


def finalize_long_short_run_end(
    *,
    policy: Any,
    runtime_state: _AttemptRuntimeState,
    run_trade_dates: Sequence[str],
    calendar_trade_dates: Sequence[str],
    market_data,
    free_cash: float,
    held_short_proceeds: float,
    pending_proceeds: tuple[PendingCashBucket, ...],
    open_long_positions: dict[str, float],
    open_short_lots: dict[str, tuple[PositionLot, ...]],
    intraday_credit_used: float,
    intraday_credit_limit: float,
    margin_loan: float,
    max_margin_loan: float,
    margin_interest_daily_rate: float,
    short_borrow_daily_rate: float,
    settlement_lag: int,
    long_maintenance_margin_ratio: float,
    short_maintenance_margin_ratio: float,
    house_maintenance_margin_buffer_ratio: float,
    remaining_liquidity_by_bar: dict[tuple[str, str, str], float],
    fills: list[Fill],
    rejections: list[OrderRejection],
) -> None:
    """Roll long-short state through the remaining run dates and apply forced closeouts."""
    if (
        runtime_state.active_execution_date is None
        or not run_trade_dates
        or runtime_state.active_execution_date not in run_trade_dates
    ):
        return

    for trade_date in _trade_dates_after(
        trade_dates=run_trade_dates,
        start_date=runtime_state.active_execution_date,
        end_date=run_trade_dates[-1],
    ):
        (
            free_cash,
            pending_proceeds,
            intraday_credit_used,
            margin_loan,
            open_short_lots,
        ) = policy._roll_cash_state_to_execution_date(
            free_cash=free_cash,
            pending_proceeds=pending_proceeds,
            intraday_credit_used=intraday_credit_used,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            open_short_lots=open_short_lots,
            from_date=runtime_state.active_execution_date,
            to_date=trade_date,
            trade_dates=calendar_trade_dates,
            market_data=market_data,
            margin_interest_daily_rate=margin_interest_daily_rate,
            short_borrow_daily_rate=short_borrow_daily_rate,
        )
        runtime_state.active_execution_date = trade_date
        (
            free_cash,
            held_short_proceeds,
            pending_proceeds,
            open_long_positions,
            open_short_lots,
            intraday_credit_used,
            margin_loan,
            locate_closeout_fills,
            locate_closeout_rejections,
            remaining_liquidity_by_bar,
        ) = policy._apply_forced_locate_closeouts_for_date(
            trade_date=trade_date,
            market_data=market_data,
            free_cash=free_cash,
            held_short_proceeds=held_short_proceeds,
            pending_proceeds=pending_proceeds,
            open_long_positions=open_long_positions,
            open_short_lots=open_short_lots,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            trade_dates=calendar_trade_dates,
            settlement_lag=settlement_lag,
            remaining_liquidity_by_bar=remaining_liquidity_by_bar,
        )
        fills.extend(locate_closeout_fills)
        rejections.extend(locate_closeout_rejections)
        (
            free_cash,
            held_short_proceeds,
            pending_proceeds,
            open_long_positions,
            open_short_lots,
            intraday_credit_used,
            margin_loan,
            forced_liquidation_fills,
            forced_liquidation_rejections,
            remaining_liquidity_by_bar,
        ) = policy._apply_forced_maintenance_liquidations_for_date(
            trade_date=trade_date,
            market_data=market_data,
            free_cash=free_cash,
            held_short_proceeds=held_short_proceeds,
            pending_proceeds=pending_proceeds,
            open_long_positions=open_long_positions,
            open_short_lots=open_short_lots,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            trade_dates=calendar_trade_dates,
            settlement_lag=settlement_lag,
            long_maintenance_margin_ratio=long_maintenance_margin_ratio,
            short_maintenance_margin_ratio=short_maintenance_margin_ratio,
            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            remaining_liquidity_by_bar=remaining_liquidity_by_bar,
        )
        fills.extend(forced_liquidation_fills)
        rejections.extend(forced_liquidation_rejections)


__all__ = [
    "finalize_long_only_run_end",
    "finalize_long_short_run_end",
]
