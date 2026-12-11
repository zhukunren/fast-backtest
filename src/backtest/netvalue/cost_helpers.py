"""Net-value fee calculation, order sizing and cost summaries."""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.exceptions import ConfigurationError

from ..costs import legacy_cost_rate


def _trade_cost_rates_from_config(cfg) -> tuple[float, float]:
    return (legacy_cost_rate(cfg, side="buy"), legacy_cost_rate(cfg, side="sell"))


def _require_portfolio_fraction(value: object, *, name: str) -> float:
    try:
        pct = float(value)
    except Exception as exc:
        raise ConfigurationError(f"{name} 非法，必须是 (0, 1] 区间内的数值。") from exc
    if not (0.0 < pct <= 1.0):
        raise ConfigurationError(f"{name}={pct} 非法，必须在 (0, 1] 区间内。")
    return pct


def _resolve_slot_like_single_position_ratio(
    *, initial_capital: float, portfolio_initial_capital: float | None, max_single_position_pct: float
) -> float:
    """Translate portfolio-level cap into a slot-level rolling cap ratio."""
    slot_capital = float(initial_capital)
    total_capital = float(portfolio_initial_capital if portfolio_initial_capital is not None else initial_capital)
    if not np.isfinite(slot_capital) or slot_capital <= 0:
        return float(max_single_position_pct)
    if not np.isfinite(total_capital) or total_capital <= 0:
        return float(max_single_position_pct)
    slot_count = total_capital / slot_capital
    rounded_slot_count = round(slot_count)
    if np.isclose(slot_count, rounded_slot_count, rtol=0.0, atol=1e-9):
        slot_count = float(rounded_slot_count)
    slot_count = max(float(slot_count), 1.0)
    return min(float(max_single_position_pct) * slot_count, 1.0)


def _safe_last_value(series: pd.Series) -> float:
    if series is None or len(series) == 0:
        return np.nan
    try:
        return float(series.iloc[-1])
    except Exception:
        return np.nan


def _build_cost_summary(
    df: pd.DataFrame, *, buy_exec: pd.Series, sell_exec: pd.Series, pre_net_value: float, post_net_value: float
) -> dict:
    buy_cnt = int(pd.to_numeric(buy_exec, errors="coerce").fillna(0).astype(int).sum())
    sell_cnt = int(pd.to_numeric(sell_exec, errors="coerce").fillna(0).astype(int).sum())
    cost_drag = np.nan
    if np.isfinite(pre_net_value) and pre_net_value and np.isfinite(post_net_value):
        cost_drag = 1.0 - (post_net_value / pre_net_value)
    cost_rate_sum = (
        float(pd.to_numeric(df["cost_rate"], errors="coerce").fillna(0.0).sum()) if "cost_rate" in df.columns else 0.0
    )
    return {
        "buy_cnt": buy_cnt,
        "sell_cnt": sell_cnt,
        "net_value_pre_cost": pre_net_value,
        "net_value_post_cost": post_net_value,
        "cost_drag": cost_drag,
        "cost_rate_sum": cost_rate_sum,
    }


def _build_frame_cost_summary(
    df: pd.DataFrame, *, buy_exec: pd.Series, sell_exec: pd.Series, pre_net_value: float
) -> dict[str, object]:
    return _build_cost_summary(
        df,
        buy_exec=buy_exec,
        sell_exec=sell_exec,
        pre_net_value=pre_net_value,
        post_net_value=_safe_last_value(df["net_value"]) if "net_value" in df.columns else np.nan,
    )
