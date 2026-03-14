import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.broker.plan import build_trade_plan
from core.global_store import create_store
from core.constants import DIRECTION_BUY, DIRECTION_SELL


def _make_price_df():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]).tz_localize(None)
    return pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": ["AAA.SZ"] * len(dates),
            "open": [10.0, 11.0, 12.0],
            "high": [10.5, 11.5, 12.5],
            "low": [9.8, 10.8, 11.8],
            "close": [10.2, 11.2, 12.2],
            "direction": [DIRECTION_BUY, DIRECTION_SELL, ""],
        }
    )


def _run_case(*, sell_timing: str, expected_exit_date: str, expected_exit_type: str) -> None:
    store = create_store()
    price_df = _make_price_df()
    signal_df = pd.DataFrame(
        {
            "trade_date": [price_df.loc[0, "trade_date"]],
            "stock_code": ["AAA.SZ"],
        }
    )
    trade_days = price_df["trade_date"].tolist()
    cfg = SimpleNamespace(
        run=SimpleNamespace(fast_pipeline=True),
        paths=SimpleNamespace(stock_data=Path(".")),
    )
    policy = SimpleNamespace(sell_timing=sell_timing)

    with patch("backtest.broker.plan.load_price_df", return_value=price_df):
        plans = build_trade_plan(
            signal_df,
            trade_days=trade_days,
            store=store,
            execution_policy=policy,
            cfg=cfg,
        )

    if len(plans) != 1:
        raise AssertionError(f"expected 1 plan, got {len(plans)}")
    plan = plans[0]
    if str(plan.entry_date.date()) != "2024-01-03":
        raise AssertionError(f"entry_date mismatch: {plan.entry_date}")
    if str(plan.exit_date.date()) != expected_exit_date:
        raise AssertionError(f"exit_date mismatch: {plan.exit_date}")
    if plan.exit_price_type != expected_exit_type:
        raise AssertionError(f"exit_price_type mismatch: {plan.exit_price_type}")


def main():
    _run_case(sell_timing="signal_close", expected_exit_date="2024-01-03", expected_exit_type="close")
    _run_case(sell_timing="next_open", expected_exit_date="2024-01-04", expected_exit_type="open")
    print("[OK] broker_plan basic")


if __name__ == "__main__":
    main()
