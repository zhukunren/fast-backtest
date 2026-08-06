from __future__ import annotations

import pandas as pd
import pytest

from backtest.panel_native import PricePanel
from core.constants import COL_STOCK_CODE, COL_TRADE_DATE, SIGNAL_COL_DIRECTION
from core.exceptions import DataValidationError


def _price_df(dates: list[str]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            COL_TRADE_DATE: dates,
            COL_STOCK_CODE: ["AAA.SZ"] * len(dates),
            "open": [10.0] * len(dates),
            "high": [10.5] * len(dates),
            "low": [9.5] * len(dates),
            "close": [10.2] * len(dates),
            SIGNAL_COL_DIRECTION: [""] * len(dates),
        }
    )


@pytest.mark.parametrize(
    ("dates", "message"),
    [
        (["2024-01-03", "2024-01-02"], "strictly increasing"),
        (["2024-01-02", "2024-01-02"], "duplicate stock_code\\+trade_date"),
    ],
)
def test_price_panel_rejects_dates_that_break_positional_lookup(
    dates: list[str],
    message: str,
) -> None:
    with pytest.raises(DataValidationError, match=message):
        PricePanel.from_frame(_price_df(dates))
