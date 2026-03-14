from __future__ import annotations

import pandas as pd

from strategies.base import BaseStrategy
from strategies.builtin.common import finalize_signals, preprocess_ohlcv
from strategies.strategy_utils import validate_sort_spec_columns


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 1,
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
    }

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        df = preprocess_ohlcv(df)

        buy_cond = pd.Series(False, index=df.index)
        sell_cond = pd.Series(False, index=df.index)
        if len(df) > 0:
            buy_cond.iloc[0] = True
        if len(df) > 1:
            sell_cond.iloc[-1] = True

        df["score"] = 1.0

        df = finalize_signals(df, buy_cond, sell_cond)
        validate_sort_spec_columns(df, self.STRATEGY_META.get("sort_spec"))
        return df
