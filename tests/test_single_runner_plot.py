from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.single_runner import _plot_single_stock_outputs


def test_plot_single_stock_outputs_writes_candlestick_html(tmp_path):
    cfg = SimpleNamespace(
        paths=SimpleNamespace(signal_data=str(tmp_path / "signal_data")),
        backtest=SimpleNamespace(start_time="20240101", end_time="20240131"),
    )
    equity_curve = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "equity": [1.0, 1.02],
        }
    )
    price_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["000300.SH", "000300.SH"],
            "open": [10.0, 10.5],
            "high": [10.2, 10.7],
            "low": [9.8, 10.3],
            "close": [10.1, 10.6],
            "direction": ["buy", "sell"],
            "volume": [1000.0, 1000.0],
        }
    )
    trades_df = pd.DataFrame(
        {
            "买入日": [pd.Timestamp("2024-01-03")],
            "买入价": [10.5],
            "卖出日": [pd.Timestamp("2024-01-03")],
            "卖出价": [10.6],
        }
    )

    with patch("backtest.single_runner.show_plotly_figure", return_value="browser"):
        _plot_single_stock_outputs(
            cfg=cfg,
            stock_code="000300.SH",
            equity_curve=equity_curve,
            trades_df=trades_df,
            price_df=price_df,
            logger=None,
        )

    html_path = tmp_path / "single_plots" / "000300_SH_candlestick_signals.html"
    assert html_path.exists()
