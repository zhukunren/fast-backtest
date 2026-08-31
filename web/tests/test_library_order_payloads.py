from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests_support.run_result_factory import curve_result, ledger_execution
from web.exporter import build_trades_payload


def _ledger_run_result(
    *,
    equity_curve: pd.DataFrame | None = None,
    fills_df: pd.DataFrame | None = None,
    risk_fills_df: pd.DataFrame | None = None,
    orders_df: pd.DataFrame | None = None,
    risk_orders_df: pd.DataFrame | None = None,
    trade_segments_df: pd.DataFrame | None = None,
):
    execution = ledger_execution(
        equity_curve=equity_curve,
        fills_df=fills_df,
        risk_fills_df=risk_fills_df,
        orders_df=orders_df,
        risk_orders_df=risk_orders_df,
        trade_segments_df=trade_segments_df,
    )
    return curve_result(equity_curve=equity_curve, engine_id="broker", execution=execution)

def test_build_trades_payload_exports_order_records_for_ledger_engines():
    orders_df = pd.DataFrame(
                [
                    {
                        "order_id": "order_3",
                        "slot_id": "df_2_1",
                        "trade_date": "2024-01-03",
                        "stock_code": "300003.SZ",
                        "side": "buy",
                        "qty": 100,
                        "filled_qty": 0,
                        "price": 10.0,
                        "status": "rejected",
                        "reason": "insufficient_cash",
                        "source": "strategy",
                        "exec_price_type": "open",
                        "note": "",
                    },
                    {
                        "order_id": "order_2",
                        "slot_id": "df_2_1",
                        "trade_date": "2024-01-03",
                        "stock_code": "300002.SZ",
                        "side": "buy",
                        "qty": 100,
                        "filled_qty": 0,
                        "price": 9.9,
                        "status": "skipped",
                        "reason": "limit_locked",
                        "source": "strategy",
                        "exec_price_type": "open",
                        "note": "",
                    },
                    {
                        "order_id": "order_1",
                        "slot_id": "df_2_1",
                        "trade_date": "2024-01-02",
                        "stock_code": "300001.SZ",
                        "side": "buy",
                        "qty": 100,
                        "filled_qty": 100,
                        "price": 9.8,
                        "status": "filled",
                        "reason": "",
                        "source": "strategy",
                        "exec_price_type": "open",
                        "note": "filled",
                    },
                ]
            )
    run_result = _ledger_run_result(orders_df=orders_df)

    payload = build_trades_payload(run_result)

    assert payload is not None
    assert payload["order_columns"][0] == "日期"
    assert payload["order_meta"] == {
        "count": 3,
        "filled_count": 1,
        "rejected_count": 1,
        "skipped_count": 1,
        "cancelled_count": 0,
        "risk_count": 0,
    }
    assert [row["状态"] for row in payload["order_records"]] == ["已拒绝", "已跳过", "已成交"]
    assert [row["组合"] for row in payload["order_records"]] == ["2-1", "2-1", "2-1"]
    assert payload["order_records"][0]["原因"] == "insufficient_cash"
    assert payload["order_records"][0]["成交股数"] == 0
    assert payload["order_records"][2]["成交股数"] == 100


def test_build_trades_payload_sorts_order_records_by_numeric_suffix_across_sources():
    orders_df = pd.DataFrame(
        [
            {
                "order_id": "order_10",
                "slot_id": "df_1_1",
                "trade_date": "2024-01-03",
                "stock_code": "300010.SZ",
                "side": "buy",
                "qty": 100,
                "filled_qty": 100,
                "price": 10.0,
                "status": "filled",
                "reason": "",
                "source": "strategy",
                "exec_price_type": "open",
                "note": "later",
            },
            {
                "order_id": "order_2",
                "slot_id": "df_1_1",
                "trade_date": "2024-01-03",
                "stock_code": "300002.SZ",
                "side": "buy",
                "qty": 100,
                "filled_qty": 100,
                "price": 9.5,
                "status": "filled",
                "reason": "",
                "source": "strategy",
                "exec_price_type": "open",
                "note": "earlier",
            },
        ]
    )
    risk_orders_df = pd.DataFrame(
        [
            {
                "order_id": "risk_11",
                "slot_id": "df_1_1",
                "trade_date": "2024-01-03",
                "stock_code": "300011.SZ",
                "side": "sell",
                "qty": 50,
                "filled_qty": 50,
                "price": 10.8,
                "status": "filled",
                "reason": "回撤风控触发",
                "source": "risk",
                "exec_price_type": "close",
                "note": "risk",
            }
        ]
    )
    run_result = _ledger_run_result(orders_df=orders_df, risk_orders_df=risk_orders_df)

    payload = build_trades_payload(run_result)

    assert payload is not None
    assert [row["订单号"] for row in payload["order_records"]] == ["risk_11", "order_10", "order_2"]
    assert [row["来源"] for row in payload["order_records"]] == ["风控", "策略", "策略"]
    assert [row["组合"] for row in payload["order_records"]] == ["1-1", "1-1", "1-1"]


def test_build_trades_payload_merges_risk_orders_into_order_records():
    orders_df = pd.DataFrame(
        [
            {
                "order_id": "order_1",
                "slot_id": "df_1_1",
                "trade_date": "2024-01-02",
                "stock_code": "300001.SZ",
                "side": "buy",
                "qty": 100,
                "filled_qty": 100,
                "price": 10.0,
                "status": "filled",
                "reason": "",
                "source": "strategy",
                "exec_price_type": "open",
                "note": "",
            }
        ]
    )
    risk_orders_df = pd.DataFrame(
        [
            {
                "order_id": "risk_1",
                "slot_id": "df_1_1",
                "trade_date": "2024-01-03",
                "stock_code": "300001.SZ",
                "side": "sell",
                "qty": 20,
                "filled_qty": 20,
                "price": 9.8,
                "status": "filled",
                "reason": "回撤风控触发",
                "source": "risk",
                "exec_price_type": "close",
                "note": "回撤风控触发；风控调仓 槽位仓位 1.0000 -> 0.8000",
            }
        ]
    )
    run_result = _ledger_run_result(orders_df=orders_df, risk_orders_df=risk_orders_df)

    payload = build_trades_payload(run_result)

    assert payload is not None
    assert payload["order_meta"] == {
        "count": 2,
        "filled_count": 2,
        "rejected_count": 0,
        "skipped_count": 0,
        "cancelled_count": 0,
        "risk_count": 1,
    }
    assert [row["来源"] for row in payload["order_records"]] == ["风控", "策略"]
    assert payload["order_records"][0]["订单号"] == "risk_1"
    assert payload["order_records"][0]["原因"] == "回撤风控触发"
