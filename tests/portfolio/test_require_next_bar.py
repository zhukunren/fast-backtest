from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from backtest.constraints import HardRuleConstraint, check_execution_quote, is_limit_locked


@pytest.mark.parametrize("require", [True, False])
@pytest.mark.parametrize("price", [None, float("nan"), float("inf")])
def test_missing_price_policy(require, price):
    cons = SimpleNamespace(require_next_bar=require, enable_no_trade_day=False, enable_limit=False)
    assert check_execution_quote(price=price, volume=1000, prev_close=10, constraints=cons, side="buy") == (
        not require,
        "missing_price",
    )


@pytest.mark.parametrize("require", [True, False])
def test_hard_rule_missing_next_row_does_not_cross_stock_boundary(require):
    cons = SimpleNamespace(require_next_bar=require)
    meta = {"last_idx": 0, "open": [10.0], "close": [10.0]}
    assert HardRuleConstraint("next_open").check_meta(meta=meta, idx=0, cons_cfg=cons) == (not require, "missing_price")


@pytest.mark.parametrize("volume", [None, np.nan, 0.0])
def test_missing_price_permission_never_bypasses_unavailable_session(volume):
    cons = SimpleNamespace(require_next_bar=False, enable_no_trade_day=True, enable_limit=True)
    assert check_execution_quote(price=np.nan, volume=volume, prev_close=10, constraints=cons, side="buy") == (
        False,
        "no_trade_day",
    )


def test_hard_rule_constraint_prefers_execution_day_pre_close_on_adjustment_day():
    cons = SimpleNamespace(
        require_next_bar=True, enable_no_trade_day=True, enable_limit=True, limit_up_pct=0.1, limit_down_pct=0.1
    )
    meta = {
        "open": [20.0, 11.0],
        "close": [20.0, 10.9],
        "pre_close": [np.nan, 10.0],
        "volume": [1000, 1000],
        "last_idx": 1,
        "stock_code": "000002.SZ",
    }
    assert HardRuleConstraint("next_open").check_meta(meta=meta, idx=0, cons_cfg=cons) == (False, "limit_locked")


@pytest.mark.parametrize(
    ("side", "price", "locked"),
    [("buy", 11.03, True), ("buy", 11.02, False), ("sell", 9.03, True), ("sell", 9.04, False)],
)
def test_limit_uses_tick_rounded_execution_price(side, price, locked):
    assert (
        is_limit_locked(
            price=price, prev_close=10.03, limit_up_pct=0.1, limit_down_pct=0.1, side=side, stock_code="000002.SZ"
        )
        is locked
    )
