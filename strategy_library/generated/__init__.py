"""Generated strategy modules."""

from __future__ import annotations

from pathlib import Path as _Path

from core.strategy_catalog import research_strategy_directory as _research_strategy_directory

_research = _research_strategy_directory(_Path(__file__).resolve().parents[2])
if _research.is_dir() and _research.resolve() == _research:
    __path__.append(str(_research))

__all__: list[str] = [
    "bulk_0215_rsi_reclaim",
    "bulk_0312_rsi_reclaim",
    "bulk_0315_rsi_reclaim",
    "bulk_0316_rsi_reclaim",
    "codex_2021_now_breadth_rotation_leaders_3x2",
    "codex_2021_now_breadth_thrust_leaders_3x2",
    "codex_2021_now_deep_gap_reversal_3x2",
    "codex_2021_now_dormant_range_breakout_3x2",
    "codex_2021_now_dual_horizon_restart_3x2",
    "codex_2021_now_failed_floor_reclaim_3x2",
    "codex_2021_now_gap_repair_impulse_3x2",
    "codex_2021_now_growth_acceptance_3x2",
    "codex_2021_now_growth_pullback_rebound_3x2",
    "codex_2021_now_index_confirmed_acceleration_3x2",
    "codex_2021_now_intraday_repair_reclaim_3x2",
    "codex_2021_now_opening_gap_rejection_3x2",
    "codex_2021_now_post_burst_flag_reclaim_3x2",
    "codex_2021_now_star_chinext_3x2",
    "codex_2021_now_trend_pullback_reentry_3x2",
    "codex_2024_2025_shock_reclaim_confirm",
    "codex_2024_2026_qualified_reclaim_chase",
    "codex_2024_latest_recovery_6slots",
    "codex_2024_now_ret400_win55_2x2",
    "codex_2026_amount_absorption_6slots",
    "codex_2026_breakout_momentum_6slots",
    "codex_2026_breadth_acceptance_6slots",
    "codex_2026_dual_horizon_acceleration_6slots",
    "codex_2026_gap_repair_6slots",
    "codex_2026_low_volatility_trend_6slots",
    "codex_2026_oversold_reclaim_6slots",
    "codex_2026_post_burst_flag_6slots",
    "codex_2026_trend_pullback_6slots",
    "codex_2026_volatility_squeeze_6slots",
    "codex_chase_dd_control_breakout",
    "codex_chase_momentum_breakout",
    "codex_fresh_accel_chase_breakout",
    "codex_post_burst_quiet_reclaim",
    "target_weight_reference",
]
