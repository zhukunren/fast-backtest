from __future__ import annotations

import pandas as pd
import pytest

from core.artifact_schema import DAILY_HOLDINGS_SCHEMA_VERSION
from tests_support.run_result_factory import (
    assess_result,
    curve_result,
    ledger_execution,
    single_result,
    vectorized_execution,
)
from web.exporter import build_daily_holdings_payload


pytestmark = pytest.mark.integration


def _equity_curve() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "sum_net_value": [1.0],
            "daily_return": [0.0],
            "equity": [10_000.0],
            "cash": [9_000.0],
            "position_value": [1_000.0],
        }
    )


def _slot_frame(code: object = "SLOT.SZ") -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": [code],
            "stock_name": ["Slot Holding"],
            "direction": ["buy"],
            "buy_price": [10.0],
            "close": [10.0],
            "shares": [100],
            "equity": [1_000.0],
            "cash": [0.0],
            "position_value_abs": [1_000.0],
            "net_value": [1.0],
            "utilization_rate": [1.0],
            "effective_position_ratio": [1.0],
        }
    )


def _snapshot(code: str = "SNAP.SZ") -> tuple[dict[str, object], ...]:
    return (
        {
            "trade_date": "2024-01-02",
            "positions": [
                {
                    "stock_code": code,
                    "stock_name": "Snapshot Holding",
                    "qty": 100,
                    "close": 10.0,
                }
            ],
        },
    )


def _assert_stable_payload_contract(payload: object) -> dict[str, object]:
    assert isinstance(payload, dict)
    assert set(payload) == {
        "artifact_type",
        "schema_version",
        "dates",
        "holdings_by_date",
        "summary_by_date",
    }
    assert payload["artifact_type"] == "daily_holdings"
    assert payload["schema_version"] == DAILY_HOLDINGS_SCHEMA_VERSION
    assert payload["dates"] == ["2024-01-02"]
    return payload


def test_vectorized_execution_uses_slot_projection_and_stable_schema() -> None:
    curve = _equity_curve()
    result = curve_result(
        equity_curve=curve,
        execution=vectorized_execution(
            equity_curve=curve,
            processed_frames={"df_1_1_with_returns": _slot_frame()},
        ),
    )

    payload = _assert_stable_payload_contract(build_daily_holdings_payload(result))

    assert payload["holdings_by_date"]["2024-01-02"][0]["code"] == "SLOT.SZ"


def test_ledger_hybrid_prefers_valid_processed_frames_over_snapshots() -> None:
    curve = _equity_curve()
    result = curve_result(
        engine_id="slot_broker",
        equity_curve=curve,
        execution=ledger_execution(
            equity_curve=curve,
            processed_frames={"df_2_1_with_returns": _slot_frame("HYBRID.SZ")},
            daily_position_snapshots=_snapshot("IGNORED.SZ"),
        ),
    )

    payload = _assert_stable_payload_contract(build_daily_holdings_payload(result))
    rows = payload["holdings_by_date"]["2024-01-02"]

    assert [row["code"] for row in rows] == ["HYBRID.SZ"]
    assert rows[0]["slot"] == "2-1"


@pytest.mark.parametrize(
    "processed_frames",
    [
        {},
        {"df_1_1_with_returns": _slot_frame("")},
    ],
    ids=["no-slot-frames", "slot-frame-without-valid-code"],
)
def test_ledger_falls_back_to_snapshots_when_slot_projection_is_empty(
    processed_frames: dict[str, pd.DataFrame],
) -> None:
    curve = _equity_curve()
    result = curve_result(
        engine_id="broker",
        equity_curve=curve,
        execution=ledger_execution(
            equity_curve=curve,
            processed_frames=processed_frames,
            daily_position_snapshots=_snapshot(),
        ),
    )

    payload = _assert_stable_payload_contract(build_daily_holdings_payload(result))
    rows = payload["holdings_by_date"]["2024-01-02"]

    assert [row["code"] for row in rows] == ["SNAP.SZ"]
    assert rows[0]["slot"] == "组合"


def test_assess_vectorized_execution_keeps_slot_projection() -> None:
    result = assess_result(
        execution=vectorized_execution(
            processed_frames={"df_3_2_with_returns": _slot_frame("ASSESS.SZ")},
        )
    )

    payload = _assert_stable_payload_contract(build_daily_holdings_payload(result))
    rows = payload["holdings_by_date"]["2024-01-02"]

    assert [row["code"] for row in rows] == ["ASSESS.SZ"]
    assert rows[0]["slot"] == "3-2"


def test_assess_snapshot_only_execution_remains_unsupported() -> None:
    curve = _equity_curve()
    result = assess_result(
        engine_id="broker",
        execution=ledger_execution(
            equity_curve=curve,
            daily_position_snapshots=_snapshot(),
        ),
    )

    assert build_daily_holdings_payload(result) is None


def test_single_result_remains_unsupported() -> None:
    assert build_daily_holdings_payload(single_result(frame=_slot_frame())) is None


def test_fill_accounting_keeps_same_code_costs_isolated_by_slot() -> None:
    curve = _equity_curve()
    first_slot = _slot_frame("SHARED.SZ").assign(
        close=30.0,
        position_value_abs=3_000.0,
        equity=3_000.0,
    )
    second_slot = first_slot.copy()
    fills = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-02"]),
            "order_id": ["order_1", "order_2"],
            "slot_id": ["df_1_1", "df_2_1"],
            "stock_code": ["SHARED.SZ", "SHARED.SZ"],
            "side": ["buy", "buy"],
            "qty": [100, 100],
            "price": [10.0, 20.0],
            "cash_delta": [-1_000.0, -2_000.0],
            "total_cost": [0.0, 0.0],
        }
    )
    result = curve_result(
        engine_id="slot_broker",
        equity_curve=curve,
        execution=ledger_execution(
            equity_curve=curve,
            processed_frames={
                "df_1_1_with_returns": first_slot,
                "df_2_1_with_returns": second_slot,
            },
            fills_df=fills,
        ),
    )

    payload = _assert_stable_payload_contract(build_daily_holdings_payload(result))
    rows = payload["holdings_by_date"]["2024-01-02"]

    assert [(row["slot"], row["cost_price"]) for row in rows] == [
        ("1-1", 10.0),
        ("2-1", 20.0),
    ]
    assert [row["cost_value"] for row in rows] == [1_000.0, 2_000.0]


def test_risk_fill_is_not_double_counted_and_preserves_fee_adjusted_partial_cost() -> None:
    curve = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "sum_net_value": [1.0],
            "equity": [1_195.0],
            "cash": [595.0],
            "position_value": [600.0],
        }
    )
    buy = {
        "trade_date": pd.Timestamp("2024-01-02"),
        "order_id": "order_1",
        "stock_code": "RISK.SZ",
        "side": "buy",
        "qty": 100,
        "price": 10.0,
        "cash_delta": -1_005.0,
        "total_cost": 5.0,
        "source": "strategy",
    }
    risk_sell = {
        "trade_date": pd.Timestamp("2024-01-02"),
        "order_id": "risk_2",
        "stock_code": "RISK.SZ",
        "side": "sell",
        "qty": 50,
        "price": 12.0,
        "cash_delta": 595.0,
        "total_cost": 5.0,
        "source": "risk",
    }
    result = curve_result(
        engine_id="broker",
        equity_curve=curve,
        execution=ledger_execution(
            equity_curve=curve,
            fills_df=pd.DataFrame([buy, risk_sell]),
            risk_fills_df=pd.DataFrame([risk_sell]),
            daily_position_snapshots=(
                {
                    "trade_date": "2024-01-02",
                    "positions": [
                        {
                            "stock_code": "RISK.SZ",
                            "qty": 50,
                            "close": 12.0,
                        }
                    ],
                },
            ),
        ),
    )

    payload = _assert_stable_payload_contract(build_daily_holdings_payload(result))
    row = payload["holdings_by_date"]["2024-01-02"][0]

    assert row["shares"] == 50
    assert row["cost_price"] == 10.05
    assert row["cost_value"] == 502.5
    assert row["unrealized_pnl"] == 97.5
    assert row["unrealized_pnl_pct"] == 0.19403
    assert payload["summary_by_date"]["2024-01-02"]["realized_pnl"] == 92.5
