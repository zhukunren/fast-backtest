from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.constants import LIMIT_UP_PCT_ST, LIMIT_UP_PERCENT_ST
from trading.market_rules import (
    infer_limit_pct,
    infer_limit_percent_series,
    is_st_stock,
    limit_price,
    register_st_codes,
    round_price_to_tick,
    resolve_main_limit_percent,
)


def test_infer_limit_pct_with_stock_name() -> None:
    up, down = infer_limit_pct(
        "000725.SZ",
        base_up_pct=0.098,
        base_down_pct=0.098,
        stock_name="ST京东方A",
    )
    assert np.isclose(up, LIMIT_UP_PCT_ST)
    assert np.isclose(down, LIMIT_UP_PCT_ST)


def test_infer_limit_series_with_name_fallback() -> None:
    register_st_codes(set())
    code_series = pd.Series(["000001.SZ", "000002.SZ"])
    name_series = pd.Series(["平安银行", "*ST测试"])
    out = infer_limit_percent_series(
        code_series,
        base_main_pct=9.8,
        name_series=name_series,
    )
    assert np.isclose(float(out.iloc[0]), 9.8)
    assert np.isclose(float(out.iloc[1]), LIMIT_UP_PERCENT_ST)


def test_infer_limit_series_with_registered_codes() -> None:
    register_st_codes({"000001.SZ"})
    code_series = pd.Series(["000001.SZ", "000002.SZ"])
    out = infer_limit_percent_series(code_series, base_main_pct=9.8)
    assert np.isclose(float(out.iloc[0]), LIMIT_UP_PERCENT_ST)
    assert np.isclose(float(out.iloc[1]), 9.8)


def test_resolve_main_limit_percent_accepts_injected_config_loader() -> None:
    cfg = SimpleNamespace(trade_constraints=SimpleNamespace(limit_up_pct=0.123))

    assert np.isclose(resolve_main_limit_percent(cfg=cfg), 12.3)


def test_limit_price_rounds_to_a_share_tick() -> None:
    assert np.isclose(limit_price(10.03, 0.1, side="up"), 11.03)
    assert np.isclose(limit_price(10.03, 0.1, side="down"), 9.03)


def test_round_price_to_tick_supports_adverse_slippage_rounding() -> None:
    assert np.isclose(round_price_to_tick(10.001, mode="up"), 10.01)
    assert np.isclose(round_price_to_tick(10.009, mode="down"), 10.00)


def test_st_registry_is_isolated_between_concurrent_contexts() -> None:
    register_st_codes(set())

    def _register_and_check(code: str, other: str) -> tuple[bool, bool]:
        register_st_codes({code})
        return is_st_stock(code), is_st_stock(other)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(_register_and_check, "000001.SZ", "000002.SZ")
        second = executor.submit(_register_and_check, "000002.SZ", "000001.SZ")

    assert first.result() == (True, False)
    assert second.result() == (True, False)
    assert is_st_stock("000001.SZ") is False
    assert is_st_stock("000002.SZ") is False


def main() -> int:
    try:
        test_infer_limit_pct_with_stock_name()
        test_infer_limit_series_with_name_fallback()
        test_infer_limit_series_with_registered_codes()
        test_limit_price_rounds_to_a_share_tick()
        test_round_price_to_tick_supports_adverse_slippage_rounding()
        print("[OK] market rules")
        return 0
    except AssertionError as e:
        print(f"[FAIL] market rules: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
