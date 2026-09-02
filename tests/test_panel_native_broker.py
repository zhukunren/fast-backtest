from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from backtest.broker.plan import build_trade_plan
from backtest.broker.runner import run_broker_portfolio
from tests_support.broker_fixtures import (
    make_broker_cfg,
    make_broker_spec,
    make_execution_policy,
)
from tests_support.panel_native_fixtures import make_panel_selection


def _price_frame(code: str, directions: list[str]) -> pd.DataFrame:
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"])
    return pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": [code] * len(dates),
            "open": [10.0, 11.0, 12.0, 13.0],
            "high": [10.5, 11.5, 12.5, 13.5],
            "low": [9.5, 10.5, 11.5, 12.5],
            "close": [10.2, 11.2, 12.2, 13.2],
            "volume": [1000.0] * len(dates),
            "direction": directions,
        }
    )


def _plan_cfg() -> SimpleNamespace:
    return SimpleNamespace(
        run=SimpleNamespace(allow_missing_stock_data=False),
        portfolio=SimpleNamespace(force_close_mode="mark_to_market"),
        performance=SimpleNamespace(state_machine_jit=False),
    )


def test_panel_native_trade_plan_preserves_execution_timing() -> None:
    frame = _price_frame("AAA.SZ", ["buy", "sell", "", ""])
    signal_df = pd.DataFrame(
        {"trade_date": [pd.Timestamp("2024-01-02")], "stock_code": ["AAA.SZ"], "score": [1.0]}
    )
    panel, selection = make_panel_selection({"AAA.SZ": frame}, signal_df)

    next_open = build_trade_plan(
        selection,
        panel.quote_store(),
        trade_days=frame["trade_date"].tolist(),
        execution_policy=make_execution_policy(sell_timing="signal_close"),
        cfg=_plan_cfg(),
    )
    assert len(next_open) == 1
    assert next_open[0].entry_date == pd.Timestamp("2024-01-03")
    assert next_open[0].entry_price_type == "open"
    assert next_open[0].exit_date == pd.Timestamp("2024-01-04")
    assert next_open[0].exit_price_type == "close"

    signal_close_policy = SimpleNamespace(
        buy_timing="signal_close",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    same_day_entry = build_trade_plan(
        selection,
        panel.quote_store(),
        trade_days=frame["trade_date"].tolist(),
        execution_policy=signal_close_policy,
        cfg=_plan_cfg(),
    )
    assert same_day_entry[0].entry_date == pd.Timestamp("2024-01-02")
    assert same_day_entry[0].entry_price_type == "close"
    assert same_day_entry[0].exit_date == pd.Timestamp("2024-01-03")


def test_panel_native_trade_plan_dedups_continuous_signals() -> None:
    frame = _price_frame("AAA.SZ", ["buy", "buy", "", "sell"])
    signal_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "score": [2.0, 1.0],
        }
    )
    panel, selection = make_panel_selection({"AAA.SZ": frame}, signal_df)
    plans = build_trade_plan(
        selection,
        panel.quote_store(),
        trade_days=frame["trade_date"].tolist(),
        execution_policy=make_execution_policy(),
        cfg=_plan_cfg(),
    )
    assert len(plans) == 1
    assert plans[0].signal_date == pd.Timestamp("2024-01-02")
    assert plans[0].entry_date == pd.Timestamp("2024-01-03")
    assert plans[0].exit_date == pd.Timestamp("2024-01-05")


def test_panel_native_broker_uses_candidate_rank_without_frame_projection(tmp_path: Path) -> None:
    cfg = make_broker_cfg(tmp_path, enable_no_trade_day=True)
    cfg.performance = SimpleNamespace(state_machine_jit=False)
    cfg.portfolio.max_positions = 1
    spec = make_broker_spec()
    policy = make_execution_policy()
    aaa = _price_frame("AAA.SZ", ["buy", "", "", ""])
    aaa.loc[1, ["open", "high", "low", "close", "volume"]] = [10.0, 10.0, 10.0, 10.0, 0.0]
    bbb = _price_frame("BBB.SZ", ["buy", "", "", ""])
    primary = pd.DataFrame(
        {"trade_date": [pd.Timestamp("2024-01-02")], "stock_code": ["AAA.SZ"], "score": [2.0]}
    )
    candidates = pd.DataFrame(
        {"trade_date": [pd.Timestamp("2024-01-02")], "stock_code": ["BBB.SZ"], "score": [1.0]}
    )
    panel, selection = make_panel_selection(
        {"AAA.SZ": aaa, "BBB.SZ": bbb},
        primary,
        candidate_df=candidates,
    )
    result = run_broker_portfolio(
        selection,
        panel.quote_store(),
        aaa["trade_date"].tolist(),
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )
    buys = result.fills_df.loc[
        result.fills_df["side"].astype(str).str.lower().eq("buy"),
        "stock_code",
    ].astype(str).tolist()
    assert buys == ["BBB.SZ"]
