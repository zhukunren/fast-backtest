"""
Strategy adapter implementations.
"""
from __future__ import annotations

from typing import Any, Callable

import pandas as pd

from .base import BaseStrategy


class FunctionStrategyAdapter(BaseStrategy):
    """
    Adapter for function-style strategy modules:
    - trade_function(df)
    - STRATEGY_META = {...}
    """

    def __init__(
        self,
        *,
        trade_func: Callable[[pd.DataFrame], pd.DataFrame],
        strategy_meta: dict[str, Any],
        build_time_ok: Callable[..., Any] | None = None,
        build_board_time_ok: Callable[..., Any] | None = None,
    ) -> None:
        self._trade_func = trade_func
        self._strategy_meta = dict(strategy_meta)
        if callable(build_time_ok):
            self.build_time_ok = build_time_ok  # type: ignore[attr-defined]
        if callable(build_board_time_ok):
            self.build_board_time_ok = build_board_time_ok  # type: ignore[attr-defined]

    @property
    def STRATEGY_META(self) -> dict[str, Any]:
        return self._strategy_meta

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        return self._trade_func(df)
