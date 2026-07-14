"""Shared schema and value helpers for web artifact exporters."""
from __future__ import annotations

from typing import Any

import pandas as pd

from backtest.results import PortfolioArtifacts

EXECUTION_COLUMNS = [
    "日期", "组合", "股票代码", "方向", "股数", "成交价", "手续费", "印花税", "滑点",
    "手续费+印花税", "资金变动", "来源", "原仓位", "目标仓位", "风控原因", "净值风控",
    "回撤风控", "备注",
]

ORDER_COLUMNS = [
    "日期", "组合", "订单号", "股票代码", "方向", "委托股数", "成交股数", "价格",
    "状态", "原因", "来源", "价格类型", "备注",
]


def _safe_float(value: Any) -> float:
    try:
        number = float(value)
        return 0.0 if pd.isna(number) else number
    except Exception:
        return 0.0


def _resolved_trades_df(artifacts: PortfolioArtifacts) -> pd.DataFrame | None:
    df = artifacts.trade_segments_df_or_none()
    if isinstance(df, pd.DataFrame) and not df.empty:
        return df
    return artifacts.trade_segments_summary_df_or_none()


def _sorted_return_frames(artifacts: PortfolioArtifacts) -> list[tuple[str, pd.DataFrame]]:
    return artifacts.sorted_return_date_with_returns_items()


def _slot_label(name: str) -> str:
    return str(name).replace("df_", "").replace("_with_returns", "").replace("_", "-")


def _format_trade_date(value: Any) -> str:
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    parsed = pd.to_datetime(value, errors="coerce")
    return str(value or "") if pd.isna(parsed) else parsed.strftime("%Y-%m-%d")


def _clean_float(value: Any, *, digits: int | None = None) -> float | None:
    try:
        number = float(value)
    except Exception:
        return None
    if pd.isna(number):
        return None
    return round(number, digits) if isinstance(digits, int) else number


def _clean_int(value: Any) -> int | None:
    try:
        number = float(value)
    except Exception:
        return None
    if pd.isna(number):
        return None
    rounded = round(number)
    return int(rounded) if abs(number - rounded) <= 1e-9 else int(number)


def _normalize_holding_code_text(value: Any) -> str:
    text = str(value or "").strip()
    if not text or text.casefold() in {"none", "null", "nan"}:
        return ""
    return text


def _normalize_initial_asset_hint(value: Any) -> float | None:
    amount = _clean_float(value)
    return None if amount is None or float(amount) <= 0.0 else float(amount)


def _resolve_slot_initial_asset_hint(initial_asset_hint: Any, slot_count: int) -> float | None:
    total_asset = _normalize_initial_asset_hint(initial_asset_hint)
    if total_asset is None or int(slot_count) <= 0:
        return None
    return float(total_asset) / float(slot_count)


__all__ = ["EXECUTION_COLUMNS", "ORDER_COLUMNS"]
