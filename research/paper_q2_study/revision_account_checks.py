"""Human-checkable account examples executed against the frozen production core."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
STUDY = ROOT / "output/paper_q2_20261028"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=STUDY / "revision01/account_checks")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    protocol = json.loads((STUDY / "formal/protocol.json").read_text(encoding="utf-8"))
    core = STUDY / "software" / protocol["source"]["git_head"]
    if not core.is_dir():
        raise FileNotFoundError("the review archive's frozen core directory is required")
    sys.path.insert(0, str(core))
    os.chdir(core)
    os.environ["RUN_QUIET"] = "1"
    import numpy as np
    import pandas as pd
    from tests_support.broker_fixtures import make_broker_cfg, make_broker_spec, make_execution_policy
    from tests_support.panel_native_fixtures import run_broker_portfolio_from_frames

    from backtest.broker.engine import BrokerConfig, SimpleBroker
    from backtest.evaluation.assess_broker_projection import build_actual_trade_segments_from_broker

    dates = pd.bdate_range("2024-01-02", periods=4)
    codes = ["300001.SZ", "300002.SZ", "300003.SZ"]
    records = []

    def run_case(name, scores, replacement=False, reverse_input=False):
        destination = output / name
        destination.mkdir(exist_ok=True)
        cfg = make_broker_cfg(destination, max_single_position_pct=0.5, enable_no_trade_day=True)
        cfg.portfolio.initial_capital = 10000.0
        cfg.portfolio.lot_size = 100
        cfg.portfolio.cash_buffer_pct = 0.05
        cfg.portfolio.force_close_mode = "mark_to_market"
        cfg.transaction_cost = SimpleNamespace(
            enable=True,
            commission_rate=0.0003,
            min_commission=5.0,
            stamp_duty_rate=0.001,
            slippage_bps=5.0,
            include_buy_commission=True,
            include_sell_commission=True,
        )
        frames = {}
        for i, code in enumerate(codes):
            direction = ["buy", "", "", ""]
            if replacement and i == 0:
                direction[1] = "sell"
            if replacement and i == 2:
                direction = ["", "buy", "", ""]
            close = [10.0, 10.0, 10.0, [12.0, 9.0, 11.0][i]]
            frames[code] = pd.DataFrame(
                {
                    "trade_date": dates,
                    "stock_code": code,
                    "open": 10.0,
                    "high": np.maximum(10.0, close),
                    "low": np.minimum(10.0, close),
                    "close": close,
                    "pre_close": 10.0,
                    "volume": 1000000.0,
                    "direction": direction,
                }
            )
        signals = pd.DataFrame(
            {
                "trade_date": [dates[0], dates[0], dates[1] if replacement else dates[0]],
                "stock_code": codes,
                "direction": "buy",
                "score": scores,
            }
        )
        if reverse_input:
            signals = signals.iloc[::-1].reset_index(drop=True)
        result = run_broker_portfolio_from_frames(
            signals,
            dates,
            price_frames=frames,
            cfg=cfg,
            spec=make_broker_spec(),
            execution_policy=make_execution_policy(sell_timing="next_open", shift_t1_sell=True),
        )
        fills = result.fills_df
        daily = result.merged_df.sort_values("trade_date", kind="mergesort")
        segments = build_actual_trade_segments_from_broker(fills_df=fills)
        for label, frame in (("fills", fills), ("daily", daily), ("orders", result.orders_df), ("segments", segments)):
            frame.to_csv(destination / f"{label}.csv", index=False)
        actual = [(row.stock_code, row.side, int(row.qty)) for row in fills.itertuples()]
        if replacement:
            expected = [(codes[0], "buy", 400), (codes[1], "buy", 400), (codes[0], "sell", 400), (codes[2], "buy", 400)]
            # Adverse rounding to the CNY 0.01 quote tick makes 10.005 ->
            # 10.01 on buys and 9.995 -> 9.99 on sells.
            sale_cash = 400 * 9.99 - 5 - 400 * 9.99 * 0.001
            expected_cash = 10000 - 2 * 4009 + sale_cash - 4009
            expected_equity = expected_cash + 400 * 9 + 400 * 11
            expected_segment_returns = [sale_cash / 4009 - 1, 0.0, 0.0]
            assert pd.Timestamp(fills.iloc[2].trade_date) == dates[2]
            assert pd.Timestamp(fills.iloc[3].trade_date) == dates[2]
        else:
            chosen = [codes[i] for i in sorted(range(3), key=lambda i: (-scores[i], codes[i]))[:2]]
            expected = [(code, "buy", 400) for code in chosen]
            expected_cash = 1982.0
            end_quotes = dict(zip(codes, [12.0, 9.0, 11.0], strict=True))
            expected_equity = expected_cash + sum(400 * end_quotes[x] for x in chosen)
            expected_segment_returns = [0.0, 0.0]
        assert actual == expected, (name, actual, expected)
        np.testing.assert_allclose(daily.cash.iloc[-1], expected_cash, atol=1e-9, rtol=0)
        np.testing.assert_allclose(daily.equity.iloc[-1], expected_equity, atol=1e-9, rtol=0)
        np.testing.assert_allclose(segments["盈亏"].to_numpy(), expected_segment_returns, atol=1e-14, rtol=0)
        buy_orders = result.orders_df.loc[result.orders_df.side == "buy"]
        assert bool((buy_orders.reason == "partial_fill").any())
        assert all(pd.to_datetime(fills.trade_date) > dates[0])
        records.append(
            {
                "case": name,
                "status": "passed",
                "expected_fills": expected,
                "expected_final_cash": expected_cash,
                "expected_final_equity": expected_equity,
                "expected_segment_returns": expected_segment_returns,
                "actual_final_cash": float(daily.cash.iloc[-1]),
                "actual_final_equity": float(daily.equity.iloc[-1]),
                "coverage": [
                    "next_open",
                    "two_position_cash",
                    "minimum_commission",
                    "slippage",
                    "partial_fill",
                    "priority_and_code_tie",
                    "cost_segment_vs_market_equity",
                ]
                + (["sell_before_buy_same_open", "stamp_tax"] if replacement else []),
            }
        )

    run_case("two_positions_code_tie", [2, 2, 1])
    run_case("two_positions_reversed_rows", [2, 2, 1], reverse_input=True)
    run_case("priority_changes_selected_asset", [2, 1, 3])
    run_case("same_open_sale_funds_replacement", [2, 1, 3], replacement=True)
    costs = SimpleNamespace(enable=False)
    broker = SimpleBroker(BrokerConfig(initial_cash=10000, lot_size=100, enforce_t1=True), costs)
    broker.buy(trade_date="2024-01-02", stock_code=codes[0], price=10, qty=200)
    same_day = broker.sell(trade_date="2024-01-02", stock_code=codes[0], price=12, qty=200)
    assert same_day is None and broker.position_qty(codes[0]) == 200
    next_day = broker.sell(trade_date="2024-01-03", stock_code=codes[0], price=12, qty=100)
    assert next_day is not None and broker.position_qty(codes[0]) == 100
    fills = pd.DataFrame([asdict(fill) for fill in broker.fills])
    cost_segments = build_actual_trade_segments_from_broker(fills_df=fills)
    marked_segments = build_actual_trade_segments_from_broker(
        fills_df=fills, terminal_marks={codes[0]: ("2024-01-04", 15.0)}, require_terminal_marks=True
    )
    # Buy 200 for 2,000; partial sale 100 for 1,200; residual cost 1,000.
    np.testing.assert_allclose(cost_segments["盈亏"].iloc[0], 0.10, atol=1e-14)
    np.testing.assert_allclose(marked_segments["盈亏"].iloc[0], 0.35, atol=1e-14)
    assert broker.mark_to_market({codes[0]: 15}, "2024-01-04") == 10700
    records.append(
        {
            "case": "partial_exit_and_terminal_mark",
            "status": "passed",
            "default_segment_return": 0.10,
            "explicit_mark_segment_return": 0.35,
            "marked_account_equity": 10700,
            "same_day_sell_blocked": True,
            "scope": "direct broker and segment projection component",
        }
    )
    star = SimpleBroker(BrokerConfig(initial_cash=10000, lot_size=100), costs)
    assert star.buy(trade_date="2024-01-02", stock_code="688001.SH", price=10, qty=150) is None
    star_fill = star.buy(trade_date="2024-01-02", stock_code="688001.SH", price=10, qty=250)
    assert star_fill is not None and star_fill.qty == 250 and star.cash == 7500
    records.append(
        {
            "case": "star_market_quantity_override",
            "status": "passed",
            "configured_lot": 100,
            "below_minimum_request": 150,
            "below_minimum_filled": 0,
            "valid_requested_and_filled": 250,
            "final_cash": 7500,
        }
    )
    files = [
        "backtest/broker/runner.py",
        "backtest/broker/entry_execution.py",
        "backtest/broker/engine.py",
        "backtest/evaluation/assess_broker_projection.py",
        "backtest/engines/broker.py",
        "tests_support/panel_native_fixtures.py",
        "trading/lot_rules.py",
    ]
    report = {
        "role": "post_hoc_frozen_core_semantic_examples",
        "core_revision": protocol["source"].get("git_head"),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "source_sha256": {name: hashlib.sha256((core / name).read_bytes()).hexdigest() for name in files},
        "cases": records,
        "all_passed": all(x["status"] == "passed" for x in records),
        "limits": "Synthetic boundary examples; not an independent proof of all main-cohort account transitions.",
    }
    (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
