from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy

from strategies.strategy_utils import (
    align_timing_signal,
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
    validate_required_columns,
    validate_sort_spec_columns,
)

# ==========================================================
# Strategy template (TopN=6, portfolio=3x2)
# ==========================================================

_INDEX_CACHE: dict = {}
USE_INDEX_TIMING = False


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
        start_ts = pd.Timestamp(df["trade_date"].iloc[0]).normalize()
        end_ts = pd.Timestamp(df["trade_date"].iloc[-1]).normalize()
        start_date = start_ts.strftime("%Y%m%d")
        end_date = end_ts.strftime("%Y%m%d")

    key = (symbol_code, start_date, end_date, tuple(columns) if columns else None)
    if key in _INDEX_CACHE:
        return _INDEX_CACHE[key].copy()

    out = read_day_from_mysql(
        symbol_code,
        symbol_type="index",
        start_date=start_date,
        end_date=end_date,
        columns=columns,
    )
    _INDEX_CACHE[key] = out
    return out.copy()


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 6,
        "sort_spec": ["-score"],
        "append_stock_code_tiebreaker": True,
        "portfolio_num_j": 3,
        "portfolio_num_i": 2,
    }

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        df = normalize_columns(df.copy())
        df = parse_trade_date(df)
        df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

        validate_no_duplicate_dates(df)
        validate_required_columns(df)

        # ======================================================
        # 1) Indicators
        # ======================================================
        # <editable id="indicators">
        fast = 10
        slow = 30

        df["ma_fast"] = df["close"].rolling(fast, min_periods=fast).mean()
        df["ma_slow"] = df["close"].rolling(slow, min_periods=slow).mean()

        df["ma_gap"] = (df["ma_fast"] / df["ma_slow"] - 1.0)
        df["ret_5"] = df["close"].pct_change(5)
        df["vol_20"] = df["close"].pct_change().rolling(20, min_periods=20).std()
        # </editable>

        # ======================================================
        # 1.2) TopN features
        # ======================================================
        # <editable id="topn_features">
        score = (
            df["ma_gap"].clip(-0.5, 0.5)
            + 0.5 * df["ret_5"].clip(-0.5, 0.5)
            - 0.5 * df["vol_20"].clip(0, 0.2)
        )
        df["score"] = score.replace([np.inf, -np.inf], np.nan).fillna(-1e9)
        # </editable>

        # ======================================================
        # 1.5) Timing (disabled)
        # ======================================================
        # <editable id="timing">
        timing_ok = pd.Series(True, index=df.index)
        # </editable>

        # ======================================================
        # 2) Conditions
        # ======================================================
        # <editable id="conditions">
        golden_cross = (df["ma_fast"] > df["ma_slow"]) & (
            df["ma_fast"].shift(1) <= df["ma_slow"].shift(1)
        )
        dead_cross = (df["ma_fast"] < df["ma_slow"]) & (
            df["ma_fast"].shift(1) >= df["ma_slow"].shift(1)
        )

        buy_cond = golden_cross
        sell_cond = dead_cross

        buy_cond = buy_cond.fillna(False)
        sell_cond = sell_cond.fillna(False)
        # </editable>

        timing_ok = align_timing_signal(timing_ok, df)
        buy_cond = buy_cond & timing_ok

        validate_sort_spec_columns(df, self.STRATEGY_META["sort_spec"])

        # =================== Signal generation (fixed) ===================
        next_open = df["open"].shift(-1)
        prev_close = df["close"].replace(0, np.nan)
        next_open_chg_pct = (next_open / prev_close - 1.0) * 100.0

        code = df["stock_code"].astype(str).str.upper().str.strip()
        code_no_suffix = code.str.split(".").str[0]
        is_bj = code.str.endswith(".BJ") | code_no_suffix.str.startswith("BJ")
        is_kc = code_no_suffix.str.startswith(("688", "689"))
        is_cy = code_no_suffix.str.startswith(("300", "301"))
        is_st = code_no_suffix.str.match(r"^\*?ST")

        limit_pct = pd.Series(9.8, index=df.index)
        limit_pct = limit_pct.mask(is_kc | is_cy, 19.8)
        limit_pct = limit_pct.mask(is_bj, 29.8)
        limit_pct = limit_pct.mask(is_st & ~(is_kc | is_cy | is_bj), 4.9)

        df["next_up_limit_ok"] = next_open_chg_pct < limit_pct
        buy_cond = buy_cond & df["next_up_limit_ok"].fillna(False)

        df["BUY_SIGNAL"] = buy_cond.astype(bool)
        df["SELL_SIGNAL"] = sell_cond.astype(bool)

        buy_raw = df["BUY_SIGNAL"].to_numpy(bool)
        sell_raw = df["SELL_SIGNAL"].to_numpy(bool)

        buy_trade = np.zeros(len(df), dtype=bool)
        sell_trade = np.zeros(len(df), dtype=bool)

        in_trade = False
        buy_pos = None

        for i in range(len(df)):
            if not in_trade and buy_raw[i] and i < len(df) - 1:
                buy_trade[i] = True
                in_trade = True
                buy_pos = i
            elif in_trade and sell_raw[i] and i > buy_pos and i < len(df) - 1:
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
