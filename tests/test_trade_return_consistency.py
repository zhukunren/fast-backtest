import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.net_value_positions import add_position_and_returns, add_position_and_returns_cash
from core.constants import DIRECTION_BUY, DIRECTION_SELL


def _make_df():
    return pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03", "2024-01-04"],
            "stock_code": ["AAA.SZ"] * 3,
            "open": [10.0, 11.0, 12.0],
            "close": [10.0, 12.0, 11.0],
            "high": [10.5, 12.5, 12.2],
            "low": [9.8, 10.8, 10.9],
            "direction": [DIRECTION_BUY, DIRECTION_SELL, ""],
            "volume": [1000, 1000, 1000],
        }
    )


def _fake_cfg():
    portfolio = SimpleNamespace(
        lot_size=1,
        cash_buffer_pct=0.0,
        allow_partial_fill=True,
        initial_capital=1000.0,
        engine="slot",
        max_gross_exposure=1.0,
        max_single_position_pct=1.0,
    )
    trade_constraints = SimpleNamespace(
        enable_no_trade_day=False,
        enable_limit=False,
        enable_volume_limit=False,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
        max_participation_rate=1.0,
    )
    transaction_cost = SimpleNamespace(
        enable=False,
        commission_rate=0.0,
        stamp_duty_rate=0.0,
        slippage_bps=0.0,
        min_commission=0.0,
        include_buy_commission=True,
        include_sell_commission=True,
    )
    performance = SimpleNamespace(net_value_jit=False)
    run = SimpleNamespace(exec_sell_timing="next_open", exec_allow_intraday=False, exec_shift_t1=False)
    return SimpleNamespace(
        portfolio=portfolio,
        trade_constraints=trade_constraints,
        transaction_cost=transaction_cost,
        performance=performance,
        run=run,
    )


def main():
    df = _make_df()
    out = add_position_and_returns(df, apply_costs=False)
    if "trade_return" not in out.columns:
        raise AssertionError("trade_return missing for next_open")
    if not np.isclose(out["trade_return"].iloc[2], 12.0 / 11.0 - 1.0):
        raise AssertionError(f"unexpected trade_return: {out['trade_return'].tolist()}")

    cfg = _fake_cfg()
    policy = SimpleNamespace(sell_timing="next_open", allow_intraday=False)
    with patch("backtest.net_value_positions.get_config", return_value=cfg):
        out_cash = add_position_and_returns_cash(
            df,
            initial_capital=1000.0,
            execution_policy=policy,
        )
    if "trade_return" not in out_cash.columns:
        raise AssertionError("trade_return missing for cash")
    if not np.isclose(out_cash["trade_return"].iloc[2], 12.0 / 11.0 - 1.0):
        raise AssertionError(f"unexpected cash trade_return: {out_cash['trade_return'].tolist()}")

    print("[OK] trade_return consistency")


if __name__ == "__main__":
    main()
