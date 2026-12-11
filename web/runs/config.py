from __future__ import annotations

from pathlib import Path
from typing import Any

from config.sections_trading import normalize_portfolio_allocation_overrides

_LIBRARY_OVERRIDE_KEYS: frozenset[str] = frozenset(
    {
        "strategy.module",
        "backtest.start_time",
        "backtest.end_time",
        "backtest.offset_days",
        "backtest.universe_prefixes",
        "backtest.exclude_bj",
        "backtest.exclude_st",
        "backtest.benchmark_code",
        "backtest.benchmark_name",
        "backtest.benchmark_source_codes",
        "run.run_mode",
        "run.compute_metrics",
        "run.build_topn_trade_segments_report",
        "run.topn_candidate_factor",
        "run.signal_read_fail_ratio",
        "run.allow_missing_stock_data",
        "run.check_trade_calendar",
        "run.trade_calendar_missing_warn_ratio",
        "run.signal_available_at",
        "run.exec_buy_timing",
        "run.exec_sell_timing",
        "run.exec_shift_t1",
        "run.exec_allow_intraday",
        "run.exec_allow_after_hours_fixed_price_sell",
        "transaction_cost.enable",
        "transaction_cost.commission_rate",
        "transaction_cost.min_commission",
        "transaction_cost.stamp_duty_rate",
        "transaction_cost.slippage_bps",
        "transaction_cost.include_buy_commission",
        "transaction_cost.include_sell_commission",
        "portfolio.engine",
        "portfolio.empty_reentry_mode",
        "portfolio.rebalance_on_reentry",
        "portfolio.account_corporate_actions",
        "portfolio.slot_assignment_mode",
        "portfolio.diversify_group_by",
        "portfolio.max_per_group_per_day",
        "portfolio.group_cap_fallback",
        "portfolio.initial_capital",
        "portfolio.max_positions",
        "portfolio.max_single_position_pct",
        "portfolio.max_gross_exposure",
        "portfolio.cash_buffer_pct",
        "portfolio.allow_partial_fill",
        "portfolio.lot_size",
        "portfolio.force_close_mode",
        "portfolio.position_size_method",
        "portfolio.enable_group_diversify",
        "trade_constraints.enable_no_trade_day",
        "trade_constraints.enable_limit",
        "trade_constraints.limit_up_pct",
        "trade_constraints.limit_down_pct",
        "trade_constraints.enable_volume_limit",
        "trade_constraints.max_participation_rate",
        "trade_constraints.require_next_bar",
        "trade_constraints.require_pre_close",
        "trade_constraints.limit_buffer_pct",
        "fixed_rebalance.target_weights",
        "fixed_rebalance.symbol_type",
        "fixed_rebalance.rebalance_frequency",
        "fixed_rebalance.rebalance_dates",
        "fixed_rebalance.buy_price_col",
        "fixed_rebalance.sell_price_col",
        "fixed_rebalance.mark_price_col",
        "fixed_rebalance.normalize_weights",
        "panel.source",
        "panel.price_adjustment",
        "panel.incomplete_ohlcv_policy",
        "panel.pit_snapshot_root",
        "panel.pit_snapshot_id",
        "panel.pit_snapshot_version",
        "panel.daily_fields",
    }
)


def build_output_path_overrides(output_root: Path) -> dict[str, Any]:
    root = Path(output_root)
    return {
        "paths.signal_data": root / "signal_data",
        "paths.stock_data": root / "stock_data",
        "paths.trade_data": root / "trade_data",
        "paths.return_date": root / "return_date",
        "paths.return_date_with_returns": root / "return_date_with_returns",
        "paths.net_value_unique_date": root / "net_value_unique_date",
    }


def build_batch_run_overrides(module: str, *, output_root: Path) -> dict[str, Any]:
    overrides: dict[str, Any] = {
        "strategy.module": module,
        "run.quiet": True,
        "run.plot_net_value": False,
        "run.clear_outputs": False,
        "run.clear_all_tables": False,
    }
    overrides.update(build_output_path_overrides(output_root))
    return overrides


def build_library_run_overrides(
    strat_cfg: dict[str, str], *, output_root: Path, date_overrides: dict[str, Any] | None = None
) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    normalized = normalize_portfolio_allocation_overrides(strat_cfg)
    for key, value in sorted(normalized.items(), key=lambda item: item[0].casefold()):
        if key in _LIBRARY_OVERRIDE_KEYS:
            overrides[key] = value

    if isinstance(date_overrides, dict):
        start_time = date_overrides.get("start_time")
        end_time = date_overrides.get("end_time")
        if start_time:
            overrides["backtest.start_time"] = start_time
        if end_time:
            overrides["backtest.end_time"] = end_time

    overrides["run.run_mode"] = "curve"
    overrides["run.quiet"] = True
    overrides["run.plot_net_value"] = False
    overrides["run.clear_outputs"] = False
    overrides["run.clear_all_tables"] = False
    overrides.update(build_output_path_overrides(output_root))
    return overrides


__all__ = ["build_batch_run_overrides", "build_library_run_overrides", "build_output_path_overrides"]
