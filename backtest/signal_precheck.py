"""
Pre-check tradability for merged buy signals.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from config import get_config
from core import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    DIRECTION_BUY,
    MemoryStore,
    SIGNAL_COL_DIRECTION,
)
from core.global_store import require_store
from core.logging_utils import log_info, log_warn
from core.normalizers import dedup_by_trade_date
from core.pipeline_io import is_fast_pipeline
from core.price_cache import PriceDataCache
from core.validators import normalize_direction_series

from .constraints import is_tradable


def precheck_tradable(df: pd.DataFrame, *, store: MemoryStore) -> pd.DataFrame:
    """
    对买入信号做可成交预检：
    - 次日开盘涨停则过滤（板块化限幅，与撮合层一致）
    - 无量/停牌（enable_no_trade_day）过滤
    - 缺少行情/next_bar：默认过滤，可通过 config.trade_constraints.require_next_bar=0 放行
    仅过滤 buy，卖出留给状态机处理。
    """
    cfg = get_config()
    fast_pipeline = is_fast_pipeline(cfg)
    cons = cfg.trade_constraints
    if not (cfg.run.precheck_tradable_topn and cons):
        return df

    store = require_store(store, name="precheck_tradable")
    df = df.copy()
    df = df.reset_index(drop=True)

    price_cache = PriceDataCache(
        cfg=cfg,
        store=store,
        use_store=fast_pipeline,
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
            if "buy_signal" in g.columns or "buy_signal_raw" in g.columns:
                buy_mask = pd.Series(False, index=g.index)
                if "buy_signal" in g.columns:
                    buy_mask = buy_mask | g["buy_signal"].fillna(False).astype(bool)
                if "buy_signal_raw" in g.columns:
                    buy_mask = buy_mask | g["buy_signal_raw"].fillna(False).astype(bool)
                is_buy = buy_mask.to_numpy(dtype=bool)
            elif SIGNAL_COL_DIRECTION in g.columns:
                dirs = normalize_direction_series(g[SIGNAL_COL_DIRECTION])
                is_buy = dirs.eq(DIRECTION_BUY).to_numpy(dtype=bool)
            else:
                is_buy = np.ones(len(g), dtype=bool)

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

            for i in range(len(g)):
                if not is_buy[i]:
                    continue
                idx = int(idx_pos[i])
                if idx < 0:
                    if cons.require_next_bar:
                        drop_missing_price += 1
                        keep_mask[i] = False
                    else:
                        warn_missing_price += 1
                    continue
                if idx >= last_idx:
                    if cons.require_next_bar:
                        drop_missing_price += 1
                        keep_mask[i] = False
                    else:
                        warn_missing_price += 1
                    continue

                i1 = idx + 1
                bar_today = {"close": p_close[idx]}
                bar_next = {
                    "open": p_open[i1],
                    "high": p_high[i1],
                    "low": p_low[i1],
                    "close": p_close[i1],
                }
                if p_vol is not None:
                    bar_next["volume"] = p_vol[i1]
                if p_stock_name_arr is not None:
                    name_val = p_stock_name_arr[i1]
                    if isinstance(name_val, float) and np.isnan(name_val):
                        name_val = None
                    if name_val is not None:
                        name_str = str(name_val).strip()
                        if name_str:
                            bar_next["stock_name"] = name_str
                ok, reason = is_tradable(
                    bar_today=bar_today,
                    bar_next=bar_next,
                    cons=cons,
                    side="buy",
                    stock_code=code,
                )
                if not ok:
                    if reason == "no_trade_day":
                        drop_no_trade += 1
                    elif reason == "limit_locked":
                        drop_limit += 1
                    else:
                        drop_missing_price += 1
                    keep_mask[i] = False
                    continue
                if reason == "missing_price":
                    warn_missing_price += 1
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
    if any(x > 0 for x in [warn_missing_price, drop_missing_price, drop_no_trade, drop_limit, warn_exception]):
        parts = []
        if warn_missing_price:
            parts.append(f"缺行情/缺next_bar 放行 {warn_missing_price}")
        if drop_missing_price:
            parts.append(f"缺行情/缺next_bar 过滤 {drop_missing_price}")
        if drop_no_trade:
            parts.append(f"停牌/无量过滤 {drop_no_trade}")
        if drop_limit:
            parts.append(f"涨停过滤 {drop_limit}")
        if warn_exception:
            parts.append(f"异常放行 {warn_exception}")
        log_info("预检结果：" + "，".join(parts) + "。")
    return out


__all__ = ["precheck_tradable"]
