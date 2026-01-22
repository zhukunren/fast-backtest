from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.schema import normalize_signal_frame, normalize_trade_output


def main() -> int:
    df = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": [" 000001.SZ ", "000001.SZ"],
            "direction": ["BUY", "sell"],
            "score": [1.0, 2.0],
        }
    )
    norm = normalize_trade_output(df, sort_spec=["-score"])
    if norm["direction"].iloc[0] != "buy":
        print("[FAIL] direction normalization failed")
        return 1
    if norm["stock_code"].iloc[0] != "000001.SZ":
        print("[FAIL] stock_code normalization failed")
        return 1

    bad = pd.DataFrame(
        {
            "trade_date": ["2024-01-02"],
            "stock_code": ["000001.SZ"],
            "direction": ["HOLD"],
        }
    )
    try:
        normalize_signal_frame(bad)
    except Exception:
        print("[OK] schema rejects invalid direction")
        return 0

    print("[FAIL] schema should reject invalid direction")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
