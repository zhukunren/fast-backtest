"""Causal, read-time price adjustment for the authoritative raw market data.

TuShare A-share hfq prices equal the raw price times that row's adj_factor.
No end-of-window factor, forward fill, rounding or source-file mutation is used.
Volume and money-flow fields retain their original units.
"""

from __future__ import annotations

import os
from collections.abc import Iterable

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError

_PRICE_COLUMNS = ("open", "high", "low", "close", "pre_close", "change", "up_limit", "down_limit")
_REQUIRED_COLUMNS = ("adj_factor", "pre_close")


def price_adjustment_mode(cfg=None) -> str:
    panel = getattr(cfg, "panel", None)
    raw = getattr(panel, "price_adjustment", None)
    if raw is None:
        raw = os.environ.get("PRICE_PANEL_ADJUSTMENT", "none")
    mode = str(raw).strip().casefold()
    if mode not in {"none", "hfq"}:
        raise DataValidationError("panel.price_adjustment must be one of: none, hfq")
    return mode


def adjustment_read_columns(columns: Iterable[str], *, cfg) -> list[str]:
    requested = list(columns)
    if price_adjustment_mode(cfg) == "hfq":
        requested.extend(name for name in _REQUIRED_COLUMNS if name not in requested)
    return requested


def apply_price_adjustment(frame: pd.DataFrame, *, cfg, copy_frame: bool = True) -> pd.DataFrame:
    mode = price_adjustment_mode(cfg)
    existing = frame.attrs.get("price_adjustment", "none")
    if existing not in {"none", mode}:
        raise DataValidationError(f"行情复权口径与配置不一致: frame={existing!r}, config={mode!r}")
    if mode == "none" or frame.empty:
        return frame
    if existing == mode:
        return frame.copy() if copy_frame else frame
    missing = [name for name in _REQUIRED_COLUMNS if name not in frame.columns]
    if missing:
        raise DataValidationError(f"复权行情缺少必需列: {missing}; 请更新 panel 后重试")
    factors = pd.to_numeric(frame["adj_factor"], errors="coerce").to_numpy(dtype=np.float64, na_value=np.nan)
    valid = np.isfinite(factors) & (factors > 0)
    if not bool(valid.all()):
        keys = [name for name in ("stock_code", "trade_date", "adj_factor") if name in frame.columns]
        sample = frame.loc[~valid, keys].head(5).to_dict(orient="records")
        raise DataValidationError(f"复权行情 adj_factor 必须为有限正数: {sample}")
    pre_close = pd.to_numeric(frame["pre_close"], errors="coerce").to_numpy(dtype=np.float64, na_value=np.nan)
    if not bool((np.isfinite(pre_close) & (pre_close > 0)).all()):
        raise DataValidationError("复权行情 pre_close 必须为有限正数，不能回退到未复权的昨收价")
    out = frame.copy() if copy_frame else frame
    adjust_price_columns(out, factors)
    out.attrs["price_adjustment"] = mode
    return out


def adjust_price_columns(out: pd.DataFrame, factors: np.ndarray) -> None:
    """Apply already-validated, row-aligned factors to the available quote columns."""
    for name in _PRICE_COLUMNS:
        if name not in out.columns:
            continue
        values = pd.to_numeric(out[name], errors="coerce").to_numpy(dtype=np.float64, na_value=np.nan)
        with np.errstate(over="ignore", invalid="ignore"):
            adjusted = values * factors
        # Optional quote columns may be null; a finite price must stay finite.
        if bool(np.any(np.isfinite(values) & (~np.isfinite(adjusted) | ((values > 0) & (adjusted <= 0))))):
            raise DataValidationError(f"复权行情 {name} 乘以 adj_factor 后溢出或下溢")
        out[name] = adjusted
