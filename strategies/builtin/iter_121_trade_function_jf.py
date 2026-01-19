from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy
from .common import prepare_ohlcv, rsi

"""
Strategy: S12100_RSI2_MFI_TIDX_DD60_EXIT_PORTFOLIO8

Based on iter_113 trade logic (low drawdown), but with a smaller rolling
paper-portfolio grid (4x2) to increase capital utilization and improve return.

Future-window rule:
- No future window data for indicators/conditions.
- shift(-1) allowed ONLY for tradability filter (next-open limit-up cannot buy).
"""

_INDEX_CACHE: dict = {}


def _read_index_cached(
    symbol_code: str,
    df: pd.DataFrame,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    from data import read_day_from_mysql

    if start_date is None or end_date is None:
        if df.empty:
            raise ValueError("df is empty; cannot infer index date range.")
        start_ts = pd.Timestamp(df["trade_date"].iloc[0]).normalize()
        end_ts = pd.Timestamp(df["trade_date"].iloc[-1]).normalize()
        if start_date is None:
            start_date = start_ts.strftime("%Y%m%d")
        if end_date is None:
            end_date = end_ts.strftime("%Y%m%d")

    cols_key = tuple(columns) if columns else None
    key = (str(symbol_code), str(start_date or ""), str(end_date or ""), cols_key)
    if key in _INDEX_CACHE:
        return _INDEX_CACHE[key].copy()

    out = read_day_from_mysql(
        str(symbol_code),
        symbol_type="index",
        start_date=start_date,
        end_date=end_date,
        columns=columns,
    )
    _INDEX_CACHE[key] = out
    return out.copy()


def _align_timing_signal(timing_ok: pd.Series, df: pd.DataFrame) -> pd.Series:
    if not isinstance(timing_ok, pd.Series):
        timing_ok = pd.Series(timing_ok, index=df.index)

    if not timing_ok.index.equals(df.index):
        if isinstance(timing_ok.index, pd.DatetimeIndex) and "trade_date" in df.columns:
            timing_ok = timing_ok[~timing_ok.index.duplicated(keep="last")]
            timing_ok = pd.Series(df["trade_date"].map(timing_ok), index=df.index)
        elif len(timing_ok) == len(df):
            timing_ok = timing_ok.reset_index(drop=True)
            timing_ok.index = df.index
        else:
            raise ValueError(
                "timing_ok must align with df: "
                f"len(timing_ok)={len(timing_ok)} len(df)={len(df)}"
            )

    return timing_ok.fillna(False).astype(bool)


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 8,
        "sort_spec": ["-score"],
        "append_stock_code_tiebreaker": True,
        "portfolio_num_j": 4,
        "portfolio_num_i": 2,
    }

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        df = prepare_ohlcv(df)

        if df["stock_code"].isna().any() or (df["stock_code"].astype(str).str.strip() == "").any():
            bad = df.loc[
                df["stock_code"].isna() | (df["stock_code"].astype(str).str.strip() == ""),
                ["trade_date", "stock_code"],
            ].head(5)
            raise ValueError(f"stock_code contains empty values: {bad.to_dict(orient='records')}")

        C, H, L, V = df["close"], df["high"], df["low"], df["volume"]

        df["ret1"] = C.pct_change(1, fill_method=None)
        df["ma20"] = C.rolling(20, min_periods=20).mean()
        df["ma60"] = C.rolling(60, min_periods=60).mean()
        df["rsi2"] = rsi(C, 2)

        tp = (H + L + C) / 3.0
        raw_mf = tp * V
        pos_mf = raw_mf.where(tp > tp.shift(1), 0.0)
        neg_mf = raw_mf.where(tp < tp.shift(1), 0.0)
        pos_sum = pos_mf.rolling(14, min_periods=14).sum()
        neg_sum = neg_mf.rolling(14, min_periods=14).sum()
        mf_ratio = pos_sum / neg_sum.replace(0, np.nan)
        df["mfi14"] = 100 - (100 / (1 + mf_ratio))

        index_code = "399006.SZ"
        try:
            idx = _read_index_cached(index_code, df, columns=["trade_date", "close"])
            idx = idx.copy()
            idx.columns = idx.columns.astype(str).str.lower()
            idx["trade_date"] = pd.to_datetime(idx["trade_date"], errors="raise").dt.normalize()
            idx = idx.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)

            idx_close = pd.to_numeric(idx["close"], errors="coerce").replace(0, np.nan)
            idx["ma20"] = idx_close.rolling(20, min_periods=20).mean()
            idx["ma120"] = idx_close.rolling(120, min_periods=120).mean()
            idx["ret1"] = idx_close.pct_change(1, fill_method=None)
            idx_roll_max60 = idx_close.rolling(60, min_periods=60).max()
            idx["dd60"] = idx_close / idx_roll_max60.replace(0, np.nan) - 1.0

            idx_aligned = idx.set_index("trade_date").reindex(df["trade_date"]).ffill().reset_index(drop=True)
            idx_close_a = pd.to_numeric(idx_aligned["close"], errors="coerce").replace(0, np.nan)
            idx_ma20_a = pd.to_numeric(idx_aligned["ma20"], errors="coerce")
            idx_ma120_a = pd.to_numeric(idx_aligned["ma120"], errors="coerce")
            idx_ret1_a = pd.to_numeric(idx_aligned["ret1"], errors="coerce")
            idx_dd60_a = pd.to_numeric(idx_aligned["dd60"], errors="coerce")

            timing_ok = (idx_close_a > idx_ma120_a) & (idx_close_a > idx_ma20_a)
            timing_ok = pd.Series(np.asarray(timing_ok, dtype=bool), index=df.index).fillna(False)

            market_off = (idx_close_a < idx_ma20_a) | (idx_dd60_a < -0.08) | (idx_ret1_a < -0.05)
            market_off = pd.Series(np.asarray(market_off, dtype=bool), index=df.index).fillna(False)
        except Exception:
            timing_ok = pd.Series(True, index=df.index)
            market_off = pd.Series(False, index=df.index)

        timing_ok = _align_timing_signal(timing_ok, df)
        market_off = _align_timing_signal(market_off, df)

        risk_ok = df["ret1"].abs() < 0.19
        trend_ok = df["ma20"] > df["ma60"]
        buy_cond = (
            (df["rsi2"] > 10)
            & (df["rsi2"].shift(1) <= 5)
            & (df["mfi14"] > 30)
            & (C > df["ma20"])
            & trend_ok
            & risk_ok
        )
        buy_cond = buy_cond.fillna(False) & timing_ok

        sell_cond = ((df["rsi2"] > 70) | (C < df["ma20"]) | market_off).fillna(False)

        df["score"] = (10 - df["rsi2"].fillna(10)) / 10.0 + (30 - df["mfi14"].fillna(30)) / 30.0
        df["score"] = pd.to_numeric(df["score"], errors="coerce").replace([np.inf, -np.inf], np.nan).fillna(0.0)

        next_open = df["open"].shift(-1)
        prev_close_safe = df["close"].replace(0, np.nan)
        next_open_chg_pct = (next_open / prev_close_safe - 1.0) * 100.0

        code = df["stock_code"].astype(str).str.upper().str.strip()
        code_no_suffix = code.str.split(".").str[0]
        is_bj = code.str.endswith(".BJ") | code_no_suffix.str.startswith("BJ")
        is_kc = code_no_suffix.str.startswith("688") | code_no_suffix.str.startswith("689")
        is_cy = code_no_suffix.str.startswith("300") | code_no_suffix.str.startswith("301")
        is_st = code_no_suffix.str.match(r"^\\*?ST")

        limit_pct = pd.Series(9.8, index=df.index)
        limit_pct = limit_pct.mask(is_kc | is_cy, 19.8)
        limit_pct = limit_pct.mask(is_bj, 29.8)
        limit_pct = limit_pct.mask(is_st & ~(is_kc | is_cy | is_bj), 4.9)
        next_up_limit_ok = (next_open_chg_pct < limit_pct).fillna(False)
        buy_cond = (buy_cond & next_up_limit_ok).fillna(False)

        buy_raw = buy_cond.to_numpy(dtype=bool)
        sell_raw = sell_cond.to_numpy(dtype=bool)
        n = len(df)

        min_hold = 2
        max_hold = 120

        buy_trade = np.zeros(n, dtype=bool)
        sell_trade = np.zeros(n, dtype=bool)

        in_trade = False
        buy_pos: int | None = None

        for i in range(n):
            if not in_trade:
                if buy_raw[i] and (i < n - (min_hold + 2)):
                    buy_trade[i] = True
                    in_trade = True
                    buy_pos = i
                continue

            if buy_pos is None:
                in_trade = False
                continue

            held = i - buy_pos
            if not ((i < n - 1) and (held >= min_hold)):
                continue

            force_last = i == (n - 2)
            time_exit = held >= max_hold

            if force_last or time_exit or sell_raw[i]:
                sell_trade[i] = True
                in_trade = False
                buy_pos = None

        df["BUY_SIGNAL"] = buy_trade
        df["SELL_SIGNAL"] = sell_trade
        df["direction"] = np.select(
            [df["SELL_SIGNAL"], df["BUY_SIGNAL"]],
            ["sell", "buy"],
            default="",
        )
        return df
