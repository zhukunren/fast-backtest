"""Stable entry point for net-value merge and risk summaries."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from typing import Dict, Literal

import pandas as pd

from core.exceptions import DataValidationError

from ..evaluation.trade_segment_summary import build_trade_segments_from_processed_dfs, build_trade_segments_summary_df
from ..trade_calendar import normalize_trade_days_index
from . import merge_processing as _processing
from . import merge_risk_artifacts as _artifacts
from .cash_accounting import build_position_and_returns_cash_result
from .merge_helpers import align_slot_curve as _align_slot_curve
from .merge_helpers import build_cost_summary_df as _build_cost_summary_df
from .merge_helpers import build_risk_events_df as _build_risk_events_df
from .merge_helpers import build_risk_summary_df as _build_risk_summary_df
from .merge_helpers import build_single_merged_df as _build_single_merged_df
from .merge_helpers import merge_multiple_sources as _merge_multiple_sources
from .merge_helpers import slot_initial_capital as _slot_initial_capital
from .merge_helpers import validate_processed_dates as _validate_processed_dates
from .positions import build_position_and_returns_close_result
from .result import NetValueMergeResult


def _build_merge_result(
    *,
    merged_df: pd.DataFrame,
    processed: dict[str, pd.DataFrame],
    trade_segments_df: pd.DataFrame,
    trade_segments_summary_df: pd.DataFrame,
    risk_summary_df: pd.DataFrame | None,
    risk_events_df: pd.DataFrame | None,
    cost_df: pd.DataFrame | None,
    portfolio_orders_df: pd.DataFrame | None,
    portfolio_fills_df: pd.DataFrame | None,
    risk_orders_df: pd.DataFrame | None,
    risk_fills_df: pd.DataFrame | None,
    strategy_rejections_df: pd.DataFrame | None,
    corporate_actions: tuple[dict, ...] = (),
) -> NetValueMergeResult:
    return NetValueMergeResult(
        merged_df=merged_df,
        processed_dfs=dict(processed),
        trade_segments_df=trade_segments_df,
        trade_segments_summary_df=trade_segments_summary_df,
        risk_control_summary_df=risk_summary_df,
        risk_control_events_df=risk_events_df,
        cost_summary_df=cost_df,
        portfolio_orders_df=portfolio_orders_df,
        portfolio_fills_df=portfolio_fills_df,
        risk_orders_df=risk_orders_df,
        risk_fills_df=risk_fills_df,
        strategy_rejections_df=strategy_rejections_df,
        corporate_actions=corporate_actions,
    )


def merge_net_value_result_from_trading_dfs(
    trading_dfs: Dict[str, pd.DataFrame],
    *,
    accounting_mode: Literal["close", "cash"],
    collect_ledger_artifacts: bool = False,
    quote_store=None,
    trade_days: pd.DatetimeIndex | list[pd.Timestamp] | pd.DataFrame | None = None,
    execution_policy=None,
    cfg=None,
    spec=None,
    risk_cfg=None,
    net_value_runtime=None,
    check_cancelled: Callable[[], None] | None = None,
    stage_measure: Callable[[str], AbstractContextManager[None]] | None = None,
) -> NetValueMergeResult:
    if cfg is None or spec is None or execution_policy is None:
        raise DataValidationError("merge_net_value_result_from_trading_dfs 需要显式传入 cfg/spec/execution_policy。")
    if not trading_dfs:
        raise DataValidationError("trading_dfs 为空，无法合并净值。")
    if risk_cfg is None:
        raise DataValidationError("merge_net_value_result_from_trading_dfs 需要显式 risk_cfg。")
    if trade_days is None:
        raise DataValidationError("merge_net_value_result_from_trading_dfs 需要显式传入 trade_days。")
    trade_days_idx = normalize_trade_days_index(trade_days, name="trade_days")

    measure = nullcontext if stage_measure is None else stage_measure
    with measure("engine_position_accounting"):
        processed, raw_processed, accounting_results = _processing.process_trading_frames(
            trading_dfs,
            quote_store=quote_store,
            cfg=cfg,
            spec=spec,
            execution_policy=execution_policy,
            risk_cfg=risk_cfg,
            accounting_mode=accounting_mode,
            net_value_runtime=net_value_runtime,
            position_cash_builder=build_position_and_returns_cash_result,
            position_close_builder=build_position_and_returns_close_result,
            check_cancelled=check_cancelled,
            trade_days=trade_days_idx,
        )
    if not processed:
        raise DataValidationError("processed 为空，无法合并净值。")
    trade_segments_df = build_trade_segments_from_processed_dfs(raw_processed)
    trade_segments_summary_df = build_trade_segments_summary_df(trade_segments_df, prefix="实际交易段")
    _validate_processed_dates(processed, trade_days_idx=trade_days_idx)
    build_risk_accounting = accounting_mode == "cash" and bool(risk_cfg.enabled)
    (
        portfolio_orders_df,
        portfolio_fills_df,
        risk_orders_df,
        risk_fills_df,
        strategy_rejections_df,
        ledger_risk_events_df,
        risk_daily_by_slot,
        no_cost_risk_daily_by_slot,
        risk_action_journal,
    ) = _artifacts.build_slot_broker_artifacts(
        collect_ledger_artifacts=collect_ledger_artifacts,
        build_risk_accounting=build_risk_accounting,
        cfg=cfg,
        spec=spec,
        raw_processed=raw_processed,
        risk_processed=processed,
        accounting_results=accounting_results,
        quote_store=quote_store,
    )
    if check_cancelled is not None:
        check_cancelled()
    initial_slot_capital = _slot_initial_capital(cfg, spec=spec)
    if build_risk_accounting:
        _artifacts.apply_slot_risk_accounting(
            processed, daily_accounting_by_slot=risk_daily_by_slot, initial_slot_capital=initial_slot_capital
        )
        _validate_processed_dates(processed, trade_days_idx=trade_days_idx)
    risk_summary_df = _build_risk_summary_df(processed) if risk_cfg.enabled else None
    risk_events_df = _build_risk_events_df(processed) if risk_cfg.enabled else None
    if isinstance(ledger_risk_events_df, pd.DataFrame) and not ledger_risk_events_df.empty:
        risk_events_df = (
            pd.concat([risk_events_df, ledger_risk_events_df], ignore_index=True, sort=False)
            if isinstance(risk_events_df, pd.DataFrame) and not risk_events_df.empty
            else ledger_risk_events_df
        )
    merge_sources = {name: _align_slot_curve(df, trade_days_idx) for name, df in processed.items()}
    cost_df = _build_cost_summary_df(accounting_results)
    if build_risk_accounting:
        cost_df = _artifacts.augment_cost_summary_with_risk(
            cost_df,
            processed=processed,
            no_cost_daily_by_slot=no_cost_risk_daily_by_slot,
            initial_slot_capital=initial_slot_capital,
        )
    _artifacts.log_cost_summary(cost_df, quiet=bool(cfg.run.quiet))
    if len(merge_sources) == 1:
        name, frame = next(iter(merge_sources.items()))
        merged_df = _build_single_merged_df(name, frame)
    else:
        merged_df = _merge_multiple_sources(merge_sources)
    return _build_merge_result(
        corporate_actions=risk_action_journal
        if build_risk_accounting
        else tuple(
            {**event, "slot_id": slot}
            for slot, account in sorted(accounting_results.items(), key=lambda item: item[0].casefold())
            for event in account.corporate_actions
        ),
        merged_df=merged_df,
        processed=processed,
        trade_segments_df=trade_segments_df,
        trade_segments_summary_df=trade_segments_summary_df,
        risk_summary_df=risk_summary_df,
        risk_events_df=risk_events_df,
        cost_df=cost_df,
        portfolio_orders_df=portfolio_orders_df,
        portfolio_fills_df=portfolio_fills_df,
        risk_orders_df=risk_orders_df,
        risk_fills_df=risk_fills_df,
        strategy_rejections_df=strategy_rejections_df,
    )


__all__ = ["merge_net_value_result_from_trading_dfs"]
