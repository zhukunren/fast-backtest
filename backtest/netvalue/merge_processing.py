"""Accounting and risk-control processing for net-value merge."""

from __future__ import annotations

from collections.abc import Callable
from typing import Dict, Literal

import pandas as pd

from core.exceptions import DataValidationError

from .cash_accounting import build_position_and_returns_cash_result, iter_position_cash_result
from .merge_helpers import slot_initial_capital
from .positions import build_position_and_returns_close_result
from .result import PositionAccountingResult
from .slot_rebalance import align_action_slot_frames, align_cash_slot_frames, run_rebalanced_slots


def process_trading_frames(
    trading_dfs: Dict[str, pd.DataFrame],
    *,
    quote_store,
    cfg,
    spec,
    execution_policy,
    risk_cfg,
    accounting_mode: Literal["close", "cash"],
    net_value_runtime=None,
    position_cash_builder=build_position_and_returns_cash_result,
    position_close_builder=build_position_and_returns_close_result,
    check_cancelled: Callable[[], None] | None = None,
    trade_days: pd.DatetimeIndex | None = None,
) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame], dict[str, PositionAccountingResult]]:
    processed: dict[str, pd.DataFrame] = {}
    raw_processed: dict[str, pd.DataFrame] = {}
    accounting_results: dict[str, PositionAccountingResult] = {}
    if accounting_mode not in {"close", "cash"}:
        raise DataValidationError(f"unsupported net-value accounting mode: {accounting_mode!r}")
    risk_enabled = bool(risk_cfg.enabled)
    if risk_enabled:
        from backtest.risk.control import apply_risk_control

    cash_accounting = accounting_mode == "cash"
    rebalance = bool(getattr(cfg.portfolio, "rebalance_on_reentry", False))
    if not rebalance and getattr(cfg, "corporate_actions", None) is not None:
        trading_dfs = align_action_slot_frames(trading_dfs, trade_days=trade_days, schedule=cfg.corporate_actions)
    if rebalance:
        if not cash_accounting or trade_days is None:
            raise DataValidationError("rebalance_on_reentry requires cash slot accounting and a trade calendar.")
        trading_dfs = align_cash_slot_frames(
            trading_dfs, trade_days=trade_days, slot_count=int(spec.portfolio_num_j) * int(spec.portfolio_num_i)
        )
        accounting_results = run_rebalanced_slots(
            {
                name: iter_position_cash_result(
                    df,
                    initial_capital=slot_initial_capital(cfg, spec=spec),
                    portfolio_initial_capital=float(cfg.portfolio.initial_capital),
                    execution_policy=execution_policy,
                    cfg=cfg,
                    quote_store=quote_store,
                    synchronize=True,
                )
                for name, df in trading_dfs.items()
            },
            check_cancelled=check_cancelled,
        )
    for name, df in trading_dfs.items():
        if check_cancelled is not None:
            check_cancelled()
        if df is None or df.empty:
            raise DataValidationError(f"{name}: trading_df 为空，无法计算净值。")
        if rebalance:
            accounting_result = accounting_results[name]
        elif cash_accounting:
            accounting_result = position_cash_builder(
                df,
                initial_capital=slot_initial_capital(cfg, spec=spec),
                portfolio_initial_capital=float(getattr(cfg.portfolio, "initial_capital", 1.0) or 1.0),
                execution_policy=execution_policy,
                cfg=cfg,
                quote_store=quote_store,
            )
        else:
            accounting_result = position_close_builder(
                df, execution_policy=execution_policy, cfg=cfg, runtime=net_value_runtime
            )
        if check_cancelled is not None:
            check_cancelled()
        processed_df = accounting_result.frame
        accounting_results[name] = accounting_result
        raw_processed[name] = processed_df
        if risk_enabled:
            processed_df = apply_risk_control(
                processed_df,
                allow_intraday=bool(execution_policy.allow_intraday),
                execution_policy=execution_policy,
                enable_nv=risk_cfg.enable_nv,
                enable_dd=risk_cfg.enable_dd,
                warn_dd=risk_cfg.warn_dd,
                danger_dd=risk_cfg.danger_dd,
                lock_dd=risk_cfg.lock_dd,
                nv_warn=risk_cfg.nv_warn,
                nv_danger=risk_cfg.nv_danger,
                nv_clear=risk_cfg.nv_clear,
                nv_ratios=risk_cfg.nv_ratios,
                dd_ratios=risk_cfg.dd_ratios,
                daily_return_scope="portfolio" if cash_accounting else "invested",
                portfolio_position_ratio=(
                    pd.to_numeric(processed_df["utilization_rate"], errors="raise").to_numpy(
                        dtype="float64", copy=False
                    )
                    if cash_accounting
                    else None
                ),
            )
        if check_cancelled is not None:
            check_cancelled()
        processed[name] = processed_df
    return processed, raw_processed, accounting_results


__all__ = ["process_trading_frames"]
