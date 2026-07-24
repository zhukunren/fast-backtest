from __future__ import annotations

import pandas as pd
import pytest

from backtest.reporting.capacity import build_capacity_diagnostics


pytestmark = pytest.mark.unit


def test_build_capacity_diagnostics_estimates_participation_and_impact() -> None:
    fills_df = pd.DataFrame(
        {
            "trade_date": ["2024-01-03", "2024-01-04"],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "side": ["buy", "sell"],
            "qty": [1000, 500],
            "price": [10.0, 12.0],
            "cash_delta": [-10000.0, 6000.0],
        }
    )
    processed_dfs = {
        "df_1_1": pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ"],
                "volume": [100000.0, 50000.0],
                "close": [10.0, 12.0],
                "shares": [1000, 500],
                "equity": [100000.0, 105000.0],
            }
        )
    }

    payload = build_capacity_diagnostics(fills_df=fills_df, processed_dfs=processed_dfs)

    assert payload["fill_count"] == 2
    assert payload["known_liquidity_fill_count"] == 2
    assert payload["p95_participation_rate"] == pytest.approx(0.01)
    assert payload["impact_cost_bps_estimate"] > 0
    assert payload["capacity_scale"]["scale_to_0200bp_adv"] == pytest.approx(2.0)
    assert payload["exposure"]["max_single_name_weight"] > 0
