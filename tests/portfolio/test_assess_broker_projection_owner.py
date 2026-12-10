from __future__ import annotations

import pandas as pd

from backtest.evaluation import assess
from backtest.evaluation import assess_broker_projection as owner


def test_assess_facade_exports_the_broker_projection_owner() -> None:
    assert assess.load_assess_broker_fills is owner.load_assess_broker_fills
    assert assess.build_assess_trades_from_broker_fills is owner.build_assess_trades_from_broker_fills
    assert assess.build_actual_trade_segments_from_broker is owner.build_actual_trade_segments_from_broker


def test_broker_projection_deduplicates_risk_source_before_combining() -> None:
    fills = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "side": ["buy", "sell"],
            "qty": [100, 100],
            "price": [10.0, 11.0],
            "source": ["strategy", "risk"],
        }
    )
    risk_fills = fills.iloc[[1]].assign(source="risk")

    combined = owner.load_assess_broker_fills(fills_df=fills, risk_fills_df=risk_fills)

    assert len(combined) == 2
    assert combined["source"].tolist() == ["strategy", "risk"]
