from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.constraints import HardRuleConstraint, is_limit_locked, is_tradable
from backtest.panel_native import PricePanel, precheck_tradable_rows
from trading.market_rules import register_st_codes


def _fake_cfg(stock_data_dir: str | Path, *, require_next_bar: bool):
    run = SimpleNamespace(precheck_tradable_topn=True)
    trade_constraints = SimpleNamespace(
        require_next_bar=require_next_bar,
        enable_no_trade_day=False,
        enable_limit=False,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
    )
    paths = SimpleNamespace(stock_data=Path(stock_data_dir))
    return SimpleNamespace(run=run, trade_constraints=trade_constraints, paths=paths)


def test_is_tradable_missing_next_bar():
    cons = SimpleNamespace(
        require_next_bar=True,
        enable_no_trade_day=False,
        enable_limit=False,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
    )
    ok, reason = is_tradable(
        bar_today={"close": 10.0},
        bar_next=None,
        cons=cons,
        side="buy",
        stock_code="TEST",
    )
    assert ok is False
    assert reason == "missing_price"

    cons.require_next_bar = False
    ok, reason = is_tradable(
        bar_today={"close": 10.0},
        bar_next=None,
        cons=cons,
        side="buy",
        stock_code="TEST",
    )
    assert ok is True
    assert reason == "missing_price"


def test_is_tradable_nan_prices():
    bar_today = {"close": 10.0}
    bar_next = {"open": float("nan"), "high": 10.0, "low": 9.5, "close": 10.0, "volume": 1000}

    cons = SimpleNamespace(
        require_next_bar=True,
        enable_no_trade_day=False,
        enable_limit=False,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
    )
    ok, reason = is_tradable(
        bar_today=bar_today,
        bar_next=bar_next,
        cons=cons,
        side="buy",
        stock_code="TEST",
    )
    assert ok is False
    assert reason == "missing_price"

    cons.require_next_bar = False
    ok, reason = is_tradable(
        bar_today=bar_today,
        bar_next=bar_next,
        cons=cons,
        side="buy",
        stock_code="TEST",
    )
    assert ok is True
    assert reason == "missing_price"


def test_precheck_allows_missing_next_row_when_require_next_bar_false(tmp_path):
    frame = pd.DataFrame(
        {
            "trade_date": ["2024-01-02"],
            "stock_code": ["000001.SZ"],
            "open": [10.0],
            "high": [10.1],
            "low": [9.9],
            "close": [10.0],
            "volume": [100.0],
        }
    )
    panel = PricePanel.from_frame(frame)
    rows = pd.Series([0], dtype="int64").to_numpy()
    policy = SimpleNamespace(buy_timing="next_open")

    cfg_allow = _fake_cfg(tmp_path, require_next_bar=False)
    out, _ = precheck_tradable_rows(
        panel.quote_store(),
        rows,
        cfg=cfg_allow,
        execution_policy=policy,
        end_eval="2024-01-02",
    )
    assert len(out) == 1

    cfg_block = _fake_cfg(tmp_path, require_next_bar=True)
    out, _ = precheck_tradable_rows(
        panel.quote_store(),
        rows,
        cfg=cfg_block,
        execution_policy=policy,
        end_eval="2024-01-02",
    )
    assert len(out) == 0


def test_hard_rule_constraint_check_uses_bar_based_compatibility_path():
    cons = SimpleNamespace(
        require_next_bar=True,
        enable_no_trade_day=False,
        enable_limit=False,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
    )
    constraint = HardRuleConstraint(buy_timing="next_open")

    ok, reason = constraint.check(
        stock_code="TEST",
        bar_today={"close": 10.0},
        bar_next={"open": 10.1, "high": 10.2, "low": 10.0, "close": 10.1, "volume": 1000},
        side="buy",
        cons_cfg=cons,
    )

    assert ok is True
    assert reason == "ok"


def test_hard_rule_constraint_check_supports_meta_fallback_path():
    cons = SimpleNamespace(
        require_next_bar=True,
        enable_no_trade_day=False,
        enable_limit=False,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
    )
    constraint = HardRuleConstraint(buy_timing="next_open")
    meta = {
        "open": [10.0, 10.1],
        "high": [10.2, 10.3],
        "low": [9.9, 10.0],
        "close": [10.1, 10.2],
        "volume": [1000.0, 1000.0],
        "last_idx": 1,
        "limit_up_pct": 0.1,
    }

    ok, reason = constraint.check(
        meta=meta,
        idx=0,
        cons_cfg=cons,
    )

    assert ok is True
    assert reason == "ok"


def test_hard_rule_constraint_prefers_execution_day_pre_close_on_adjustment_day():
    cons = SimpleNamespace(
        require_next_bar=True,
        enable_no_trade_day=False,
        enable_limit=True,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
    )
    constraint = HardRuleConstraint(buy_timing="next_open")
    meta = {
        "open": [20.0, 11.0],
        "high": [20.0, 11.0],
        "low": [20.0, 11.0],
        "close": [20.0, 11.0],
        "pre_close": [float("nan"), 10.0],
        "volume": [1000.0, 1000.0],
        "last_idx": 1,
        "limit_up_pct": 0.1,
    }

    ok, reason = constraint.check(meta=meta, idx=0, cons_cfg=cons)

    assert ok is False
    assert reason == "limit_locked"


def test_hard_rule_constraint_check_rejects_partial_meta_compatibility_args():
    cons = SimpleNamespace(
        require_next_bar=True,
        enable_no_trade_day=False,
        enable_limit=False,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
    )
    constraint = HardRuleConstraint(buy_timing="next_open")
    meta = {
        "open": [10.0, 10.1],
        "high": [10.2, 10.3],
        "low": [9.9, 10.0],
        "close": [10.1, 10.2],
        "volume": [1000.0, 1000.0],
        "last_idx": 1,
        "limit_up_pct": 0.1,
    }

    try:
        constraint.check(meta=meta, cons_cfg=cons)
    except TypeError as exc:
        assert "meta and idx together" in str(exc)
    else:
        raise AssertionError("expected TypeError when meta is provided without idx")

    try:
        constraint.check(idx=0, cons_cfg=cons)
    except TypeError as exc:
        assert "meta and idx together" in str(exc)
    else:
        raise AssertionError("expected TypeError when idx is provided without meta")


def test_limit_locked_uses_tick_rounded_limit_and_non_flat_full_day_lock():
    register_st_codes(set())
    limit_up = 11.03
    assert is_limit_locked(
        open_price=limit_up,
        high_price=limit_up,
        low_price=limit_up,
        close_price=limit_up,
        prev_close=10.03,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
        side="buy",
        stock_code="000002.SZ",
    )
    assert is_limit_locked(
        open_price=limit_up,
        high_price=limit_up + 0.01,
        low_price=limit_up,
        close_price=limit_up,
        prev_close=10.03,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
        side="buy",
        stock_code="000002.SZ",
    )
    assert not is_limit_locked(
        open_price=limit_up,
        high_price=limit_up,
        low_price=limit_up - 0.01,
        close_price=limit_up,
        prev_close=10.03,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
        side="buy",
        stock_code="000002.SZ",
    )


def test_limit_locked_sell_uses_full_day_limit_down_lock():
    register_st_codes(set())
    limit_down = 9.03
    assert is_limit_locked(
        open_price=limit_down,
        high_price=limit_down,
        low_price=limit_down - 0.01,
        close_price=limit_down,
        prev_close=10.03,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
        side="sell",
        stock_code="000002.SZ",
    )
    assert not is_limit_locked(
        open_price=limit_down,
        high_price=limit_down + 0.01,
        low_price=limit_down,
        close_price=limit_down,
        prev_close=10.03,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
        side="sell",
        stock_code="000002.SZ",
    )
