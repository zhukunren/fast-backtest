from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.allocation.allocator import _build_price_meta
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
    "dates",
    [
        ["2024-01-03", "2024-01-02"],
        ["2024-01-02", "2024-01-02"],
    ],
)
def test_build_price_meta_rejects_dates_that_break_searchsorted(dates: list[str]) -> None:
    with pytest.raises(DataValidationError, match="searchsorted"):
        _build_price_meta(
            "AAA.SZ",
            _price_df(dates),
            full_window_end_np=np.datetime64("2024-01-03", "ns"),
            cons_cfg=SimpleNamespace(limit_up_pct=0.1, limit_down_pct=0.1),
        )
