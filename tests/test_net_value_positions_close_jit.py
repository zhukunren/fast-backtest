from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pytest

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.netvalue import positions as nvp
from backtest.netvalue.positions import add_position_and_returns_close, add_position_and_returns_close_jit
from config import get_config
from core.constants import DIRECTION_BUY, DIRECTION_SELL


pytestmark = pytest.mark.unit


def _make_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": [
                "2024-01-02",
                "2024-01-03",
                "2024-01-04",
                "2024-01-05",
                "2024-01-08",
                "2024-01-09",
                "2024-01-10",
            ],
            "stock_code": ["AAA.SZ"] * 7,
            "open": [10.0, 11.0, 10.5, 12.0, 11.0, 10.8, 11.2],
            "close": [10.2, 11.5, 10.0, 11.8, 10.7, 11.0, 11.3],
            "direction": [
                DIRECTION_BUY.upper(),
                "",
                DIRECTION_SELL.upper(),
                DIRECTION_BUY,
                "",
                DIRECTION_SELL,
                "",
            ],
        }
    )


def _assert_allclose(a: np.ndarray, b: np.ndarray, name: str) -> None:
    if not np.allclose(a, b, rtol=1e-10, atol=1e-12, equal_nan=True):
        raise AssertionError(f"{name} mismatch: {a} vs {b}")


def main() -> None:
    if not getattr(nvp, "_NUMBA_AVAILABLE", False):
        print("[SKIP] numba not available")
        return

    df = _make_df()
    cfg = get_config()
    policy = type("Policy", (), {"sell_timing": "signal_close", "allow_intraday": False})()

    out_py = add_position_and_returns_close(df, execution_policy=policy, apply_costs=False, cfg=cfg)
    out_jit = add_position_and_returns_close_jit(df, allow_intraday=False)

    if len(out_py) != len(out_jit):
        raise AssertionError(f"length mismatch: {len(out_py)} vs {len(out_jit)}")

    _assert_allclose(out_py["position"].to_numpy(), out_jit["position"].to_numpy(), "position")
    _assert_allclose(out_py["buy_price"].to_numpy(), out_jit["buy_price"].to_numpy(), "buy_price")
    _assert_allclose(out_py["sell_price"].to_numpy(), out_jit["sell_price"].to_numpy(), "sell_price")
    _assert_allclose(out_py["daily_return"].to_numpy(), out_jit["daily_return"].to_numpy(), "daily_return")
    _assert_allclose(out_py["net_value"].to_numpy(), out_jit["net_value"].to_numpy(), "net_value")
    _assert_allclose(out_py["trade_return"].to_numpy(), out_jit["trade_return"].to_numpy(), "trade_return")

    dir_py = out_py["direction"].astype(str).tolist()
    dir_jit = out_jit["direction"].astype(str).tolist()
    if dir_py != dir_jit:
        raise AssertionError(f"direction mismatch: {dir_py} vs {dir_jit}")

    print("[OK] net_value_positions_close_jit")


def test_net_value_positions_close_jit():
    main()


if __name__ == "__main__":
    main()
