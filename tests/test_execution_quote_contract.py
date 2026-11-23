"""Shared execution semantics across account owners (no pre-ranking filters)."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.allocation.allocator import _build_price_meta
from backtest.broker.entry_execution import BrokerEntryExecutor
from backtest.broker.execution_contracts import build_price_meta
from backtest.broker.risk_fill_primitives import risk_trade_rejection as broker_risk_rejection
from backtest.constraints import HardRuleConstraint, check_execution_quote
from backtest.netvalue.cash_execution import _is_untradable as untradable_reason
from backtest.netvalue.cash_quotes import CashQuote, SlotQuote
from backtest.slot_broker_risk_primitives import risk_trade_rejection as slot_risk_rejection
from backtest.static_allocation import _trade_rejection
from tests_support.panel_native_fixtures import make_panel_selection
from trading.market_rules import infer_execution_limit_pct, limit_price

pytestmark = pytest.mark.unit


def test_removed_precheck_and_global_st_apis_have_no_compatibility_exports():
    import backtest.constraints as constraints
    import backtest.panel_native as panel_native
    import trading.market_rules as market_rules

    assert not hasattr(constraints, "is_tradable")
    assert not hasattr(constraints, "is_no_trade_day")
    assert not hasattr(panel_native, "precheck_tradable_rows")
    assert not hasattr(market_rules, "register_st_codes")
    assert not hasattr(market_rules, "is_st_stock")


def _constraints():
    return SimpleNamespace(
        require_next_bar=True, enable_no_trade_day=True, enable_limit=True, limit_up_pct=0.1, limit_down_pct=0.1
    )


@pytest.mark.parametrize(
    ("code", "name", "rate"),
    [
        ("600001.SH", "Normal", 0.1),
        ("600001.SH", "*ST Test", 0.05),
        ("300001.SZ", "*ST Test", 0.2),
        ("301001.SZ", "ST Test", 0.2),
        ("688001.SH", "*ST Test", 0.2),
        ("689001.SH", "ST Test", 0.2),
        ("430001.BJ", "*ST Test", 0.3),
    ],
)
@pytest.mark.parametrize("side", ["buy", "sell"])
@pytest.mark.parametrize("locked", [False, True])
@pytest.mark.parametrize("official", [False, True])
def test_market_rule_matrix_matches_all_quote_adapters(code, name, rate, side, locked, official):
    constraints = _constraints()
    upper = limit_price(10, rate, side="up") + 0.2 if official else None
    lower = limit_price(10, rate, side="down") - 0.2 if official else None
    price = (
        (upper if side == "buy" else lower)
        if official
        else limit_price(10, rate, side="up" if side == "buy" else "down")
    )
    if not locked:
        price += -0.01 if side == "buy" else 0.01
    assert infer_execution_limit_pct(code, base_up_pct=0.1, base_down_pct=0.1, stock_name=name) == (rate, rate)
    expected = "limit_locked" if locked else None
    item = dict(
        open=price,
        high=price + 1,
        low=price - 1,
        close=price,
        pre_close=10.0,
        previous_close=10.0,
        volume=1000,
        stock_name=name,
        up_limit=upper,
        down_limit=lower,
    )
    day = SimpleNamespace(raw_positions={code: item})
    cfg = SimpleNamespace(trade_constraints=constraints, buy_price_col="open", sell_price_col="close")
    cash_quote = SlotQuote(
        code,
        "2024-01-02",
        CashQuote(
            open=price,
            high=price + 1,
            low=price - 1,
            close=price,
            previous_close=10.0,
            volume=1000,
            stock_name=name,
            tradable=True,
            up_limit=upper if official else np.nan,
            down_limit=lower if official else np.nan,
        ),
    )
    allowed, reason = check_execution_quote(
        price=price,
        volume=1000,
        prev_close=10,
        constraints=constraints,
        side=side,
        stock_code=code,
        stock_name=name,
        up_limit=upper,
        down_limit=lower,
    )
    results = {
        "quote": None if allowed else reason,
        "static": _trade_rejection(bar=item, code=code, side=side, config=cfg),
        "cash": untradable_reason(SimpleNamespace(cons=constraints), row=cash_quote, price=price, side=side),
        "broker_risk": broker_risk_rejection(day, code=code, side=side, trade_constraints=constraints),
        "slot_risk": slot_risk_rejection(day, stock_code=code, side=side, trade_constraints=constraints),
    }
    if side == "buy":
        meta = dict(
            open=[price],
            close=[price],
            pre_close=[10],
            volume=[1000],
            stock_code=code,
            stock_names=[name],
            last_idx=0,
            up_limit=[upper],
            down_limit=[lower],
        )
        ok, why = HardRuleConstraint("signal_close").check_meta(meta=meta, idx=0, cons_cfg=constraints)
        results["allocator"] = None if ok else why
    assert results == {path: expected for path in results}


@pytest.mark.parametrize("volume", [None, np.nan, 0.0, 1000.0])
def test_session_volume_is_checked_by_execution_not_selection(volume):
    ok, reason = check_execution_quote(price=10, volume=volume, prev_close=10, constraints=_constraints(), side="buy")
    assert (ok, reason) == ((True, "ok") if volume == 1000.0 else (False, "no_trade_day"))


def test_execution_phase_availability_overrides_session_volume_only_when_requested():
    assert check_execution_quote(
        price=10, volume=0, prev_close=10, constraints=_constraints(), side="buy", execution_phase_available=True
    ) == (True, "ok")
    assert check_execution_quote(
        price=10, volume=1000, prev_close=10, constraints=_constraints(), side="buy", execution_phase_available=False
    ) == (False, "no_trade_day")


@pytest.mark.parametrize("later_close", [11.0, 10.9])
def test_open_entry_remains_locked_even_if_limit_opens_later(later_close):
    code = "600001.SH"
    dates = pd.date_range("2024-01-02", periods=2)
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": code,
            "stock_name": ["Normal", "Normal"],
            "open": [10.0, 11.0],
            "high": [10.0, 11.0],
            "low": [10.0, later_close],
            "close": [10.0, later_close],
            "volume": [1000.0, 1000.0],
        }
    )
    panel, selection = make_panel_selection({code: frame}, frame[["trade_date", "stock_code"]].iloc[:1])
    quote_store = panel.quote_store()
    state = SimpleNamespace(price_meta={code: build_price_meta(quote_store, code)}, constraints=_constraints())
    plan = SimpleNamespace(stock_code=code, entry_price_type="open")
    entry = BrokerEntryExecutor(state).prepare_entry_context(plan, date_np=np.datetime64(dates[1], "ns"))
    assert entry.reason == "limit_locked"
    meta = _build_price_meta(
        code, quote_store=quote_store, selection=selection, full_window_end_np=np.datetime64(dates[-1], "ns")
    )
    assert HardRuleConstraint("next_open").check_meta(meta=meta, idx=0, cons_cfg=_constraints()) == (
        False,
        "limit_locked",
    )


def test_signal_close_uses_current_close_and_needs_no_next_row():
    meta = dict(
        open=[11.0],
        close=[10.9],
        pre_close=[10.0],
        volume=[1000.0],
        stock_code="600001.SH",
        stock_names=["Normal"],
        last_idx=0,
    )
    assert HardRuleConstraint("signal_close").check_meta(meta=meta, idx=0, cons_cfg=_constraints()) == (True, "ok")
    meta["close"] = [11.0]
    assert HardRuleConstraint("signal_close").check_meta(meta=meta, idx=0, cons_cfg=_constraints()) == (
        False,
        "limit_locked",
    )
