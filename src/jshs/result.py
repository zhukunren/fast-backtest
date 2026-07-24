"""Backtest result object for the public API."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd


@dataclass(slots=True)
class BacktestResult:
    equity_curve: pd.DataFrame
    trades: pd.DataFrame
    positions: pd.DataFrame
    metrics: dict[str, float]

    def summary(self) -> dict[str, float]:
        return dict(self.metrics)

    def plot(self, *, ax: Any | None = None) -> Any:
        """Plot the equity curve with matplotlib, imported lazily."""

        try:
            import matplotlib.pyplot as plt
        except ImportError as exc:  # pragma: no cover - optional dependency branch
            raise ImportError("Install jshs[plot] to use BacktestResult.plot().") from exc
        if ax is None:
            _, ax = plt.subplots()
        ax.plot(self.equity_curve["trade_date"], self.equity_curve["equity"])
        ax.set_title("Equity Curve")
        ax.set_xlabel("Date")
        ax.set_ylabel("Equity")
        return ax
