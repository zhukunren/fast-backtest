from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.signal.board_cache import (
    build_board_time_cache_scope,
)
from core.constants import COL_STOCK_CODE, COL_TRADE_DATE
from core.market_timing import (
    _resolve_cached_timing_index_frame,
    align_timing_signal,
    apply_timing_filter,
    build_timing_cache_scope,
    create_index_timing_cache,
)


pytestmark = pytest.mark.unit


def _cfg():
    return SimpleNamespace(backtest=SimpleNamespace(start_time="20240101", end_time="20240131", offset_days=5))


def _timing_cache_scope() -> tuple[str, str, int]:
    return build_timing_cache_scope(_cfg())


def _board_cache_scope() -> tuple[str, str, int]:
    return build_board_time_cache_scope(_cfg())


def test_align_timing_signal_coerces_string_flags() -> None:
    df = pd.DataFrame({COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"])})
    timing_ok = pd.Series(["false", "1"], index=df.index)

    aligned = align_timing_signal(timing_ok, df)

    assert aligned.tolist() == [False, True]


def test_apply_timing_filter_coerces_string_flags_from_strategy_frame() -> None:
    df = pd.DataFrame(
        {
            COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
            COL_STOCK_CODE: ["AAA.SZ", "AAA.SZ"],
        }
    )

    def build_time_ok(_stock_code: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "time_ok": ["0", "true"],
            }
        )

    timing_ok = apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=True,
        apply_filter=True,
        timing_cache=create_index_timing_cache(),
        cache_key_scope=_timing_cache_scope(),
    )

    assert timing_ok.tolist() == [False, True]
    assert df["time_ok"].tolist() == [False, True]


def test_apply_timing_filter_rejects_invalid_precomputed_flag_value() -> None:
    df = pd.DataFrame(
        {
            COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]),
            COL_STOCK_CODE: ["AAA.SZ"],
        }
    )

    def build_time_ok(_stock_code: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]),
                "time_ok": ["maybe"],
            }
        )

    with pytest.raises(ValueError, match="time_ok"):
        apply_timing_filter(
            df,
            build_time_ok=build_time_ok,
            use_index_timing=True,
            apply_filter=True,
            timing_cache=create_index_timing_cache(),
            cache_key_scope=_timing_cache_scope(),
        )


def test_apply_timing_filter_keeps_last_duplicate_trade_date_value() -> None:
    df = pd.DataFrame(
        {
            COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
            COL_STOCK_CODE: ["AAA.SZ", "AAA.SZ"],
        }
    )

    def build_time_ok(_stock_code: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-02", "2024-01-03"]),
                "time_ok": ["false", "true", "0"],
            }
        )

    timing_ok = apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=True,
        apply_filter=True,
        timing_cache=create_index_timing_cache(),
        cache_key_scope=_timing_cache_scope(),
    )

    assert timing_ok.tolist() == [True, False]
    assert df["time_ok"].tolist() == [True, False]


def test_apply_timing_filter_reuses_cache_across_stocks_by_default() -> None:
    first_df = pd.DataFrame(
        {
            COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
            COL_STOCK_CODE: ["AAA.SZ", "AAA.SZ"],
        }
    )
    second_df = pd.DataFrame(
        {
            COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
            COL_STOCK_CODE: ["BBB.SZ", "BBB.SZ"],
        }
    )
    seen_stock_codes: list[str] = []

    def build_time_ok(stock_code: str) -> pd.DataFrame:
        seen_stock_codes.append(stock_code)
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "time_ok": [True, False],
            }
        )

    timing_cache = create_index_timing_cache()
    apply_timing_filter(
        first_df,
        build_time_ok=build_time_ok,
        use_index_timing=True,
        apply_filter=True,
        timing_cache=timing_cache,
        cache_key_scope=_timing_cache_scope(),
    )
    apply_timing_filter(
        second_df,
        build_time_ok=build_time_ok,
        use_index_timing=True,
        apply_filter=True,
        timing_cache=timing_cache,
        cache_key_scope=_timing_cache_scope(),
    )

    assert seen_stock_codes == ["AAA.SZ"]


def test_apply_timing_filter_can_opt_into_per_stock_cache() -> None:
    first_df = pd.DataFrame(
        {
            COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
            COL_STOCK_CODE: ["AAA.SZ", "AAA.SZ"],
        }
    )
    second_df = pd.DataFrame(
        {
            COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
            COL_STOCK_CODE: ["BBB.SZ", "BBB.SZ"],
        }
    )
    seen_stock_codes: list[str] = []

    def build_time_ok(stock_code: str) -> pd.DataFrame:
        seen_stock_codes.append(stock_code)
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "time_ok": [True, False],
            }
        )

    build_time_ok._timing_cache_by_stock = True  # type: ignore[attr-defined]

    timing_cache = create_index_timing_cache()
    apply_timing_filter(
        first_df,
        build_time_ok=build_time_ok,
        use_index_timing=True,
        apply_filter=True,
        timing_cache=timing_cache,
        cache_key_scope=_timing_cache_scope(),
    )
    apply_timing_filter(
        second_df,
        build_time_ok=build_time_ok,
        use_index_timing=True,
        apply_filter=True,
        timing_cache=timing_cache,
        cache_key_scope=_timing_cache_scope(),
    )

    assert seen_stock_codes == ["AAA.SZ", "BBB.SZ"]
def test_resolve_cached_timing_index_frame_returns_detached_copy() -> None:
    seen_stock_codes: list[str] = []

    def build_time_ok(stock_code: str) -> pd.DataFrame:
        seen_stock_codes.append(stock_code)
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "time_ok": [True, False],
            }
        )

    timing_cache = create_index_timing_cache()
    first = _resolve_cached_timing_index_frame(
        build_time_ok,
        "AAA.SZ",
        cache=timing_cache,
        cache_key_scope=_timing_cache_scope(),
    )
    first.loc[:, "time_ok"] = [False, False]
    second = _resolve_cached_timing_index_frame(
        build_time_ok,
        "BBB.SZ",
        cache=timing_cache,
        cache_key_scope=_timing_cache_scope(),
    )

    assert seen_stock_codes == ["AAA.SZ"]
    assert second["time_ok"].tolist() == [True, False]


def test_resolve_cached_timing_index_frame_can_opt_into_per_stock_cache() -> None:
    seen_stock_codes: list[str] = []

    def build_time_ok(stock_code: str) -> pd.DataFrame:
        seen_stock_codes.append(stock_code)
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "time_ok": [True, False],
            }
        )

    build_time_ok._timing_cache_by_stock = True  # type: ignore[attr-defined]

    timing_cache = create_index_timing_cache()
    _resolve_cached_timing_index_frame(
        build_time_ok,
        "AAA.SZ",
        cache=timing_cache,
        cache_key_scope=_timing_cache_scope(),
    )
    _resolve_cached_timing_index_frame(
        build_time_ok,
        "BBB.SZ",
        cache=timing_cache,
        cache_key_scope=_timing_cache_scope(),
    )

    assert seen_stock_codes == ["AAA.SZ", "BBB.SZ"]
