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
    _build_board_time_cache_key,
    _build_board_time_series,
    build_board_time_cache_scope,
    clear_board_time_cache,
    create_board_time_cache,
    get_board_time_cache_size,
    get_board_time_series_cached,
)
from core.constants import COL_STOCK_CODE, COL_TRADE_DATE
from core.exceptions import DataValidationError
from core.market_timing import (
    clear_board_member_cache,
    _resolve_cached_timing_index_frame,
    align_timing_signal,
    apply_timing_filter,
    build_timing_cache_scope,
    clear_timing_cache,
    create_board_member_cache,
    create_index_timing_cache,
    get_all_board_codes,
    get_board_member_cache_size,
    get_board_members,
    get_timing_cache_size,
)


pytestmark = pytest.mark.unit


def setup_function() -> None:
    clear_timing_cache()
    clear_board_member_cache()
    clear_board_time_cache()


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

    apply_timing_filter(
        first_df,
        build_time_ok=build_time_ok,
        use_index_timing=True,
        apply_filter=True,
    )
    apply_timing_filter(
        second_df,
        build_time_ok=build_time_ok,
        use_index_timing=True,
        apply_filter=True,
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

    apply_timing_filter(
        first_df,
        build_time_ok=build_time_ok,
        use_index_timing=True,
        apply_filter=True,
    )
    apply_timing_filter(
        second_df,
        build_time_ok=build_time_ok,
        use_index_timing=True,
        apply_filter=True,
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

    first = _resolve_cached_timing_index_frame(build_time_ok, "AAA.SZ")
    first.loc[:, "time_ok"] = [False, False]
    second = _resolve_cached_timing_index_frame(build_time_ok, "BBB.SZ")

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

    _resolve_cached_timing_index_frame(build_time_ok, "AAA.SZ")
    _resolve_cached_timing_index_frame(build_time_ok, "BBB.SZ")

    assert seen_stock_codes == ["AAA.SZ", "BBB.SZ"]


def test_get_board_time_series_cached_coerces_string_flags() -> None:
    def build_board_time_ok(_board_code: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "board_time_ok": ["false", "1"],
            }
        )

    series = get_board_time_series_cached(build_board_time_ok, "BK001")

    assert series.tolist() == [False, True]


def test_build_board_time_series_accepts_time_ok_alias_and_keeps_last_duplicate() -> None:
    board_df = pd.DataFrame(
        {
            COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-02", "2024-01-03"]),
            "time_ok": ["false", "true", "0"],
        }
    )

    series = _build_board_time_series(board_df, board_code="BK001")

    assert series.index.tolist() == [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
    ]
    assert series.tolist() == [True, False]


def test_get_board_time_series_cached_rejects_invalid_flag_value() -> None:
    def build_board_time_ok(_board_code: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]),
                "board_time_ok": ["maybe"],
            }
        )

    with pytest.raises(DataValidationError, match="board_time_ok"):
        get_board_time_series_cached(build_board_time_ok, "BK001")


def test_get_board_time_series_cached_reuses_same_builder_and_board_code() -> None:
    seen_board_codes: list[str] = []

    def build_board_time_ok(board_code: str) -> pd.DataFrame:
        seen_board_codes.append(board_code)
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "board_time_ok": [True, False],
            }
        )

    first = get_board_time_series_cached(build_board_time_ok, "BK001")
    second = get_board_time_series_cached(build_board_time_ok, "BK001")

    assert seen_board_codes == ["BK001"]
    assert first is second


def test_get_board_time_series_cached_does_not_share_across_builder_functions() -> None:
    seen: list[tuple[str, str]] = []

    def build_board_time_ok_a(board_code: str) -> pd.DataFrame:
        seen.append(("a", board_code))
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]),
                "board_time_ok": [True],
            }
        )

    def build_board_time_ok_b(board_code: str) -> pd.DataFrame:
        seen.append(("b", board_code))
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]),
                "board_time_ok": [False],
            }
        )

    series_a = get_board_time_series_cached(build_board_time_ok_a, "BK001")
    series_b = get_board_time_series_cached(build_board_time_ok_b, "BK001")

    assert seen == [("a", "BK001"), ("b", "BK001")]
    assert series_a.tolist() == [True]
    assert series_b.tolist() == [False]


def test_build_board_time_cache_key_separates_backtest_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    import backtest.signal.board_cache as board_cache_module

    def build_board_time_ok(_board_code: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]),
                "board_time_ok": [True],
            }
        )

    monkeypatch.setattr(
        board_cache_module,
        "_load_get_config",
        lambda: (
            lambda: SimpleNamespace(
                backtest=SimpleNamespace(start_time="20240101", end_time="20240131", offset_days=5)
            )
        ),
    )
    first = _build_board_time_cache_key(build_board_time_ok, "BK001")

    monkeypatch.setattr(
        board_cache_module,
        "_load_get_config",
        lambda: (
            lambda: SimpleNamespace(
                backtest=SimpleNamespace(start_time="20240201", end_time="20240228", offset_days=5)
            )
        ),
    )
    second = _build_board_time_cache_key(build_board_time_ok, "BK001")

    assert first != second


def test_get_board_time_series_cached_reuses_same_window(monkeypatch: pytest.MonkeyPatch) -> None:
    import backtest.signal.board_cache as board_cache_module

    seen_board_codes: list[str] = []

    def build_board_time_ok(board_code: str) -> pd.DataFrame:
        seen_board_codes.append(board_code)
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "board_time_ok": [True, False],
            }
        )

    monkeypatch.setattr(
        board_cache_module,
        "_load_get_config",
        lambda: (
            lambda: SimpleNamespace(
                backtest=SimpleNamespace(start_time="20240101", end_time="20240131", offset_days=5)
            )
        ),
    )

    first = get_board_time_series_cached(build_board_time_ok, "BK001")
    second = get_board_time_series_cached(build_board_time_ok, "BK001")

    assert seen_board_codes == ["BK001"]
    assert first is second


def test_get_board_time_series_cached_separates_backtest_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    import backtest.signal.board_cache as board_cache_module

    seen_board_codes: list[str] = []

    def build_board_time_ok(board_code: str) -> pd.DataFrame:
        seen_board_codes.append(board_code)
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "board_time_ok": [True, False],
            }
        )

    monkeypatch.setattr(
        board_cache_module,
        "_load_get_config",
        lambda: (
            lambda: SimpleNamespace(
                backtest=SimpleNamespace(start_time="20240101", end_time="20240131", offset_days=5)
            )
        ),
    )
    get_board_time_series_cached(build_board_time_ok, "BK001")

    monkeypatch.setattr(
        board_cache_module,
        "_load_get_config",
        lambda: (
            lambda: SimpleNamespace(
                backtest=SimpleNamespace(start_time="20240201", end_time="20240228", offset_days=5)
            )
        ),
    )
    get_board_time_series_cached(build_board_time_ok, "BK001")

    assert seen_board_codes == ["BK001", "BK001"]


def test_timing_and_board_cache_scopes_can_be_explicit_without_loading_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import backtest.signal.board_cache as board_cache_module
    import core.market_timing as market_timing_module

    def _boom():
        raise AssertionError("global config should not be loaded")

    monkeypatch.setattr(market_timing_module, "_load_get_config", _boom)
    monkeypatch.setattr(board_cache_module, "_load_get_config", _boom)
    cfg = SimpleNamespace(backtest=SimpleNamespace(start_time="20240101", end_time="20240131", offset_days=5))
    seen_timing: list[str] = []
    seen_board: list[str] = []

    def build_time_ok(stock_code: str) -> pd.DataFrame:
        seen_timing.append(stock_code)
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]),
                "time_ok": [True],
            }
        )

    def build_board_time_ok(board_code: str) -> pd.DataFrame:
        seen_board.append(board_code)
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]),
                "board_time_ok": [True],
            }
        )

    apply_timing_filter(
        pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]),
                COL_STOCK_CODE: ["AAA.SZ"],
            }
        ),
        build_time_ok=build_time_ok,
        use_index_timing=True,
        apply_filter=True,
        cache_key_scope=build_timing_cache_scope(cfg),
    )
    get_board_time_series_cached(
        build_board_time_ok,
        "BK001",
        cache_key_scope=build_board_time_cache_scope(cfg),
    )

    assert seen_timing == ["AAA.SZ"]
    assert seen_board == ["BK001"]


def test_index_and_board_cache_can_be_isolated_per_call() -> None:
    timing_cache = create_index_timing_cache()
    board_cache = create_board_time_cache()

    def build_time_ok(_stock_code: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]),
                "time_ok": [True],
            }
        )

    def build_board_time_ok(_board_code: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]),
                "board_time_ok": [True],
            }
        )

    _resolve_cached_timing_index_frame(build_time_ok, "AAA.SZ", cache=timing_cache)
    get_board_time_series_cached(build_board_time_ok, "BK001", cache=board_cache)

    assert get_timing_cache_size(cache=timing_cache) == 1
    assert get_board_time_cache_size(cache=board_cache) == 1
    assert get_timing_cache_size() == 0
    assert get_board_time_cache_size() == 0


def test_board_member_cache_can_be_isolated_per_call(monkeypatch: pytest.MonkeyPatch) -> None:
    import core.market_timing as market_timing_module

    isolated_cache = create_board_member_cache()
    load_calls: list[str] = []

    def _fake_member_dict() -> dict[str, list[str]]:
        load_calls.append("called")
        return {"BK001": ["aaa.sz", "BBB.SZ"], "bk002": ["CCC.SZ"]}

    monkeypatch.setattr(market_timing_module, "_read_board_member_dict", _fake_member_dict)

    assert get_board_members("BK001", cache=isolated_cache) == {"AAA.SZ", "BBB.SZ"}
    assert get_all_board_codes(cache=isolated_cache) == ("BK001", "bk002")
    assert get_board_members("BK001", cache=isolated_cache) == {"AAA.SZ", "BBB.SZ"}
    assert load_calls == ["called"]
    assert get_board_member_cache_size(cache=isolated_cache) == {
        "member_dict_loaded": 1,
        "members_by_code": 1,
        "all_codes_loaded": 1,
    }
    assert get_board_member_cache_size() == {
        "member_dict_loaded": 0,
        "members_by_code": 0,
        "all_codes_loaded": 0,
    }
