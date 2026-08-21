from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import sys

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.broker.risk_fills import build_synthetic_risk_fill_result
from backtest.broker.runner import _snapshot_positions
from core.exceptions import DataValidationError
from trading.market_rules import limit_price


pytestmark = pytest.mark.integration


def _risk_frame(
    dates: pd.DatetimeIndex,
    *,
    raw_ratios: list[float],
    effective_ratios: list[float],
    risk_states: list[str],
) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": dates,
            "utilization_rate_raw": raw_ratios,
            "effective_position_ratio": effective_ratios,
            "risk_state": risk_states,
            "dd_state": ["NORMAL"] * len(dates),
        }
    )


def _strategy_fill(
    order_id: str,
    trade_date: pd.Timestamp,
    stock_code: str,
    side: str,
    qty: int,
    price: float,
    cash_delta: float,
) -> dict[str, object]:
    return {
        "order_id": order_id,
        "trade_date": trade_date,
        "stock_code": stock_code,
        "side": side,
        "qty": qty,
        "price": price,
        "cash_delta": cash_delta,
        "source": "strategy",
    }


def _position_snapshot(
    trade_date: pd.Timestamp,
    stock_code: str | None = None,
    *,
    qty: int = 0,
    close: float = 0.0,
) -> dict[str, object]:
    positions = (
        [{"stock_code": stock_code, "qty": qty, "close": close}]
        if stock_code is not None
        else []
    )
    return {"trade_date": str(trade_date.date()), "positions": positions}


def test_shadow_ledger_recomputes_minimum_commission_after_risk_reduction():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    cost_cfg = SimpleNamespace(
        enable=True,
        commission_rate=0.0,
        min_commission=5.0,
        stamp_duty_rate=0.0,
        slippage_bps=0.0,
        include_buy_commission=False,
        include_sell_commission=True,
    )
    result = build_synthetic_risk_fill_result(
        df_out=_risk_frame(
            dates,
            raw_ratios=[1.0, 0.0],
            effective_ratios=[0.5, 0.0],
            risk_states=["REDUCE_50", "REDUCE_50"],
        ),
        fills_df=pd.DataFrame(
            [
                _strategy_fill("order_1", dates[0], "AAA.SZ", "buy", 100, 10.0, -1000.0),
                _strategy_fill("order_2", dates[1], "AAA.SZ", "sell", 100, 10.0, 995.0),
            ]
        ),
        daily_position_snapshots=[
            _position_snapshot(dates[0], "AAA.SZ", qty=100, close=10.0),
            _position_snapshot(dates[1]),
        ],
        initial_cash=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=cost_cfg,
    )

    accounting = result.daily_accounting_df
    assert result.fills_df["side"].tolist() == ["sell"]
    assert accounting["cash"].tolist() == pytest.approx([495.0, 990.0])
    assert accounting["position_value"].tolist() == pytest.approx([500.0, 0.0])
    assert accounting["equity"].tolist() == pytest.approx([995.0, 990.0])


@pytest.mark.parametrize("cash_delta", [float("nan"), float("inf"), -float("inf")])
def test_shadow_ledger_rejects_non_finite_strategy_cash_delta(cash_delta: float):
    dates = pd.to_datetime(["2024-01-02"])
    with pytest.raises(DataValidationError, match="cash_delta"):
        build_synthetic_risk_fill_result(
            df_out=_risk_frame(
                dates,
                raw_ratios=[1.0],
                effective_ratios=[1.0],
                risk_states=["NORMAL"],
            ),
            fills_df=pd.DataFrame(
                [_strategy_fill("order_1", dates[0], "AAA.SZ", "buy", 100, 10.0, cash_delta)]
            ),
            daily_position_snapshots=[
                _position_snapshot(dates[0], "AAA.SZ", qty=100, close=10.0),
            ],
            initial_cash=1000.0,
            lot_size=1,
            allow_partial_fill=True,
            cost_cfg=None,
        )


def test_shadow_ledger_honors_disabled_transaction_costs():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    disabled_cost_cfg = SimpleNamespace(
        enable=False,
        commission_rate=0.01,
        min_commission=5.0,
        stamp_duty_rate=0.01,
        slippage_bps=100.0,
        include_buy_commission=True,
        include_sell_commission=True,
    )
    result = build_synthetic_risk_fill_result(
        df_out=_risk_frame(
            dates,
            raw_ratios=[1.0, 0.0],
            effective_ratios=[0.5, 0.0],
            risk_states=["REDUCE_50", "REDUCE_50"],
        ),
        fills_df=pd.DataFrame(
            [
                _strategy_fill("order_1", dates[0], "AAA.SZ", "buy", 100, 10.0, -1000.0),
                _strategy_fill("order_2", dates[1], "AAA.SZ", "sell", 100, 10.0, 1000.0),
            ]
        ),
        daily_position_snapshots=[
            _position_snapshot(dates[0], "AAA.SZ", qty=100, close=10.0),
            _position_snapshot(dates[1]),
        ],
        initial_cash=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=disabled_cost_cfg,
    )

    risk_fill = result.fills_df.iloc[0]
    accounting = result.daily_accounting_df
    assert float(risk_fill["price"]) == pytest.approx(10.0)
    assert float(risk_fill["commission"]) == 0.0
    assert float(risk_fill["stamp_tax"]) == 0.0
    assert float(risk_fill["slippage_cost"]) == 0.0
    assert accounting["cash"].tolist() == pytest.approx([500.0, 1000.0])
    assert accounting["equity"].tolist() == pytest.approx([1000.0, 1000.0])


def test_shadow_ledger_rebuys_position_when_risk_recovers():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    result = build_synthetic_risk_fill_result(
        df_out=_risk_frame(
            dates,
            raw_ratios=[1.0, 1.0],
            effective_ratios=[0.5, 1.0],
            risk_states=["REDUCE_50", "NORMAL"],
        ),
        fills_df=pd.DataFrame(
            [_strategy_fill("order_1", dates[0], "AAA.SZ", "buy", 100, 10.0, -1000.0)]
        ),
        daily_position_snapshots=[
            _position_snapshot(trade_date, "AAA.SZ", qty=100, close=10.0)
            for trade_date in dates
        ],
        initial_cash=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=None,
    )

    fills = result.fills_df
    accounting = result.daily_accounting_df
    assert fills["side"].tolist() == ["sell", "buy"]
    assert fills["qty"].tolist() == [50, 50]
    assert fills["risk_reason"].tolist() == ["净值风控触发", "风控恢复"]
    assert accounting["cash"].tolist() == pytest.approx([500.0, 0.0])
    assert accounting["position_value"].tolist() == pytest.approx([500.0, 1000.0])
    assert accounting["equity"].tolist() == pytest.approx([1000.0, 1000.0])


def test_shadow_risk_fills_obey_star_market_minimum_order_quantity():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    result = build_synthetic_risk_fill_result(
        df_out=_risk_frame(
            dates,
            raw_ratios=[1.0, 1.0],
            effective_ratios=[0.8, 1.0],
            risk_states=["REDUCE_20", "NORMAL"],
        ),
        fills_df=pd.DataFrame(
            [_strategy_fill("order_1", dates[0], "688001.SH", "buy", 250, 10.0, -2500.0)]
        ),
        daily_position_snapshots=[
            _position_snapshot(trade_date, "688001.SH", qty=250, close=10.0)
            for trade_date in dates
        ],
        initial_cash=2500.0,
        lot_size=100,
        allow_partial_fill=False,
        cost_cfg=None,
    )

    assert result.fills_df["side"].tolist() == ["sell", "buy"]
    assert result.fills_df["qty"].tolist() == [200, 200]
    assert result.daily_accounting_df["cash"].tolist() == pytest.approx([2000.0, 0.0])
    assert result.daily_accounting_df["position_value"].tolist() == pytest.approx(
        [500.0, 2500.0]
    )


def test_shadow_ledger_fails_fast_when_current_position_has_no_quote():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    stale_snapshot = {
        "trade_date": str(dates[1].date()),
        "positions": _snapshot_positions(
            SimpleNamespace(
                positions={"AAA.SZ": SimpleNamespace(qty=100, last_price=10.0)}
            ),
            close_map={},
        ),
    }
    with pytest.raises(DataValidationError, match="缺少 AAA.SZ 的有效收盘价"):
        build_synthetic_risk_fill_result(
            df_out=_risk_frame(
                dates,
                raw_ratios=[1.0, 1.0],
                effective_ratios=[1.0, 0.5],
                risk_states=["NORMAL", "REDUCE_50"],
            ),
            fills_df=pd.DataFrame(
                [_strategy_fill("order_1", dates[0], "AAA.SZ", "buy", 100, 10.0, -1000.0)]
            ),
            daily_position_snapshots=[
                _position_snapshot(dates[0], "AAA.SZ", qty=100, close=10.0),
                stale_snapshot,
            ],
            initial_cash=1000.0,
            lot_size=1,
            allow_partial_fill=True,
            cost_cfg=None,
        )


def test_shadow_ledger_fails_fast_when_current_position_has_no_volume():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    no_volume_snapshot = {
        "trade_date": str(dates[1].date()),
        "positions": _snapshot_positions(
            SimpleNamespace(
                positions={"AAA.SZ": SimpleNamespace(qty=100, last_price=10.0)}
            ),
            close_map={"AAA.SZ": 10.0},
            current_quote_validity={"AAA.SZ": False},
        ),
    }
    with pytest.raises(DataValidationError, match="缺少 AAA.SZ 的有效收盘价"):
        build_synthetic_risk_fill_result(
            df_out=_risk_frame(
                dates,
                raw_ratios=[1.0, 1.0],
                effective_ratios=[1.0, 0.5],
                risk_states=["NORMAL", "REDUCE_50"],
            ),
            fills_df=pd.DataFrame(
                [_strategy_fill("order_1", dates[0], "AAA.SZ", "buy", 100, 10.0, -1000.0)]
            ),
            daily_position_snapshots=[
                _position_snapshot(dates[0], "AAA.SZ", qty=100, close=10.0),
                no_volume_snapshot,
            ],
            initial_cash=1000.0,
            lot_size=1,
            allow_partial_fill=True,
            cost_cfg=None,
        )


def test_shadow_ledger_values_non_tradable_quote_at_snapshot_mark():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    non_tradable_snapshot = {
        "trade_date": str(dates[1].date()),
        "positions": _snapshot_positions(
            SimpleNamespace(
                positions={"AAA.SZ": SimpleNamespace(qty=100, last_price=12.0)}
            ),
            close_map={"AAA.SZ": 12.0},
            current_quote_validity={"AAA.SZ": False},
        ),
    }

    result = build_synthetic_risk_fill_result(
        df_out=_risk_frame(
            dates,
            raw_ratios=[1.0, 1.0],
            effective_ratios=[1.0, 1.0],
            risk_states=["NORMAL", "NORMAL"],
        ),
        fills_df=pd.DataFrame(
            [_strategy_fill("order_1", dates[0], "AAA.SZ", "buy", 100, 10.0, -1000.0)]
        ),
        daily_position_snapshots=[
            _position_snapshot(dates[0], "AAA.SZ", qty=100, close=10.0),
            non_tradable_snapshot,
        ],
        initial_cash=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=None,
    )

    assert result.fills_df.empty
    assert result.daily_accounting_df["position_value"].tolist() == pytest.approx(
        [1000.0, 1200.0]
    )
    assert result.daily_accounting_df["equity"].tolist() == pytest.approx([1000.0, 1200.0])
    assert result.daily_position_snapshots[1]["positions"][0]["current_quote_valid"] is False


def test_shadow_target_uses_equity_and_rotation_cannot_create_leverage():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
    result = build_synthetic_risk_fill_result(
        df_out=_risk_frame(
            dates,
            raw_ratios=[1.0, 1.0, 1.0],
            effective_ratios=[0.5, 0.5, 1.0],
            risk_states=["REDUCE_50", "REDUCE_50", "NORMAL"],
        ),
        fills_df=pd.DataFrame(
            [
                _strategy_fill("order_1", dates[0], "AAA.SZ", "buy", 100, 10.0, -1000.0),
                _strategy_fill("order_2", dates[2], "AAA.SZ", "sell", 100, 20.0, 2000.0),
                _strategy_fill("order_3", dates[2], "BBB.SZ", "buy", 100, 20.0, -2000.0),
            ]
        ),
        daily_position_snapshots=[
            _position_snapshot(dates[0], "AAA.SZ", qty=100, close=10.0),
            _position_snapshot(dates[1], "AAA.SZ", qty=100, close=20.0),
            _position_snapshot(dates[2], "BBB.SZ", qty=100, close=20.0),
        ],
        initial_cash=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=None,
    )

    accounting = result.daily_accounting_df
    assert accounting["utilization_rate"].iloc[1] <= 0.5 + 1e-12
    assert (accounting["cash"] >= -1e-12).all()
    assert accounting["cash"].iloc[-1] == pytest.approx(0.0)
    assert accounting["position_value"].iloc[-1] == pytest.approx(1500.0)
    rotation_buy = result.strategy_fills_df.iloc[-1]
    assert rotation_buy["stock_code"] == "BBB.SZ"
    assert rotation_buy["side"] == "buy"
    assert int(rotation_buy["qty"]) == 75
    assert rotation_buy["reason"] == "partial_fill"
    assert set(result.fills_df["stock_code"]) == {"AAA.SZ"}


def test_rotation_accounts_for_minimum_commission_before_targeting():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    cost_cfg = SimpleNamespace(
        enable=True,
        commission_rate=0.0,
        min_commission=5.0,
        stamp_duty_rate=0.0,
        slippage_bps=0.0,
        include_buy_commission=False,
        include_sell_commission=True,
    )
    result = build_synthetic_risk_fill_result(
        df_out=_risk_frame(
            dates,
            raw_ratios=[1.0, 1.0],
            effective_ratios=[0.5, 1.0],
            risk_states=["REDUCE_50", "NORMAL"],
        ),
        fills_df=pd.DataFrame(
            [
                _strategy_fill("order_1", dates[0], "AAA.SZ", "buy", 100, 10.0, -1000.0),
                _strategy_fill("order_2", dates[1], "AAA.SZ", "sell", 100, 10.0, 995.0),
                _strategy_fill("order_3", dates[1], "BBB.SZ", "buy", 100, 9.95, -995.0),
            ]
        ),
        daily_position_snapshots=[
            _position_snapshot(dates[0], "AAA.SZ", qty=100, close=10.0),
            _position_snapshot(dates[1], "BBB.SZ", qty=100, close=9.95),
        ],
        initial_cash=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=cost_cfg,
    )

    accounting = result.daily_accounting_df
    assert (accounting["cash"] >= -1e-9).all()
    rotation_buy = result.strategy_fills_df.iloc[-1]
    assert rotation_buy["stock_code"] == "BBB.SZ"
    assert int(rotation_buy["qty"]) == 99
    assert rotation_buy["reason"] == "partial_fill"
    assert float(accounting["cash"].iloc[-1]) == pytest.approx(4.95)


def test_shadow_strategy_rotation_stays_within_persistent_risk_cap() -> None:
    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    result = build_synthetic_risk_fill_result(
        df_out=_risk_frame(
            dates,
            raw_ratios=[1.0, 1.0],
            effective_ratios=[0.5, 0.5],
            risk_states=["REDUCE_50", "REDUCE_50"],
        ),
        fills_df=pd.DataFrame(
            [
                _strategy_fill("order_1", dates[0], "AAA.SZ", "buy", 100, 10.0, -1000.0),
                _strategy_fill("order_2", dates[1], "AAA.SZ", "sell", 100, 20.0, 2000.0),
                _strategy_fill("order_3", dates[1], "BBB.SZ", "buy", 100, 10.0, -1000.0),
            ]
        ),
        daily_position_snapshots=[
            _position_snapshot(dates[0], "AAA.SZ", qty=100, close=10.0),
            _position_snapshot(dates[1], "BBB.SZ", qty=100, close=10.0),
        ],
        initial_cash=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=None,
    )

    rotation_sell, rotation_buy = result.strategy_fills_df.iloc[-2:].to_dict("records")
    assert (rotation_sell["qty"], rotation_sell["reason"]) == (50, "partial_fill")
    assert (rotation_buy["qty"], rotation_buy["reason"]) == (75, "partial_fill")
    assert rotation_buy["constraint_reason"] == "risk_position_cap"
    assert result.fills_df[["stock_code", "side", "qty"]].to_dict("records") == [
        {"stock_code": "AAA.SZ", "side": "sell", "qty": 50}
    ]
    accounting = result.daily_accounting_df
    assert (accounting["cash"] >= -1e-12).all()
    assert accounting["utilization_rate"].iloc[-1] == pytest.approx(0.5)


def test_shadow_strategy_risk_cap_rejection_is_published_separately() -> None:
    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    result = build_synthetic_risk_fill_result(
        df_out=_risk_frame(
            dates,
            raw_ratios=[1.0, 1.0],
            effective_ratios=[0.5, 0.5],
            risk_states=["REDUCE_50", "REDUCE_50"],
        ),
        fills_df=pd.DataFrame(
            [
                _strategy_fill("order_1", dates[0], "AAA.SZ", "buy", 100, 10.0, -1000.0),
                _strategy_fill("order_2", dates[1], "AAA.SZ", "sell", 100, 20.0, 2000.0),
                _strategy_fill("order_3", dates[1], "BBB.SZ", "buy", 100, 10.0, -1000.0),
            ]
        ),
        daily_position_snapshots=[
            _position_snapshot(dates[0], "AAA.SZ", qty=100, close=10.0),
            _position_snapshot(dates[1], "BBB.SZ", qty=100, close=10.0),
        ],
        initial_cash=1000.0,
        lot_size=1,
        allow_partial_fill=False,
        cost_cfg=None,
    )

    rejected = result.strategy_rejections_df.iloc[0]
    assert rejected["order_id"] == "order_3"
    assert rejected["status"] == "rejected"
    assert rejected["reason"] == "risk_position_cap"
    assert int(rejected["filled_qty"]) == 0
    assert "order_3" not in set(result.strategy_fills_df["order_id"])


def test_shadow_risk_sell_waits_for_limit_down_then_retries() -> None:
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
    locked_price = limit_price(10.0, 0.098, side="down")
    snapshots = [
        _position_snapshot(dates[0], "AAA.SZ", qty=100, close=10.0),
        {
            "trade_date": str(dates[1].date()),
            "positions": [
                {
                    "stock_code": "AAA.SZ",
                    "qty": 100,
                    "close": locked_price,
                    "execution_close": locked_price,
                    "open": locked_price,
                    "high": locked_price,
                    "low": locked_price,
                    "volume": 1_000.0,
                    "pre_close": 10.0,
                    "current_quote_valid": True,
                }
            ],
        },
        {
            "trade_date": str(dates[2].date()),
            "positions": [
                {
                    "stock_code": "AAA.SZ",
                    "qty": 100,
                    "close": 9.5,
                    "execution_close": 9.5,
                    "open": 9.5,
                    "high": 9.6,
                    "low": 9.4,
                    "volume": 1_000.0,
                    "pre_close": locked_price,
                    "current_quote_valid": True,
                }
            ],
        },
    ]
    constraints = SimpleNamespace(
        enable_no_trade_day=True,
        enable_limit=True,
        limit_up_pct=0.098,
        limit_down_pct=0.098,
        enable_volume_limit=False,
        max_participation_rate=1.0,
    )

    result = build_synthetic_risk_fill_result(
        df_out=_risk_frame(
            dates,
            raw_ratios=[1.0, 1.0, 1.0],
            effective_ratios=[1.0, 0.5, 0.5],
            risk_states=["NORMAL", "REDUCE_50", "REDUCE_50"],
        ),
        fills_df=pd.DataFrame(
            [_strategy_fill("order_1", dates[0], "AAA.SZ", "buy", 100, 10.0, -1000.0)]
        ),
        daily_position_snapshots=snapshots,
        initial_cash=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=None,
        trade_constraints=constraints,
    )

    assert result.fills_df["trade_date"].tolist() == [str(dates[2].date())]
    assert result.fills_df["side"].tolist() == ["sell"]
    assert result.fills_df["qty"].tolist() == [50]


def test_shadow_risk_sell_respects_volume_cap_and_retries() -> None:
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
    snapshots = [
        _position_snapshot(dates[0], "AAA.SZ", qty=100, close=10.0),
        {
            "trade_date": str(dates[1].date()),
            "positions": [
                {
                    "stock_code": "AAA.SZ",
                    "qty": 100,
                    "close": 10.0,
                    "execution_close": 10.0,
                    "open": 10.0,
                    "high": 10.1,
                    "low": 9.9,
                    "volume": 20.0,
                    "pre_close": 10.0,
                    "current_quote_valid": True,
                }
            ],
        },
        {
            "trade_date": str(dates[2].date()),
            "positions": [
                {
                    "stock_code": "AAA.SZ",
                    "qty": 100,
                    "close": 10.0,
                    "execution_close": 10.0,
                    "open": 10.0,
                    "high": 10.1,
                    "low": 9.9,
                    "volume": 100.0,
                    "pre_close": 10.0,
                    "current_quote_valid": True,
                }
            ],
        },
    ]
    constraints = SimpleNamespace(
        enable_no_trade_day=True,
        enable_limit=True,
        limit_up_pct=0.098,
        limit_down_pct=0.098,
        enable_volume_limit=True,
        max_participation_rate=0.5,
    )

    result = build_synthetic_risk_fill_result(
        df_out=_risk_frame(
            dates,
            raw_ratios=[1.0, 1.0, 1.0],
            effective_ratios=[1.0, 0.5, 0.5],
            risk_states=["NORMAL", "REDUCE_50", "REDUCE_50"],
        ),
        fills_df=pd.DataFrame(
            [_strategy_fill("order_1", dates[0], "AAA.SZ", "buy", 100, 10.0, -1000.0)]
        ),
        daily_position_snapshots=snapshots,
        initial_cash=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=None,
        trade_constraints=constraints,
    )

    assert result.fills_df["trade_date"].tolist() == [str(dates[1].date()), str(dates[2].date())]
    assert result.fills_df["qty"].tolist() == [10, 40]
