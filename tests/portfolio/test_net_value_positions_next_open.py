import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.netvalue.positions import _prepare_trade_frame, add_position_and_returns
from core.exceptions import ConfigurationError
from tests.support.broker_fixtures import make_execution_policy_cfg

pytestmark = pytest.mark.unit


def main():
    df = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06"],
            "stock_code": ["AAA.SZ"] * 5,
            "open": [10.0, 11.0, 12.0, 11.0, 10.0],
            "close": [10.0, 12.0, 11.0, 12.0, 10.0],
            "high": [10.5, 12.5, 12.2, 12.1, 10.2],
            "low": [9.8, 10.8, 10.9, 10.7, 9.9],
            "direction": ["buy", "", "sell", "", ""],
        }
    )

    out = add_position_and_returns(df, apply_costs=False, cfg=make_execution_policy_cfg())

    expected_positions = np.array([0, 1, 1, 0, 0], dtype=int)
    expected_daily = np.array([0.0, 12.0 / 11.0 - 1.0, 11.0 / 12.0 - 1.0, 0.0, 0.0], dtype="float64")
    expected_nv = np.array([1.0, 12.0 / 11.0, 1.0, 1.0, 1.0], dtype="float64")

    if not np.array_equal(out["position"].to_numpy(dtype=int), expected_positions):
        raise AssertionError(f"position mismatch: {out['position'].tolist()} vs {expected_positions.tolist()}")
    if not np.allclose(out["daily_return"].to_numpy(dtype="float64"), expected_daily, rtol=1e-12, atol=1e-12):
        raise AssertionError("daily_return mismatch")
    if not np.allclose(out["net_value"].to_numpy(dtype="float64"), expected_nv, rtol=1e-12, atol=1e-12):
        raise AssertionError("net_value mismatch")

    print("[OK] net_value next_open semantics")


def test_net_value_positions_next_open():
    main()


def test_next_open_requires_constraints_even_when_costs_are_disabled():
    with pytest.raises(ConfigurationError, match="cfg"):
        add_position_and_returns(pd.DataFrame(), apply_costs=False)


def test_prepare_trade_frame_keeps_trailing_empty_dates_after_sort():
    df = pd.DataFrame(
        {
            "trade_date": ["2024-01-03", "2024-01-01", "2024-01-04"],
            "stock_code": ["AAA.SZ"] * 3,
            "open": [11.0, 10.0, np.nan],
            "close": [11.0, 10.0, np.nan],
            "high": [11.0, 10.0, np.nan],
            "low": [11.0, 10.0, np.nan],
            "direction": ["", "buy", ""],
        }
    )

    out = _prepare_trade_frame(df)

    assert out["trade_date"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-01", "2024-01-03", "2024-01-04"]


if __name__ == "__main__":
    main()
