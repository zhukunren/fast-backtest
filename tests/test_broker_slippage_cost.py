import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.broker import BrokerConfig, SimpleBroker


pytestmark = pytest.mark.unit


def test_broker_slippage_not_double_counted() -> None:
    cfg = BrokerConfig(initial_cash=1000.0, lot_size=1, allow_partial_fill=True, cash_buffer_pct=0.0)
    cost_cfg = SimpleNamespace(
        enable=True,
        commission_rate=0.0,
        stamp_duty_rate=0.0,
        slippage_bps=100.0,  # 1%
        min_commission=0.0,
        include_buy_commission=True,
        include_sell_commission=True,
    )

    broker = SimpleBroker(cfg=cfg, cost_cfg=cost_cfg, cash=1000.0)
    broker.buy(trade_date="2024-01-02", stock_code="AAA.SZ", price=100.0, qty=1)

    # exec_price=101, cash should decrease by 101 (no extra slippage cost)
    assert np.isclose(broker.cash, 899.0, atol=1e-9)

    broker.sell(trade_date="2024-01-03", stock_code="AAA.SZ", price=100.0, qty=1)
    # exec_price=99, cash should increase by 99
    assert np.isclose(broker.cash, 998.0, atol=1e-9)


def test_broker_partial_fill_uses_max_affordable_quantity_with_costs() -> None:
    cfg = BrokerConfig(initial_cash=1000.0, lot_size=1, allow_partial_fill=True, cash_buffer_pct=0.0)
    cost_cfg = SimpleNamespace(
        enable=True,
        commission_rate=0.1,  # 10%
        stamp_duty_rate=0.0,
        slippage_bps=0.0,
        min_commission=0.0,
        include_buy_commission=True,
        include_sell_commission=True,
    )

    broker = SimpleBroker(cfg=cfg, cost_cfg=cost_cfg, cash=1000.0)
    fill = broker.buy(trade_date="2024-01-02", stock_code="AAA.SZ", price=1.0, qty=1000)

    assert fill is not None
    assert fill.qty == 909
    assert np.isclose(broker.cash, 0.1, atol=1e-9)


def main() -> int:
    try:
        test_broker_slippage_not_double_counted()
        test_broker_partial_fill_uses_max_affordable_quantity_with_costs()
        print("[OK] broker slippage cost")
        return 0
    except AssertionError as exc:
        print(f"[FAIL] broker slippage cost: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
