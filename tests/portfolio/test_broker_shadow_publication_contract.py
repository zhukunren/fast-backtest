from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.broker.risk_fills import build_synthetic_risk_fill_result
from backtest.broker.slot_risk_fills import build_slot_broker_risk_fill_result
from backtest.reporting.stage_outputs import _merge_ledger_frames

pytestmark = pytest.mark.unit


def _risk_frame(dates: list[str], *, raw_ratios: list[float], effective_ratios: list[float]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(dates),
            "utilization_rate_raw": raw_ratios,
            "effective_position_ratio": effective_ratios,
            "risk_state": ["REDUCE_50"] * len(dates),
            "dd_state": ["NORMAL"] * len(dates),
        }
    )


def _fill(
    *,
    order_id: str,
    trade_date: str,
    stock_code: str,
    side: str,
    qty: int,
    price: float,
    cash_delta: float,
    commission: float = 0.0,
    slippage_cost: float = 0.0,
) -> dict[str, object]:
    return {
        "order_id": order_id,
        "trade_date": trade_date,
        "stock_code": stock_code,
        "side": side,
        "qty": qty,
        "price": price,
        "commission": commission,
        "stamp_tax": 0.0,
        "slippage_cost": slippage_cost,
        "total_cost": commission,
        "cash_delta": cash_delta,
        "source": "strategy",
    }


def _assert_never_oversold(fills: pd.DataFrame) -> None:
    quantities: dict[str, int] = {}
    for row in fills.itertuples(index=False):
        code = str(row.stock_code)
        before = quantities.get(code, 0)
        qty = int(row.qty)
        quantities[code] = before + qty if str(row.side) == "buy" else before - qty
        assert quantities[code] >= 0, f"{code} was oversold by published fills"


@pytest.mark.parametrize("engine", ["broker", "slot_broker"])
def test_risk_replay_releases_new_inventory_on_the_next_trading_day(engine):
    dates = ["2025-01-06", "2025-01-07", "2025-01-08"]
    code = "AAA.SZ"
    fills = pd.DataFrame(
        [
            _fill(
                order_id=f"order_{i}", trade_date=day, stock_code=code, side="buy", qty=100, price=10, cash_delta=-1000
            )
            for i, day in enumerate(dates[:2], 1)
        ]
    )
    curve = _risk_frame(dates, raw_ratios=[0.5, 1.0, 1.0], effective_ratios=[0.5, 0.25, 0.25])
    quantities = [100, 200, 200]
    common = dict(lot_size=1, allow_partial_fill=True, cost_cfg=None, enforce_t1=True)
    if engine == "broker":
        result = build_synthetic_risk_fill_result(
            df_out=curve,
            fills_df=fills,
            initial_cash=2000,
            daily_position_snapshots=[
                {"trade_date": day, "positions": [{"stock_code": code, "qty": qty, "close": 10.0}]}
                for day, qty in zip(dates, quantities, strict=True)
            ],
            **common,
        )
    else:
        raw = pd.DataFrame(
            {"trade_date": pd.to_datetime(dates), "stock_code": code, "shares": quantities, "close": 10.0}
        )
        result = build_slot_broker_risk_fill_result(
            raw_processed_dfs={"slot_1": raw},
            risk_processed_dfs={"slot_1": curve},
            strategy_fills_dfs={"slot_1": fills},
            initial_slot_capital=2000,
            **common,
        )
    assert pd.to_datetime(result.fills_df.trade_date).dt.strftime("%Y-%m-%d").tolist() == dates[1:]
    assert result.fills_df.qty.tolist() == [100, 50]


def test_direct_publication_truncates_strategy_exit_after_risk_sale() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    result = build_synthetic_risk_fill_result(
        df_out=_risk_frame(dates, raw_ratios=[1.0, 0.0], effective_ratios=[30.0 / 99.0, 0.0]),
        fills_df=pd.DataFrame(
            [
                _fill(
                    order_id="order_1",
                    trade_date=dates[0],
                    stock_code="AAA.SZ",
                    side="buy",
                    qty=99,
                    price=10.0,
                    cash_delta=-990.0,
                ),
                _fill(
                    order_id="order_2",
                    trade_date=dates[1],
                    stock_code="AAA.SZ",
                    side="sell",
                    qty=99,
                    price=10.0,
                    cash_delta=990.0,
                ),
            ]
        ),
        daily_position_snapshots=[
            {"trade_date": dates[0], "positions": [{"stock_code": "AAA.SZ", "qty": 99, "close": 10.0}]},
            {"trade_date": dates[1], "positions": []},
        ],
        initial_cash=990.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=None,
    )

    assert result.strategy_fills_df["qty"].astype(int).tolist() == [99, 30]
    assert result.fills_df[["side", "qty"]].to_dict("records") == [{"side": "sell", "qty": 69}]
    published = _merge_ledger_frames(result.strategy_fills_df, result.fills_df)
    _assert_never_oversold(published)
    assert result.daily_position_snapshots[0]["positions"][0]["qty"] == 30
    assert result.daily_position_snapshots[1]["positions"] == []
    assert result.daily_accounting_df["equity"].tolist() == pytest.approx([990.0, 990.0])


def _rotation_result():
    dates = ["2024-01-02", "2024-01-03"]
    return build_synthetic_risk_fill_result(
        df_out=_risk_frame(dates, raw_ratios=[1.0, 1.0], effective_ratios=[0.5, 0.5]),
        fills_df=pd.DataFrame(
            [
                _fill(
                    order_id="order_1",
                    trade_date=dates[0],
                    stock_code="AAA.SZ",
                    side="buy",
                    qty=100,
                    price=10.0,
                    cash_delta=-1000.0,
                ),
                _fill(
                    order_id="order_2",
                    trade_date=dates[1],
                    stock_code="AAA.SZ",
                    side="sell",
                    qty=100,
                    price=10.0,
                    cash_delta=1000.0,
                ),
                _fill(
                    order_id="order_3",
                    trade_date=dates[1],
                    stock_code="BBB.SZ",
                    side="buy",
                    qty=100,
                    price=10.0,
                    cash_delta=-1000.0,
                ),
            ]
        ),
        daily_position_snapshots=[
            {"trade_date": dates[0], "positions": [{"stock_code": "AAA.SZ", "qty": 100, "close": 10.0}]},
            {"trade_date": dates[1], "positions": [{"stock_code": "BBB.SZ", "qty": 100, "close": 10.0}]},
        ],
        initial_cash=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=None,
    )


def test_direct_rotation_orders_strategy_before_same_day_risk_deterministically() -> None:
    first = _rotation_result()
    second = _rotation_result()

    assert first.fills_df["order_id"].tolist() == ["risk_4"]
    assert second.fills_df["order_id"].tolist() == first.fills_df["order_id"].tolist()
    published = _merge_ledger_frames(first.strategy_fills_df, first.fills_df)
    day_two = published.loc[published["trade_date"].eq(pd.Timestamp("2024-01-03"))]
    assert day_two["order_id"].tolist() == ["order_2", "order_3"]
    assert day_two["source"].tolist() == ["strategy", "strategy"]
    _assert_never_oversold(published)


def test_strategy_cost_fields_have_identical_nonzero_slippage_semantics_across_engines() -> None:
    date = "2024-01-02"
    fee = 1.01
    slippage = 1.0
    initial_cash = 200.0
    cash_delta = -(101.0 + fee)
    equity = initial_cash + cash_delta + 100.0
    ratio = 100.0 / equity
    strategy_fill = _fill(
        order_id="order_1",
        trade_date=date,
        stock_code="AAA.SZ",
        side="buy",
        qty=10,
        price=10.1,
        cash_delta=cash_delta,
        commission=fee,
        slippage_cost=slippage,
    )
    cost_cfg = SimpleNamespace(
        enable=True,
        commission_rate=0.01,
        min_commission=0.0,
        stamp_duty_rate=0.0,
        slippage_bps=100.0,
        include_buy_commission=True,
        include_sell_commission=True,
    )
    direct = build_synthetic_risk_fill_result(
        df_out=_risk_frame([date], raw_ratios=[ratio], effective_ratios=[ratio]),
        fills_df=pd.DataFrame([strategy_fill]),
        daily_position_snapshots=[
            {"trade_date": date, "positions": [{"stock_code": "AAA.SZ", "qty": 10, "close": 10.0}]}
        ],
        initial_cash=initial_cash,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=cost_cfg,
    )
    slot = build_slot_broker_risk_fill_result(
        raw_processed_dfs={
            "slot_1": pd.DataFrame(
                {"trade_date": pd.to_datetime([date]), "stock_code": ["AAA.SZ"], "shares": [10], "close": [10.0]}
            )
        },
        risk_processed_dfs={"slot_1": _risk_frame([date], raw_ratios=[ratio], effective_ratios=[ratio])},
        strategy_fills_dfs={"slot_1": pd.DataFrame([strategy_fill])},
        initial_slot_capital=initial_cash,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=cost_cfg,
        strategy_cost_cfg=cost_cfg,
    )

    direct_row = direct.daily_accounting_df.iloc[0]
    slot_row = slot.daily_accounting_by_slot["slot_1"].iloc[0]
    for row in (direct_row, slot_row):
        assert float(row["strategy_fee_cost"]) == pytest.approx(fee)
        assert float(row["strategy_slippage_cost"]) == pytest.approx(slippage)
        assert float(row["strategy_total_cost"]) == pytest.approx(fee + slippage)
    assert direct.fills_df.empty
    assert slot.fills_df.empty
    assert slot.strategy_fills_df["order_id"].tolist() == ["order_1"]
