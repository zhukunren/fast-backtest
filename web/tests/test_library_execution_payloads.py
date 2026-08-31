from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests_support.run_result_factory import curve_result, ledger_execution, vectorized_execution
from web.exporter import build_trades_payload


def _vectorized_run_result(
    *,
    equity_curve: pd.DataFrame | None = None,
    processed_frames: dict[str, pd.DataFrame] | None = None,
    trade_segments_df: pd.DataFrame | None = None,
):
    execution = vectorized_execution(
        equity_curve=equity_curve,
        processed_frames=processed_frames,
        trade_segments_df=trade_segments_df,
    )
    return curve_result(equity_curve=equity_curve, execution=execution)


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

def test_build_trades_payload_includes_execution_and_risk_rows_for_broker():
    equity_curve = pd.DataFrame({
            "trade_date": ["2024-01-02", "2024-01-03", "2024-01-04"],
            "sum_net_value": [1.0, 0.98, 1.01],
            "final_position_ratio": [1.0, 0.8, 1.0],
            "risk_state": ["normal", "warning", "normal"],
            "dd_state": ["normal", "warning", "normal"],
        })
    fills_df = pd.DataFrame([
                {
                    "order_id": "O1",
                    "trade_date": "2024-01-02",
                    "stock_code": "300001.SZ",
                    "side": "buy",
                    "qty": 100,
                    "price": 10.12,
                    "commission": 5.0,
                    "stamp_tax": 0.0,
                    "slippage_cost": 0.32,
                    "total_cost": 5.32,
                    "cash_delta": -1017.32,
                    "note": "",
                },
                {
                    "order_id": "O2",
                    "trade_date": "2024-01-04",
                    "stock_code": "300001.SZ",
                    "side": "sell",
                    "qty": 100,
                    "price": 10.55,
                    "commission": 5.0,
                    "stamp_tax": 1.06,
                    "slippage_cost": 0.28,
                    "total_cost": 6.34,
                    "cash_delta": 1048.66,
                    "note": "止盈卖出",
                },
                {
                    "order_id": "risk_1",
                    "trade_date": "2024-01-03",
                    "stock_code": "300001.SZ",
                    "side": "sell",
                    "qty": 20,
                    "price": 9.8,
                    "commission": 5.0,
                    "stamp_tax": 0.196,
                    "slippage_cost": 0.04,
                    "total_cost": 5.196,
                    "cash_delta": 190.804,
                    "note": "回撤风控触发；风控调仓 组合仓位 1.0000 -> 0.8000；回撤风控 WARNING",
                    "source": "risk",
                    "before_ratio": 1.0,
                    "after_ratio": 0.8,
                    "risk_reason": "回撤风控触发",
                    "risk_state": "NORMAL",
                    "dd_state": "WARNING",
                },
            ])
    trade_segments_df = pd.DataFrame({
                "股票代码": ["300001.SZ"],
                "买入日期": ["20240102"],
                "卖出日期": ["20240104"],
            })
    run_result = _ledger_run_result(
        equity_curve=equity_curve,
        fills_df=fills_df,
        trade_segments_df=trade_segments_df,
    )

    payload = build_trades_payload(run_result)

    assert payload is not None
    assert payload["columns"] == ["股票代码", "买入日期", "卖出日期"]
    assert payload["execution_columns"][0] == "日期"
    assert "手续费+印花税" in payload["execution_columns"]
    assert "风控原因" in payload["execution_columns"]
    assert payload["execution_meta"] == {"count": 3, "fill_count": 2, "risk_count": 1}
    assert [row["方向"] for row in payload["execution_records"]] == ["卖出", "卖出", "买入"]
    assert payload["execution_records"][0]["股数"] == 100
    assert payload["execution_records"][0]["手续费"] == 5.0
    assert payload["execution_records"][0]["滑点"] == 0.28
    assert payload["execution_records"][1]["来源"] == "风控"
    assert payload["execution_records"][1]["原仓位"] == 1.0
    assert payload["execution_records"][1]["目标仓位"] == 0.8
    assert payload["execution_records"][1]["风控原因"] == "回撤风控触发"
    assert payload["execution_records"][1]["回撤风控"] == "WARNING"
    assert "组合仓位 1.0000 -> 0.8000" in payload["execution_records"][1]["备注"]


def test_build_trades_payload_builds_vectorized_execution_rows():
    run_result = _vectorized_run_result(
        processed_frames={
                "df_2_1_with_returns": pd.DataFrame({
                    "trade_date": ["2024-01-02", "2024-01-03", "2024-01-04"],
                    "stock_code": ["300001.SZ", "300001.SZ", "300001.SZ"],
                    "shares": [0, 100, 0],
                    "buy_price": [None, 10.0, None],
                    "sell_price": [None, None, 10.8],
                    "commission": [0.0, 5.0, 5.4],
                    "stamp_tax": [0.0, 0.0, 1.08],
                    "slippage_cost": [0.0, 0.2, 0.3],
                    "total_cost": [0.0, 5.2, 6.78],
                })
            },
    )

    payload = build_trades_payload(run_result)

    assert payload is not None
    assert payload["execution_meta"] == {"count": 2, "fill_count": 2, "risk_count": 0}
    assert [row["方向"] for row in payload["execution_records"]] == ["卖出", "买入"]
    assert payload["execution_records"][0]["组合"] == "2-1"
    assert payload["execution_records"][0]["股数"] == 100
    assert payload["execution_records"][0]["成交价"] == 10.8
    assert payload["execution_records"][0]["手续费+印花税"] == 6.78
    assert payload["execution_records"][1]["股数"] == 100
    assert payload["execution_records"][1]["手续费"] == 5.0


def test_build_trades_payload_builds_vectorized_execution_rows_without_shares():
    run_result = _vectorized_run_result(
        processed_frames={
                "df_1_1_with_returns": pd.DataFrame({
                    "trade_date": ["2024-01-02", "2024-01-03", "2024-01-04"],
                    "stock_code": ["300001.SZ", "300001.SZ", "300001.SZ"],
                    "buy_price": [None, 10.0, None],
                    "sell_price": [None, None, 10.8],
                })
            },
    )

    payload = build_trades_payload(run_result)

    assert payload is not None
    assert payload["execution_meta"] == {"count": 2, "fill_count": 2, "risk_count": 0}
    assert [row["方向"] for row in payload["execution_records"]] == ["卖出", "买入"]
    assert payload["execution_records"][0]["股数"] is None
    assert payload["execution_records"][0]["成交价"] == 10.8
    assert "处理后持仓帧未提供股数与费用明细" in payload["execution_records"][0]["备注"]


def test_build_trades_payload_uses_per_stock_risk_fills_when_present():
    fills_df = pd.DataFrame([
        {
            "order_id": "order_1",
            "trade_date": "2024-01-02",
            "stock_code": "300001.SZ",
            "side": "buy",
            "qty": 100,
            "price": 10.0,
            "commission": 5.0,
            "stamp_tax": 0.0,
            "slippage_cost": 0.2,
            "total_cost": 5.0,
            "cash_delta": -1005.0,
            "note": "",
            "source": "strategy",
        }
    ])
    risk_fills_df = pd.DataFrame([
        {
            "order_id": "risk_1",
            "trade_date": "2024-01-03",
            "stock_code": "300001.SZ",
            "side": "sell",
            "qty": 20,
            "price": 9.8,
            "commission": 5.0,
            "stamp_tax": 0.196,
            "slippage_cost": 0.04,
            "total_cost": 5.196,
            "cash_delta": 190.804,
            "note": "回撤风控触发；风控调仓 组合仓位 1.0000 -> 0.8000",
            "source": "risk",
            "before_ratio": 1.0,
            "after_ratio": 0.8,
            "risk_reason": "回撤风控触发",
            "risk_state": "NORMAL",
            "dd_state": "WARNING",
        }
    ])

    equity_curve = pd.DataFrame({
            "trade_date": ["2024-01-02", "2024-01-03"],
            "sum_net_value": [1.0, 0.99],
            "final_position_ratio": [1.0, 0.8],
            "effective_position_ratio": [1.0, 0.8],
            "utilization_rate_raw": [1.0, 1.0],
            "risk_state": ["normal", "warning"],
            "dd_state": ["normal", "warning"],
        })
    run_result = _ledger_run_result(
        equity_curve=equity_curve,
        fills_df=fills_df,
        risk_fills_df=risk_fills_df,
    )

    payload = build_trades_payload(run_result)

    assert payload is not None
    assert payload["execution_meta"] == {"count": 2, "fill_count": 1, "risk_count": 1}
    assert [row["来源"] for row in payload["execution_records"]] == ["风控", "策略"]
    assert payload["execution_records"][0]["股数"] == 20
    assert payload["execution_records"][0]["风控原因"] == "回撤风控触发"
    assert payload["execution_records"][0]["原仓位"] == 1.0
    assert payload["execution_records"][0]["目标仓位"] == 0.8
    assert "组合仓位 1.0000 -> 0.8000" in payload["execution_records"][0]["备注"]


def test_build_trades_payload_uses_slot_labels_for_broker_execution_rows():
    fills_df = pd.DataFrame([
        {
            "order_id": "order_1",
            "slot_id": "df_2_1",
            "trade_date": "2024-01-03",
            "stock_code": "300001.SZ",
            "side": "buy",
            "qty": 100,
            "price": 10.0,
            "commission": 5.0,
            "stamp_tax": 0.0,
            "slippage_cost": 0.2,
            "total_cost": 5.2,
            "cash_delta": -1005.2,
            "source": "strategy",
        }
    ])
    run_result = _ledger_run_result(fills_df=fills_df)

    payload = build_trades_payload(run_result)

    assert payload is not None
    assert payload["execution_records"][0]["组合"] == "2-1"


def test_build_trades_payload_sorts_broker_execution_rows_by_numeric_order_suffix():
    fills_df = pd.DataFrame([
                {
                    "order_id": "order_10",
                    "trade_date": "2024-01-03",
                    "stock_code": "300010.SZ",
                    "side": "buy",
                    "qty": 100,
                    "price": 10.0,
                    "note": "later",
                    "source": "strategy",
                },
                {
                    "order_id": "order_2",
                    "trade_date": "2024-01-03",
                    "stock_code": "300002.SZ",
                    "side": "buy",
                    "qty": 100,
                    "price": 9.5,
                    "note": "earlier",
                    "source": "strategy",
                },
            ])
    run_result = _ledger_run_result(fills_df=fills_df)

    payload = build_trades_payload(run_result)

    assert payload is not None
    assert [row["股票代码"] for row in payload["execution_records"]] == ["300002.SZ", "300010.SZ"]
    assert [row["备注"] for row in payload["execution_records"]] == ["earlier", "later"]
