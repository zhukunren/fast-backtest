from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.context import create_prepared_context, prepare_backtest
from backtest.signal.board_cache import (
    _build_board_time_cache_key,
    _build_board_time_series,
    create_board_time_cache,
    get_board_time_cache_size,
    get_board_time_series_cached,
)
from config import get_config
from core.constants import COL_STOCK_CODE, COL_TRADE_DATE
from core.contracts.execution import get_execution_policy
from core.exceptions import DataValidationError
from core.market.timing import (
    _resolve_cached_timing_index_frame,
    apply_timing_filter,
    build_timing_cache_scope,
    create_board_member_cache,
    create_index_timing_cache,
    get_board_member_cache_size,
    get_timing_cache_size,
)
from data.timing_readers import get_all_board_codes, get_board_members
from strategies.api import load_strategy_descriptor

pytestmark = pytest.mark.unit


def _cfg():
    return SimpleNamespace(backtest=SimpleNamespace(start_time="20240101", end_time="20240131", offset_days=5))


def _timing_cache_scope() -> tuple[str, str, int]:
    return build_timing_cache_scope(_cfg())


def _board_cache_scope() -> tuple[str, str, int]:
    return build_timing_cache_scope(_cfg())


def test_get_board_time_series_cached_coerces_string_flags() -> None:
    def build_board_time_ok(_board_code: str) -> pd.DataFrame:
        return pd.DataFrame(
            {COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]), "board_time_ok": ["false", "1"]}
        )

    series = get_board_time_series_cached(
        build_board_time_ok, "BK001", cache=create_board_time_cache(), cache_key_scope=_board_cache_scope()
    )

    assert series.tolist() == [False, True]


def test_build_board_time_series_accepts_time_ok_alias_and_keeps_last_duplicate() -> None:
    board_df = pd.DataFrame(
        {COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-02", "2024-01-03"]), "time_ok": ["false", "true", "0"]}
    )

    series = _build_board_time_series(board_df, board_code="BK001")

    assert series.index.tolist() == [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]
    assert series.tolist() == [True, False]


def test_get_board_time_series_cached_rejects_invalid_flag_value() -> None:
    def build_board_time_ok(_board_code: str) -> pd.DataFrame:
        return pd.DataFrame({COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]), "board_time_ok": ["maybe"]})

    with pytest.raises(DataValidationError, match="board_time_ok"):
        get_board_time_series_cached(
            build_board_time_ok, "BK001", cache=create_board_time_cache(), cache_key_scope=_board_cache_scope()
        )


def test_get_board_time_series_cached_reuses_same_builder_and_board_code() -> None:
    seen_board_codes: list[str] = []

    def build_board_time_ok(board_code: str) -> pd.DataFrame:
        seen_board_codes.append(board_code)
        return pd.DataFrame(
            {COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]), "board_time_ok": [True, False]}
        )

    board_cache = create_board_time_cache()
    first = get_board_time_series_cached(
        build_board_time_ok, "BK001", cache=board_cache, cache_key_scope=_board_cache_scope()
    )
    second = get_board_time_series_cached(
        build_board_time_ok, "BK001", cache=board_cache, cache_key_scope=_board_cache_scope()
    )

    assert seen_board_codes == ["BK001"]
    assert first is second


def test_get_board_time_series_cached_does_not_share_across_builder_functions() -> None:
    seen: list[tuple[str, str]] = []

    def build_board_time_ok_a(board_code: str) -> pd.DataFrame:
        seen.append(("a", board_code))
        return pd.DataFrame({COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]), "board_time_ok": [True]})

    def build_board_time_ok_b(board_code: str) -> pd.DataFrame:
        seen.append(("b", board_code))
        return pd.DataFrame({COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]), "board_time_ok": [False]})

    board_cache = create_board_time_cache()
    series_a = get_board_time_series_cached(
        build_board_time_ok_a, "BK001", cache=board_cache, cache_key_scope=_board_cache_scope()
    )
    series_b = get_board_time_series_cached(
        build_board_time_ok_b, "BK001", cache=board_cache, cache_key_scope=_board_cache_scope()
    )

    assert seen == [("a", "BK001"), ("b", "BK001")]
    assert series_a.tolist() == [True]
    assert series_b.tolist() == [False]


def test_build_board_time_cache_key_separates_backtest_windows() -> None:
    def build_board_time_ok(_board_code: str) -> pd.DataFrame:
        return pd.DataFrame({COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]), "board_time_ok": [True]})

    first = _build_board_time_cache_key(build_board_time_ok, "BK001", cache_key_scope=("20240101", "20240131", 5))
    second = _build_board_time_cache_key(build_board_time_ok, "BK001", cache_key_scope=("20240201", "20240228", 5))

    assert first != second


def test_get_board_time_series_cached_reuses_same_window() -> None:
    seen_board_codes: list[str] = []

    def build_board_time_ok(board_code: str) -> pd.DataFrame:
        seen_board_codes.append(board_code)
        return pd.DataFrame(
            {COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]), "board_time_ok": [True, False]}
        )

    board_cache = create_board_time_cache()
    first = get_board_time_series_cached(
        build_board_time_ok, "BK001", cache=board_cache, cache_key_scope=_board_cache_scope()
    )
    second = get_board_time_series_cached(
        build_board_time_ok, "BK001", cache=board_cache, cache_key_scope=_board_cache_scope()
    )

    assert seen_board_codes == ["BK001"]
    assert first is second


def test_get_board_time_series_cached_separates_backtest_windows() -> None:
    seen_board_codes: list[str] = []

    def build_board_time_ok(board_code: str) -> pd.DataFrame:
        seen_board_codes.append(board_code)
        return pd.DataFrame(
            {COL_TRADE_DATE: pd.to_datetime(["2024-01-02", "2024-01-03"]), "board_time_ok": [True, False]}
        )

    board_cache = create_board_time_cache()
    get_board_time_series_cached(
        build_board_time_ok, "BK001", cache=board_cache, cache_key_scope=("20240101", "20240131", 5)
    )
    get_board_time_series_cached(
        build_board_time_ok, "BK001", cache=board_cache, cache_key_scope=("20240201", "20240228", 5)
    )

    assert seen_board_codes == ["BK001", "BK001"]


def test_timing_and_board_cache_scopes_are_explicit() -> None:
    cfg = SimpleNamespace(backtest=SimpleNamespace(start_time="20240101", end_time="20240131", offset_days=5))
    seen_timing: list[str] = []
    seen_board: list[str] = []

    def build_time_ok(stock_code: str) -> pd.DataFrame:
        seen_timing.append(stock_code)
        return pd.DataFrame({COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]), "time_ok": [True]})

    def build_board_time_ok(board_code: str) -> pd.DataFrame:
        seen_board.append(board_code)
        return pd.DataFrame({COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]), "board_time_ok": [True]})

    apply_timing_filter(
        pd.DataFrame({COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]), COL_STOCK_CODE: ["AAA.SZ"]}),
        build_time_ok=build_time_ok,
        use_index_timing=True,
        apply_filter=True,
        timing_cache=create_index_timing_cache(),
        cache_key_scope=build_timing_cache_scope(cfg),
    )
    get_board_time_series_cached(
        build_board_time_ok, "BK001", cache=create_board_time_cache(), cache_key_scope=build_timing_cache_scope(cfg)
    )

    assert seen_timing == ["AAA.SZ"]
    assert seen_board == ["BK001"]


def test_index_and_board_cache_can_be_isolated_per_call() -> None:
    timing_cache = create_index_timing_cache()
    board_cache = create_board_time_cache()

    def build_time_ok(_stock_code: str) -> pd.DataFrame:
        return pd.DataFrame({COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]), "time_ok": [True]})

    def build_board_time_ok(_board_code: str) -> pd.DataFrame:
        return pd.DataFrame({COL_TRADE_DATE: pd.to_datetime(["2024-01-02"]), "board_time_ok": [True]})

    _resolve_cached_timing_index_frame(
        build_time_ok, "AAA.SZ", cache=timing_cache, cache_key_scope=_timing_cache_scope()
    )
    get_board_time_series_cached(build_board_time_ok, "BK001", cache=board_cache, cache_key_scope=_board_cache_scope())

    assert get_timing_cache_size(cache=timing_cache) == 1
    assert get_board_time_cache_size(cache=board_cache) == 1


def test_board_member_cache_can_be_isolated_per_call() -> None:
    isolated_cache = create_board_member_cache({"BK001": ["aaa.sz", "BBB.SZ"], "bk002": ["CCC.SZ"]})

    assert get_board_members("BK001", cache=isolated_cache) == {"AAA.SZ", "BBB.SZ"}
    assert get_all_board_codes(cache=isolated_cache) == ("BK001", "bk002")
    assert get_board_members("BK001", cache=isolated_cache) == {"AAA.SZ", "BBB.SZ"}
    assert get_board_member_cache_size(cache=isolated_cache) == {
        "member_dict_loaded": 1,
        "members_by_code": 1,
        "all_codes_loaded": 1,
    }


@pytest.mark.parametrize(("use_timing", "require_member"), [(False, False), (True, False), (False, True), (True, True)])
def test_prepared_context_loads_board_members_only_if_required(monkeypatch, use_timing, require_member) -> None:
    from data import timing_readers

    def missing_members(_path: str | Path | None = None) -> dict:
        raise FileNotFoundError("test board member input is missing")

    monkeypatch.setattr(timing_readers, "read_board_member_dict", missing_members)
    cfg = get_config()
    descriptor = load_strategy_descriptor("strategy_library.builtin.offline_smoke")
    spec = replace(
        descriptor.spec,
        use_board_timing=use_timing,
        require_board_member=require_member,
        board_index_codes=("BK001",) if use_timing else (),
    )
    prepared = prepare_backtest(cfg=cfg, spec=spec, execution_policy=get_execution_policy(cfg))
    if require_member:
        with pytest.raises(FileNotFoundError, match="test board member input"):
            create_prepared_context(prepared)
        members = create_board_member_cache({"BK001": ["AAA.SZ"]})
        assert create_prepared_context(prepared, board_member_cache=members).board_member_cache is members
    else:
        assert get_all_board_codes(cache=create_prepared_context(prepared).board_member_cache) == ()
