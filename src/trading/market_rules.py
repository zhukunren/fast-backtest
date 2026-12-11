from __future__ import annotations

import math
import re
from itertools import repeat
from typing import Tuple

import numpy as np
import pandas as pd

from core.constants import (
    LIMIT_UP_PCT_BEIJING,
    LIMIT_UP_PCT_CYTECH,
    LIMIT_UP_PCT_ST,
    LIMIT_UP_PERCENT_MAIN,
    PRICE_TICK_A_SHARE,
)
from core.exceptions import ConfigurationError

_ST_NAME_RE = re.compile(r"^[*＊]?\s*ST", flags=re.IGNORECASE)


def _tick_decimals(tick: float) -> int:
    text = f"{float(tick):.10f}".rstrip("0")
    if "." not in text:
        return 0
    return len(text.split(".", 1)[1])


def round_price_to_tick(price: float, *, tick: float = PRICE_TICK_A_SHARE, mode: str = "nearest") -> float:
    """Round an A-share price to the exchange tick."""
    try:
        p = float(price)
        t = float(tick)
    except Exception:
        return price
    if not math.isfinite(p) or not math.isfinite(t) or t <= 0:
        return p

    scaled = p / t
    mode_norm = str(mode).strip().lower()
    eps = 1e-12
    if mode_norm == "up":
        rounded_units = math.ceil(scaled - eps)
    elif mode_norm == "down":
        rounded_units = math.floor(scaled + eps)
    elif mode_norm in {"nearest", "round"}:
        rounded_units = math.floor(scaled + 0.5 + eps)
    else:
        raise ValueError(f"unsupported tick rounding mode: {mode!r}")
    return round(float(rounded_units) * t, _tick_decimals(t))


def limit_price(prev_close: float, pct: float, *, side: str, tick: float = PRICE_TICK_A_SHARE) -> float:
    """Return the rounded exchange limit price for a previous close and limit pct."""
    raw = float(prev_close) * (1.0 + float(pct) if str(side).strip().lower() == "up" else 1.0 - float(pct))
    return round_price_to_tick(raw, tick=tick, mode="nearest")


def is_st_name(stock_name: str | None) -> bool:
    """Check whether stock_name matches ST naming pattern."""
    if stock_name is None:
        return False
    name = str(stock_name).strip()
    if not name:
        return False
    return bool(_ST_NAME_RE.match(name))


def infer_limit_pct(
    stock_code: str | None, *, base_up_pct: float, base_down_pct: float, stock_name: str | None = None
) -> Tuple[float, float]:
    """
    保留历史信号/形态识别阈值（小数形式），不作为实际成交边界。
    成交使用 infer_execution_limit_pct 和执行日官方限制价格。
    - 创业/科创：19.8%
    - 北交所：29.8%
    - ST：4.9%（若未同时匹配科创/创业/北交所）
    - 其他：使用传入默认值
    """
    code = "" if stock_code is None else str(stock_code).strip().upper()
    code_no_suffix = code.split(".")[0]
    is_bj = code.endswith(".BJ") or code_no_suffix.startswith("BJ")
    is_kc = code_no_suffix.startswith("688") or code_no_suffix.startswith("689")
    is_cy = code_no_suffix.startswith("300") or code_no_suffix.startswith("301")
    is_st = is_st_name(stock_name)

    up = base_up_pct
    down = base_down_pct
    if is_kc or is_cy:
        up = LIMIT_UP_PCT_CYTECH
        down = LIMIT_UP_PCT_CYTECH
    if is_bj:
        up = LIMIT_UP_PCT_BEIJING
        down = LIMIT_UP_PCT_BEIJING
    if is_st and not (is_kc or is_cy or is_bj):
        up = LIMIT_UP_PCT_ST
        down = LIMIT_UP_PCT_ST
    return up, down


def infer_execution_limit_pct(
    stock_code: str | None, *, base_up_pct: float = 0.1, base_down_pct: float = 0.1, stock_name: str | None = None
) -> Tuple[float, float]:
    """Ordinary-session execution bands; legacy signal thresholds stay separate.

    Official per-session limit prices take precedence at execution. Board
    inference cannot describe IPO/no-limit sessions or all historical rules.
    """
    code = str(stock_code or "").strip().upper()
    symbol = code.split(".")[0]
    if symbol.startswith(("300", "301", "688", "689")):
        return 0.2, 0.2
    if code.endswith(".BJ") or symbol.startswith("BJ"):
        return 0.3, 0.3
    if is_st_name(stock_name):
        return 0.05, 0.05
    return base_up_pct, base_down_pct


def resolve_main_limit_percent(*, limit_up_pct: float | None = None, cfg=None) -> float:
    """
    读取配置中的主板涨停幅度（百分比）。
    - 优先使用显式传入的 limit_up_pct（小数）
    - 否则读取 cfg.trade_constraints.limit_up_pct
    - 若不可用或非法，回退到默认常量；但 cfg 必须由调用方显式提供。
    """
    if limit_up_pct is not None:
        raw = float(limit_up_pct) * 100.0
        if math.isfinite(raw) and raw > 0:
            return raw
    try:
        if cfg is not None:
            cfg_obj = cfg
        else:
            raise ConfigurationError("resolve_main_limit_percent 需要显式传入 cfg 或 limit_up_pct。")
        raw = float(getattr(cfg_obj.trade_constraints, "limit_up_pct", 0.0)) * 100.0
        if math.isfinite(raw) and raw > 0:
            return raw
    except ConfigurationError:
        raise
    except Exception:
        pass
    return LIMIT_UP_PERCENT_MAIN


def infer_limit_percent_series(
    code_series: pd.Series, *, base_main_pct: float | None = None, name_series: pd.Series | None = None
) -> pd.Series:
    """
    根据股票代码序列推断涨停幅度（百分比）。
    - 默认主板使用 base_main_pct（未传则使用 LIMIT_UP_PERCENT_MAIN）
    - 创业/科创：19.8%
    - 北交所：29.8%
    - ST：4.9%（若未同时匹配科创/创业/北交所）
    """
    if base_main_pct is None:
        base_main_pct = LIMIT_UP_PERCENT_MAIN

    if name_series is not None and not name_series.index.equals(code_series.index):
        raise ValueError("stock codes and names must have identical indexes")
    base = float(base_main_pct) / 100.0
    codes = code_series.to_numpy(copy=False)
    names = name_series.to_numpy(copy=False) if name_series is not None else None
    if pd.api.types.infer_dtype(codes, skipna=True) in {"string", "empty"} and (
        names is None or pd.api.types.infer_dtype(names, skipna=True) in {"string", "empty"}
    ):
        code_ids, unique_codes = pd.factorize(codes)
        if names is None:
            unique_names = np.empty(0, dtype=object)
            stride = 1
            pair_keys = code_ids + 1
        else:
            name_ids, unique_names = pd.factorize(names)
            stride = len(unique_names) + 1
            pair_keys = (code_ids + 1) * stride + (name_ids + 1)
        pair_ids, unique_pairs = pd.factorize(pair_keys)
        by_pair = np.empty(len(unique_pairs), dtype=np.float64)
        for index, pair in enumerate(unique_pairs):
            code_id, name_id = divmod(int(pair), stride)
            by_pair[index] = (
                infer_limit_pct(
                    unique_codes[code_id - 1] if code_id else None,
                    base_up_pct=base,
                    base_down_pct=base,
                    stock_name=unique_names[name_id - 1] if name_id else None,
                )[0]
                * 100.0
            )
        return pd.Series(by_pair[pair_ids], index=code_series.index, dtype="float64")

    # Preserve scalar string conversion for non-text inputs, including mixed
    # objects whose equality can differ from the rules' text comparisons.
    original_names = name_series if name_series is not None else repeat(None, len(code_series))
    values = [
        infer_limit_pct(code, base_up_pct=base, base_down_pct=base, stock_name=name)[0] * 100.0
        for code, name in zip(code_series, original_names, strict=True)
    ]
    return pd.Series(values, index=code_series.index, dtype="float64")
