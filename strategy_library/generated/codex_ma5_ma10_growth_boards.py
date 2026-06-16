from __future__ import annotations

import pandas as pd

from strategies.base import BaseStrategy
from strategy_library.builtin.common import finalize_signals, preprocess_ohlcv
from strategies.validation import validate_sort_spec_columns


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 10,
        "sort_spec": ["-score"],
        "portfolio_num_j": 5,
        "portfolio_num_i": 2,
        "use_index_timing": False,
        "use_board_timing": False,
        "board_index_codes": [],
        "require_board_member": False,
    }

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        df = preprocess_ohlcv(df.copy())
        df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

        close = pd.to_numeric(df["close"], errors="raise")
        ma5 = close.rolling(5, min_periods=5).mean()
        ma10 = close.rolling(10, min_periods=10).mean()

        df["ma5"] = ma5.astype(float)
        df["ma10"] = ma10.astype(float)

        buy_cond = ma5 > ma10
        sell_cond = ma5 < ma10

        # Use the moving-average spread as a stable TopN ranking feature.
        score = (ma5 / ma10 - 1.0).replace([float("inf"), float("-inf")], pd.NA)
        df["score"] = pd.to_numeric(score, errors="coerce").fillna(-1e9).astype(float)

        df = finalize_signals(df, buy_cond, sell_cond)
        validate_sort_spec_columns(df, self.STRATEGY_META.get("sort_spec"))
        return df
