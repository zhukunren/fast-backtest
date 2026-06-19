"""Strategy base class for public examples and user code."""

from __future__ import annotations

import pandas as pd


class Strategy:
    """Base strategy contract.

    Subclasses implement :meth:`trade_function` and return the input rows plus
    boolean-compatible ``buy_signal`` and ``sell_signal`` columns. Signals are
    generated on day t and executed by :class:`jshs.Backtest` at day t+1 open.
    """

    buy_column = "buy_signal"
    sell_column = "sell_signal"
    score_column = "score"

    def trade_function(self, data: pd.DataFrame) -> pd.DataFrame:
        raise NotImplementedError("Strategy subclasses must implement trade_function()")
