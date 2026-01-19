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
# Strategy template (TopN=8, portfolio=4x2)
# - Edit only <editable> blocks; keep trade_function deterministic and side-effect free
# - Avoid network/file I/O inside trade_function (except optional index timing below)
# - Keep dependencies minimal (numpy/pandas + project modules)
# ==========================================================


_INDEX_CACHE: dict = {}
# Set True when using the index timing block below.
USE_INDEX_TIMING = False


def _read_index_cached(
    symbol_code: str,
    df: pd.DataFrame,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    """
    Cached index loader to avoid repeated DB hits.
    """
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



class Strategy(BaseStrategy):
    # ==========================================================
    # AI strategy metadata (AI may edit)
    # Purpose:
    # - TopN ranking: paper_signal_data.py sorts BUY signals by sort_spec and selects top_n
    # - Portfolio slots: paper_trading_data.py builds df_1_1, df_1_2, ... (num_j * num_i)
    # Constraints:
    # - sort_spec columns must exist in the returned df and be numeric
    # - sort_spec supports:
    #   1) "-a, b" (comma-separated string)
    #   2) ["-a", "b"] (list)
    #   3) [("a", False), ("b", True)] (list of tuples; False=desc)
    # ==========================================================
    STRATEGY_META = {
        "top_n": 8,
        "sort_spec": ["-score"],
        "append_stock_code_tiebreaker": True,
        "portfolio_num_j": 4,
        "portfolio_num_i": 2,
    }

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        AI strategy template for trade_function(df).

        - Do not use future data.
        - AI may only edit:
          1) indicators block
          1.2) topn_features block (compute STRATEGY_META["sort_spec"] columns)
          1.5) timing block (optional; index timing)
          2) conditions block (define buy_cond / sell_cond; optional score)
        - Do NOT edit the signal generation block: signals on close (t),
          executed at next open (t+1).
        """
        # ==========================================================
        # 0) Preprocess (do not add strategy logic here)
        # ==========================================================
        df = df.copy()
        df = normalize_columns(df)
        df = parse_trade_date(df)
        df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)

        validate_no_duplicate_dates(df)
        validate_required_columns(df)

        # ==========================================================
        # 0.5) Optional index data interface
        # ==========================================================
        def read_index_from_mysql(
            symbol_code: str,
            *,
            start_date: str | None = None,
            end_date: str | None = None,
            columns: list[str] | None = None,
        ) -> pd.DataFrame:
            return _read_index_cached(symbol_code, df, start_date=start_date, end_date=end_date, columns=columns)

        # ==========================================================
        # 1) Indicators (editable)
        # ==========================================================
        # <editable id="indicators">
        # Example: trend + momentum + volatility (no future data)
        df["ma_fast"] = df["close"].rolling(10, min_periods=10).mean()
        df["ma_mid"] = df["close"].rolling(20, min_periods=20).mean()
        df["ma_slow"] = df["close"].rolling(60, min_periods=60).mean()

        df["ret_1"] = df["close"].pct_change(1)
        df["mom_20"] = df["close"].pct_change(20)

        df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()

        df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
        df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
        df["vol_ratio"] = df["vol_ratio"].replace([np.inf, -np.inf], np.nan)
        # </editable>

        # ==========================================================
        # 1.2) TopN ranking features (editable)
        # ==========================================================
        # <editable id="topn_features">
        # Example: score = trend + momentum + volume - volatility penalty
        trend = (df["ma_fast"] / df["ma_mid"] - 1.0) + (df["ma_mid"] / df["ma_slow"] - 1.0)
        mom = df["mom_20"].clip(lower=-0.5, upper=0.8)
        vol_boost = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=2.0)
        vol_penalty = df["vol_20"].clip(lower=0.0, upper=0.15)
        raw_score = 1.0 * trend + 1.5 * mom + 0.5 * vol_boost - 1.0 * vol_penalty
        df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
        # </editable>

        # ==========================================================
        # 1.5) Timing filter (editable, optional)
        # ==========================================================
        # <editable id="timing">
        # Example: allow buys only when index is above its 60-day MA.
        # Set USE_INDEX_TIMING = True to enable; keep False to bypass.
        timing_ok = pd.Series(True, index=df.index)
        if USE_INDEX_TIMING:
            idx = read_index_from_mysql("000300.SH", columns=["trade_date", "close"])
            idx = idx.copy()
            idx["trade_date"] = pd.to_datetime(idx["trade_date"], errors="raise").dt.normalize()
            idx = idx.sort_values("trade_date", kind="mergesort")

            idx["idx_ma_60"] = idx["close"].rolling(60, min_periods=60).mean()
            idx_signal = idx["close"] > idx["idx_ma_60"]

            idx_map = pd.Series(idx_signal.to_numpy(dtype=bool), index=idx["trade_date"])
            timing_ok = pd.Series(df["trade_date"].map(idx_map), index=df.index).fillna(False).astype(bool)
        # </editable>

        # ==========================================================
        # 2) Conditions (editable)
        # ==========================================================
        # <editable id="conditions">
        # Example: trend turn + positive momentum + volume confirmation
        trend_up = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"])
        trend_turn = (df["ma_fast"] > df["ma_mid"]) & (df["ma_fast"].shift(1) <= df["ma_mid"].shift(1))

        mom_ok = df["mom_20"] > 0
        vol_ok = df["vol_ratio"] > 1.0

        buy_cond = trend_up & trend_turn & mom_ok & vol_ok

        trend_break = (df["ma_fast"] < df["ma_mid"]) & (df["ma_fast"].shift(1) >= df["ma_mid"].shift(1))
        mom_down = df["mom_20"] < -0.05

        sell_cond = trend_break | mom_down

        buy_cond = buy_cond.fillna(False)
        sell_cond = sell_cond.fillna(False)
        # </editable>

        timing_ok = align_timing_signal(timing_ok, df)
        buy_cond = buy_cond & timing_ok
        # Ensure sort_spec columns exist before signal generation.
        validate_sort_spec_columns(df, self.STRATEGY_META.get("sort_spec"))

        # ==========================================================
        # 3) Signal generation (do not edit)
        # - Signals are generated on close (t), executed at next open (t+1)
        # ==========================================================
        next_open = df["open"].shift(-1)
        prev_close = df["close"].replace(0, np.nan)
        next_open_chg_pct = (next_open / prev_close - 1.0) * 100.0

        code = df["stock_code"].astype(str).str.upper().str.strip()
        code_no_suffix = code.str.split(".").str[0]
        is_bj = code.str.endswith(".BJ") | code_no_suffix.str.startswith("BJ")
        is_kc = code_no_suffix.str.startswith("688") | code_no_suffix.str.startswith("689")
        is_cy = code_no_suffix.str.startswith("300") | code_no_suffix.str.startswith("301")
        is_st = code_no_suffix.str.match(r"^\*?ST")

        limit_pct = pd.Series(9.8, index=df.index)
        limit_pct = limit_pct.mask(is_kc | is_cy, 19.8)
        limit_pct = limit_pct.mask(is_bj, 29.8)
        limit_pct = limit_pct.mask(is_st & ~(is_kc | is_cy | is_bj), 4.9)
        df["next_up_limit_ok"] = next_open_chg_pct < limit_pct
        buy_cond = buy_cond & df["next_up_limit_ok"].fillna(False)

        df["BUY_SIGNAL"] = buy_cond.astype(bool)
        df["SELL_SIGNAL"] = sell_cond.astype(bool)

        df["BUY_SIGNAL_RAW"] = df["BUY_SIGNAL"].copy()
        df["SELL_SIGNAL_RAW"] = df["SELL_SIGNAL"].copy()

        buy_raw = df["BUY_SIGNAL_RAW"].fillna(False).to_numpy(dtype=bool)
        sell_raw = df["SELL_SIGNAL_RAW"].fillna(False).to_numpy(dtype=bool)
        n = len(df)

        buy_trade = np.zeros(n, dtype=bool)
        sell_trade = np.zeros(n, dtype=bool)

        in_trade = False
        buy_pos = None

        for i in range(n):
            if not in_trade:
                if buy_raw[i] and i < n - 1:
                    buy_trade[i] = True
                    in_trade = True
                    buy_pos = i
                continue

            if buy_pos is None:
                in_trade = False
                continue

            if sell_raw[i] and (i < n - 1) and (i > buy_pos):
                sell_trade[i] = True
                in_trade = False
                buy_pos = None
                continue

        df["BUY_SIGNAL"] = buy_trade
        df["SELL_SIGNAL"] = sell_trade

        df["direction"] = np.select(
            [df["SELL_SIGNAL"], df["BUY_SIGNAL"]],
            ["sell", "buy"],
            default="",
        )

        return df
