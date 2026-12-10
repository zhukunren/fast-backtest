import sys
from pathlib import Path

import pandas as pd
import pytest

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from backtest.netvalue.positions import add_position_and_returns, add_position_and_returns_close
from config import get_config
from core.contracts.execution import get_execution_policy
from core.exceptions import DataValidationError

pytestmark = pytest.mark.unit


def _assert_same_order(df_in, df_out, label):
    if df_in["stock_code"].tolist() != df_out["stock_code"].tolist():
        raise AssertionError(f"{label}: stock_code order changed")
    if pd.to_datetime(df_in["trade_date"]).tolist() != pd.to_datetime(df_out["trade_date"]).tolist():
        raise AssertionError(f"{label}: trade_date order changed")


def main():
    df = pd.DataFrame(
        {
            "trade_date": ["2024-05-06", "2024-05-06", "2024-05-07"],
            "stock_code": ["AAA.SZ", "BBB.SZ", "AAA.SZ"],
            "open": [10.0, 20.0, 10.5],
            "close": [10.2, 19.8, 10.7],
            "high": [10.3, 20.1, 10.9],
            "low": [9.9, 19.5, 10.4],
            # Ordering alone does not authorize a cross-security position.
            "direction": ["", "", ""],
        }
    )

    cfg = get_config()
    policy = get_execution_policy(cfg)
    out_close = add_position_and_returns_close(df, execution_policy=policy, cfg=cfg)
    _assert_same_order(df, out_close, "add_position_and_returns_close")

    out_open = add_position_and_returns(df, apply_costs=False, cfg=cfg)
    _assert_same_order(df, out_open, "add_position_and_returns")

    invalid = df.assign(direction=["buy", "sell", ""])
    with pytest.raises(DataValidationError, match="stock_code mismatch"):
        add_position_and_returns(invalid, apply_costs=False, cfg=cfg)

    print("[OK] segment order preserved")


def test_segment_order_preserved():
    main()


if __name__ == "__main__":
    main()
