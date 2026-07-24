"""
Pre-check tradability for merged buy signals.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from core.constants import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    DIRECTION_BUY,
    SIGNAL_COL_DIRECTION,
)
from core.constants import (
    FLOAT_TOLERANCE,
    LIMIT_UP_PCT_BEIJING,
    LIMIT_UP_PCT_CYTECH,
    LIMIT_UP_PCT_ST,
    PRICE_TICK_A_SHARE,
)
from core.logging import log_info, log_warn
from trading.market_rules import _ST_NAME_RE, is_st_stock
from core.normalizers import dedup_by_trade_date
from core.caching.price_data_cache import PriceDataCache
from core.normalizers import normalize_direction_series


@dataclass(frozen=True, slots=True)
class PrecheckResult:
    frame: pd.DataFrame
    diagnostics: dict[str, int | str | bool]


def _buy_row_mask(group: pd.DataFrame) -> np.ndarray:
    if "buy_signal" in group.columns or "buy_signal_raw" in group.columns:
        buy_mask = pd.Series(False, index=group.index)
        if "buy_signal" in group.columns:
            buy_mask = buy_mask | group["buy_signal"].fillna(False).astype(bool)
        if "buy_signal_raw" in group.columns:
            buy_mask = buy_mask | group["buy_signal_raw"].fillna(False).astype(bool)
        return buy_mask.to_numpy(dtype=bool)
    if SIGNAL_COL_DIRECTION in group.columns:
        directions = normalize_direction_series(group[SIGNAL_COL_DIRECTION])
        return directions.eq(DIRECTION_BUY).to_numpy(dtype=bool)
    return np.ones(len(group), dtype=bool)


def _drop_limit_locked_buys(
    *,
    code: str,
    cons,
    stock_name_arr: np.ndarray | None,
    exec_pos: np.ndarray,
    prev_close: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    active_mask: np.ndarray,
    valid_positions: np.ndarray,
    keep_mask: np.ndarray,
) -> int:
    code_upper = code.upper().strip()
    code_no_suffix = code_upper.split(".")[0]
    is_beijing = code_upper.endswith(".BJ") or code_no_suffix.startswith("BJ")
    is_science = code_no_suffix.startswith("688") or code_no_suffix.startswith("689")
    is_growth = code_no_suffix.startswith("300") or code_no_suffix.startswith("301")
    if is_science or is_growth:
        up_pct = np.full(len(valid_positions), LIMIT_UP_PCT_CYTECH, dtype="float64")
    elif is_beijing:
        up_pct = np.full(len(valid_positions), LIMIT_UP_PCT_BEIJING, dtype="float64")
    elif is_st_stock(code_upper):
        up_pct = np.full(len(valid_positions), LIMIT_UP_PCT_ST, dtype="float64")
    else:
        up_pct = np.full(len(valid_positions), cons.limit_up_pct, dtype="float64")
        if stock_name_arr is not None:
            st_name_mask = (
                pd.Series(stock_name_arr[exec_pos], dtype=object)
                .astype(str)
                .str.strip()
                .str.match(_ST_NAME_RE, na=False)
                .to_numpy(dtype=bool)
            )
            if st_name_mask.any():
                up_pct[st_name_mask] = LIMIT_UP_PCT_ST
    raw_limit_up = prev_close * (1.0 + up_pct)
    limit_up = np.floor(raw_limit_up / PRICE_TICK_A_SHARE + 0.5 + 1e-12) * PRICE_TICK_A_SHARE
    locked = (
        active_mask
        & (prev_close > 0)
        & (low >= (limit_up - FLOAT_TOLERANCE))
        & (close >= (limit_up - FLOAT_TOLERANCE))
    )
    locked_count = int(locked.sum())
    if locked_count:
        keep_mask[valid_positions[locked]] = False
    return locked_count


def _log_precheck_diagnostics(diagnostics: dict[str, int | str | bool]) -> None:
    messages = (
        ("warn_missing_price", "缺行情/缺next_bar 放行"),
        ("drop_missing_price", "缺行情/缺next_bar 过滤"),
        ("drop_no_trade", "停牌/无量过滤"),
        ("drop_limit", "涨停过滤"),
        ("warn_exception", "异常放行"),
    )
    parts = [
        f"{label} {int(diagnostics[key])}"
        for key, label in messages
        if int(diagnostics[key]) > 0
    ]
    if parts:
        log_info("预检结果：" + "，".join(parts) + "。")


def precheck_tradable_result(
    df: pd.DataFrame,
    *,
    cfg=None,
    price_frames: dict[str, pd.DataFrame] | None = None,
    execution_policy=None,
    runtime_cache=None,
) -> PrecheckResult:
    """
    对买入信号做可成交预检：
    - 次日开盘涨停则过滤（板块化限幅，与撮合层一致）
    - 无量/停牌（enable_no_trade_day）过滤
    - 缺少行情/next_bar：默认过滤，可通过 config.trade_constraints.require_next_bar=0 放行
    仅过滤 buy，卖出留给状态机处理。
    """
    if cfg is None:
        raise ValueError("precheck_tradable 需要显式传入 cfg。")
    cons = cfg.trade_constraints
    if not (cfg.run.precheck_tradable_topn and cons):
        return PrecheckResult(
            frame=df,
            diagnostics={
                "enabled": False,
                "input_rows": int(len(df)),
                "output_rows": int(len(df)),
            },
        )
    buy_timing = str(
        getattr(execution_policy, "buy_timing", getattr(cfg.run, "exec_buy_timing", "next_open")) or ""
    ).strip().lower() or "next_open"
    buy_is_signal_close = buy_timing == "signal_close"

    df = df.copy()
    df = df.reset_index(drop=True)

    price_cache = PriceDataCache(
        cfg=cfg,
        runtime_cache=runtime_cache,
        frames=price_frames,
        use_runtime_cache=True,
        allow_missing=True,
    )

    filtered = []
    warn_missing_price = 0
    drop_missing_price = 0
    drop_no_trade = 0
    drop_limit = 0
    warn_exception = 0
    for code, g in df.groupby(COL_STOCK_CODE, sort=False):
        code = str(code).strip()
        try:
            price_df = price_cache.get(code, allow_missing=True)
            if price_df is None or price_df.empty:
                if cons.require_next_bar:
                    drop_missing_price += len(g)
                    continue
                warn_missing_price += len(g)
                filtered.append(g)
                continue
            price_df = dedup_by_trade_date(
                price_df,
                date_col=COL_TRADE_DATE,
                keep="last",
                presorted=True,
                assume_normalized=True,
            )
            price_dates = pd.Index(price_df[COL_TRADE_DATE])
            p_stock_name_arr = None
            if "stock_name" in price_df.columns and len(price_df) > 0:
                p_stock_name_arr = price_df["stock_name"].to_numpy(dtype=object, copy=False)
            # 仅对 buy 行做逐行判断，减少 Python 开销
            is_buy = _buy_row_mask(g)

            if not is_buy.any():
                filtered.append(g)
                continue

            trade_dates = g[COL_TRADE_DATE].to_numpy()
            idx_pos = price_dates.get_indexer(trade_dates)
            keep_mask = np.ones(len(g), dtype=bool)
            last_idx = len(price_df) - 1

            # Extract numpy arrays once to avoid per-row iloc (Series creation)
            p_close = price_df["close"].to_numpy(dtype="float64", copy=False)
            p_open = price_df["open"].to_numpy(dtype="float64", copy=False)
            p_high = price_df["high"].to_numpy(dtype="float64", copy=False)
            p_low = price_df["low"].to_numpy(dtype="float64", copy=False)
            p_vol = price_df["volume"].to_numpy(dtype="float64", copy=False) if "volume" in price_df.columns else None

            buy_mask = is_buy
            if buy_is_signal_close:
                valid_idx = (idx_pos >= 0) & (idx_pos <= last_idx)
            else:
                valid_idx = (idx_pos >= 0) & (idx_pos < last_idx)
            miss_mask = buy_mask & ~valid_idx
            if miss_mask.any():
                miss_cnt = int(miss_mask.sum())
                if cons.require_next_bar:
                    drop_missing_price += miss_cnt
                    keep_mask[miss_mask] = False
                else:
                    warn_missing_price += miss_cnt

            vmask = buy_mask & valid_idx & keep_mask
            if vmask.any():
                vpos = np.flatnonzero(vmask)
                i0 = idx_pos[vpos]
                exec_pos = i0 if buy_is_signal_close else i0 + 1
                prev_pos = i0 - 1 if buy_is_signal_close else i0

                prev_close = np.full(len(vpos), np.nan, dtype="float64")
                prev_valid = prev_pos >= 0
                if prev_valid.any():
                    prev_close[prev_valid] = p_close[prev_pos[prev_valid]]
                open1 = p_open[exec_pos]
                high1 = p_high[exec_pos]
                low1 = p_low[exec_pos]
                close1 = p_close[exec_pos]

                finite_mask = (
                    np.isfinite(prev_close)
                    & np.isfinite(open1)
                    & np.isfinite(high1)
                    & np.isfinite(low1)
                    & np.isfinite(close1)
                )
                if buy_is_signal_close:
                    finite_mask = (
                        np.isfinite(open1)
                        & np.isfinite(high1)
                        & np.isfinite(low1)
                        & np.isfinite(close1)
                    )
                if not finite_mask.all():
                    miss_cnt = int((~finite_mask).sum())
                    if cons.require_next_bar:
                        drop_missing_price += miss_cnt
                        keep_mask[vpos[~finite_mask]] = False
                    else:
                        warn_missing_price += miss_cnt
                active_mask = finite_mask.copy()

                if cons.enable_no_trade_day and active_mask.any():
                    if p_vol is None:
                        no_trade = active_mask.copy()
                    else:
                        vol1 = p_vol[exec_pos]
                        price_zero = (
                            (np.abs(open1) <= FLOAT_TOLERANCE)
                            | (np.abs(high1) <= FLOAT_TOLERANCE)
                            | (np.abs(low1) <= FLOAT_TOLERANCE)
                            | (np.abs(close1) <= FLOAT_TOLERANCE)
                        )
                        vol_bad = (~np.isfinite(vol1)) | (vol1 <= FLOAT_TOLERANCE)
                        no_trade = active_mask & (price_zero | vol_bad)
                    if no_trade.any():
                        drop_no_trade += int(no_trade.sum())
                        keep_mask[vpos[no_trade]] = False
                    active_mask = active_mask & ~no_trade

                if cons.enable_limit and active_mask.any():
                    drop_limit += _drop_limit_locked_buys(
                        code=code,
                        cons=cons,
                        stock_name_arr=p_stock_name_arr,
                        exec_pos=exec_pos,
                        prev_close=prev_close,
                        low=low1,
                        close=close1,
                        active_mask=active_mask,
                        valid_positions=vpos,
                        keep_mask=keep_mask,
                    )
            g = g.loc[keep_mask].reset_index(drop=True)
            filtered.append(g)
        except Exception as exc:
            warn_exception += len(g)
            log_warn(
                f"precheck_tradable_failed code={code} err={exc}; keep signals unfiltered",
            )
            filtered.append(g)
            continue

    out = pd.concat(filtered, ignore_index=True) if filtered else pd.DataFrame(columns=df.columns)
    diagnostics: dict[str, int | str | bool] = {
        "input_rows": int(len(df)),
        "output_rows": int(len(out)),
        "buy_timing": buy_timing,
        "require_next_bar": bool(cons.require_next_bar),
        "warn_missing_price": int(warn_missing_price),
        "drop_missing_price": int(drop_missing_price),
        "drop_no_trade": int(drop_no_trade),
        "drop_limit": int(drop_limit),
        "warn_exception": int(warn_exception),
    }
    _log_precheck_diagnostics(diagnostics)
    return PrecheckResult(frame=out, diagnostics=diagnostics)


def precheck_tradable(
    df: pd.DataFrame,
    *,
    cfg=None,
    price_frames: dict[str, pd.DataFrame] | None = None,
    execution_policy=None,
    runtime_cache=None,
) -> pd.DataFrame:
    return precheck_tradable_result(
        df,
        cfg=cfg,
        price_frames=price_frames,
        execution_policy=execution_policy,
        runtime_cache=runtime_cache,
    ).frame


__all__ = ["PrecheckResult", "precheck_tradable", "precheck_tradable_result"]
