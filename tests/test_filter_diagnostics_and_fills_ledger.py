from __future__ import annotations

import pandas as pd

from backtest.reporting.fills_ledger import build_fills_ledger_payload
from tests_support.run_result_factory import curve_result, ledger_execution, vectorized_execution


def test_fills_ledger_merges_broker_strategy_and_risk_fills() -> None:
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1"],
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["AAA.SZ"],
            "side": ["buy"],
            "qty": [100],
            "price": [10.0],
            "cash_delta": [-1000.0],
            "source": ["strategy"],
        }
    )
    risk_fills_df = pd.DataFrame(
        {
            "order_id": ["risk_1"],
            "trade_date": pd.to_datetime(["2024-01-03"]),
            "stock_code": ["AAA.SZ"],
            "side": ["sell"],
            "qty": [40],
            "price": [9.0],
            "cash_delta": [360.0],
            "source": ["risk"],
        }
    )
    result = curve_result(
        engine_id="broker",
        equity_curve=pd.DataFrame(),
        execution=ledger_execution(
            fills_df=fills_df,
            risk_fills_df=risk_fills_df,
        ),
    )

    payload = build_fills_ledger_payload(result)

    assert payload is not None
    assert payload["artifact_type"] == "fills_ledger"
    assert payload["meta"]["count"] == 2
    assert payload["meta"]["engine"] == "broker"
    assert payload["meta"]["side_counts"] == {"buy": 1, "sell": 1}
    assert payload["meta"]["source_counts"] == {"risk": 1, "strategy": 1}
    assert [row["order_id"] for row in payload["records"]] == ["order_1", "risk_1"]


def test_fills_ledger_projects_vectorized_buy_sell_rows() -> None:
    result = curve_result(
        execution=vectorized_execution(
            processed_frames={
                "df_1_1": pd.DataFrame(
                    {
                        "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                        "stock_code": ["AAA.SZ", "AAA.SZ"],
                        "buy_price": [10.0, None],
                        "sell_price": [None, 12.0],
                        "shares": [100, 0],
                    }
                )
            },
        ),
    )

    payload = build_fills_ledger_payload(result)

    assert payload is not None
    assert payload["meta"]["engine"] == "vectorized"
    assert payload["records"][0]["side"] == "buy"
    assert payload["records"][0]["qty"] == 100
    assert payload["records"][1]["side"] == "sell"
    assert payload["records"][1]["qty"] == 100
