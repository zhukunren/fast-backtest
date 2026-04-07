from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.dataframe_schema import normalize_price_frame, normalize_signal_frame, normalize_trade_output


def main() -> int:
    df = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": [" 000001.SZ ", "000001.SZ"],
            "direction": ["BUY", "sell"],
            "score": [1.0, 2.0],
            "buy_signal_raw": [True, False],
            "sell_signal_raw": [False, True],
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
            "buy_signal_raw": [False],
            "sell_signal_raw": [False],
        }
    )
    try:
        normalize_signal_frame(bad)
    except Exception:
        print("[OK] schema rejects invalid direction")
    else:
        print("[FAIL] schema should reject invalid direction")
        return 1

    # missing raw columns
    bad_raw = pd.DataFrame(
        {
            "trade_date": ["2024-01-02"],
            "stock_code": ["000001.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    try:
        normalize_trade_output(bad_raw, sort_spec=["-score"])
    except Exception:
        print("[OK] trade_output rejects missing RAW columns")
    else:
        print("[FAIL] trade_output should reject missing RAW columns")
        return 1

    price_df = pd.DataFrame(
        {
            "TRADE_DATE": ["2024-01-02", "2024-01-03"],
            "STOCK_CODE": ["000001.SZ", "000001.SZ"],
            "OPEN": [1.0, 2.0],
            "HIGH": [1.1, 2.1],
            "LOW": [0.9, 1.9],
            "CLOSE": [1.05, 2.05],
            "direction": [None, "buy"],
        }
    )
    norm_price = normalize_price_frame(price_df, stock_code="000001.SZ", source="test")
    if list(norm_price.columns) != ["trade_date", "stock_code", "open", "close", "high", "low", "direction"]:
        print("[FAIL] normalize_price_frame columns mismatch")
        return 1
    if norm_price["direction"].iloc[0] != "":
        print("[FAIL] normalize_price_frame direction normalization failed")
        return 1

    print("[OK] schema checks passed")
    return 0


def test_normalize_trade_output_coerces_board_time_ok_when_apply_now() -> None:
    df = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": ["000001.SZ", "000001.SZ"],
            "direction": ["buy", "buy"],
            "score": [1.0, 2.0],
            "buy_signal_raw": [True, False],
            "sell_signal_raw": [False, True],
            "board_time_ok": ["0", "true"],
        }
    )

    norm = normalize_trade_output(
        df,
        sort_spec=["-score"],
        apply_timing_in_trade_function=True,
        use_board_timing=True,
    )

    assert norm["board_time_ok"].tolist() == [False, True]


def test_normalize_trade_output_rejects_invalid_board_time_ok_when_apply_now() -> None:
    df = pd.DataFrame(
        {
            "trade_date": ["2024-01-02"],
            "stock_code": ["000001.SZ"],
            "direction": ["buy"],
            "score": [1.0],
            "buy_signal_raw": [True],
            "sell_signal_raw": [False],
            "board_time_ok": ["maybe"],
        }
    )

    with pytest.raises(Exception, match="board_time_ok"):
        normalize_trade_output(
            df,
            sort_spec=["-score"],
            apply_timing_in_trade_function=True,
            use_board_timing=True,
        )


if __name__ == "__main__":
    raise SystemExit(main())
