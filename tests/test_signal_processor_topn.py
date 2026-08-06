from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.panel_native import (
    ColumnStore,
    PricePanel,
    resolve_board_keep_mask,
    resolve_index_timing_mask,
    select_topn_rows,
)
from backtest.signal.board_cache import create_board_time_cache
from core.exceptions import ConfigurationError, DataValidationError
from core.market_timing import create_board_member_cache, create_index_timing_cache


pytestmark = pytest.mark.integration


def _cfg(*, candidate_factor: float = 1.0) -> SimpleNamespace:
    return SimpleNamespace(
        run=SimpleNamespace(topn_candidate_factor=candidate_factor),
        backtest=SimpleNamespace(
            start_time="20240101",
            end_time="20240131",
            offset_days=0,
        ),
    )


def _spec(
    *,
    top_n: int = 2,
    use_board_timing: bool = False,
    require_board_member: bool = False,
    board_index_codes: tuple[str, ...] = (),
) -> SimpleNamespace:
    return SimpleNamespace(
        sort_spec=(("score", False),),
        top_n=top_n,
        use_board_timing=use_board_timing,
        require_board_member=require_board_member,
        board_index_codes=board_index_codes,
    )


def _panel(**extra_columns: list[object]) -> tuple[PricePanel, ColumnStore]:
    payload: dict[str, object] = {
        "trade_date": pd.to_datetime(
            ["2024-01-02", "2024-01-03", "2024-01-02", "2024-01-03"]
        ),
        "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"],
        "open": [10.0, 10.1, 20.0, 20.1],
        "high": [10.2, 10.3, 20.2, 20.3],
        "low": [9.9, 10.0, 19.9, 20.0],
        "close": [10.1, 10.2, 20.1, 20.2],
        "volume": [1000.0, 1000.0, 2000.0, 2000.0],
        "score": [10.0, 1.0, 7.0, 2.0],
    }
    payload.update(extra_columns)
    panel = PricePanel.from_frame(pd.DataFrame(payload))
    return panel, ColumnStore(panel)


def test_panel_native_topn_orders_each_date_without_frame_concat() -> None:
    panel, store = _panel()

    candidates, selected, diagnostics = select_topn_rows(
        panel,
        store,
        np.arange(panel.row_count, dtype=np.int64),
        spec=_spec(),
        cfg=_cfg(),
    )

    assert candidates.tolist() == [0, 2, 3, 1]
    assert selected.tolist() == [0, 2, 3, 1]
    assert diagnostics["daily_counts"] == ((0, 2, 2, 2), (1, 2, 2, 2))


def test_panel_native_topn_rejects_candidate_factor_below_one() -> None:
    panel, store = _panel()

    with pytest.raises(DataValidationError, match="finite and >= 1.0"):
        select_topn_rows(
            panel,
            store,
            np.arange(panel.row_count, dtype=np.int64),
            spec=_spec(top_n=1),
            cfg=_cfg(candidate_factor=0.5),
        )


@pytest.mark.parametrize(
    "score",
    [
        [True, False, True, False],
        ["10.0", "1.0", "7.0", "2.0"],
    ],
)
def test_panel_native_topn_rejects_non_numeric_sort_columns(score: list[object]) -> None:
    panel, store = _panel(score=score)

    with pytest.raises(DataValidationError, match="TopN sort column 'score'"):
        select_topn_rows(
            panel,
            store,
            np.arange(panel.row_count, dtype=np.int64),
            spec=_spec(top_n=1),
            cfg=_cfg(),
        )


def test_index_timing_reuses_precomputed_aligned_column() -> None:
    panel, store = _panel(time_ok=["true", "false", "1", "0"])

    mask = resolve_index_timing_mask(
        panel,
        store,
        strategy=SimpleNamespace(),
        cfg=_cfg(),
        timing_cache=create_index_timing_cache(),
    )

    assert mask.tolist() == [True, False, True, False]
    assert mask.flags.writeable is False


def test_index_timing_uses_explicit_strategy_and_aligns_by_date() -> None:
    panel, store = _panel()

    class _TimingStrategy:
        @staticmethod
        def build_time_ok(_code: str) -> pd.DataFrame:
            return pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                    "time_ok": [True, False],
                }
            )

    mask = resolve_index_timing_mask(
        panel,
        store,
        strategy=_TimingStrategy(),
        cfg=_cfg(),
        timing_cache=create_index_timing_cache(),
    )

    assert mask.tolist() == [True, False, True, False]


def test_board_timing_reuses_single_precomputed_flag() -> None:
    panel, store = _panel(board_time_ok=["1", "0", "true", "false"])

    mask = resolve_board_keep_mask(
        panel,
        store,
        spec=_spec(use_board_timing=True, board_index_codes=("BK001",)),
        strategy=SimpleNamespace(),
        cfg=_cfg(),
        board_time_cache=None,
        board_member_cache=None,
    )

    assert mask.tolist() == [True, False, True, False]


def test_board_timing_rejects_multi_board_precomputed_flag_without_builder() -> None:
    panel, store = _panel(board_time_ok=[True] * 4)

    with pytest.raises(DataValidationError, match="多板块配置"):
        resolve_board_keep_mask(
            panel,
            store,
            spec=_spec(
                use_board_timing=True,
                board_index_codes=("BK001", "BK002"),
            ),
            strategy=SimpleNamespace(),
            cfg=_cfg(),
            board_time_cache=create_board_time_cache(),
            board_member_cache=None,
        )


def test_board_timing_rejects_all_board_mode_without_member_filter() -> None:
    panel, store = _panel()

    with pytest.raises(ConfigurationError, match="board_index_codes"):
        resolve_board_keep_mask(
            panel,
            store,
            spec=_spec(use_board_timing=True),
            strategy=SimpleNamespace(),
            cfg=_cfg(),
            board_time_cache=create_board_time_cache(),
            board_member_cache=None,
        )


def test_board_timing_raises_when_all_board_builders_fail() -> None:
    panel, store = _panel()

    class _TimingStrategy:
        @staticmethod
        def build_board_time_ok(board_code: str) -> pd.DataFrame:
            raise RuntimeError(f"boom:{board_code}")

    with pytest.raises(DataValidationError, match="所有板块代码均无法生成有效过滤结果"):
        resolve_board_keep_mask(
            panel,
            store,
            spec=_spec(
                use_board_timing=True,
                require_board_member=True,
                board_index_codes=("BK001", "BK002"),
            ),
            strategy=_TimingStrategy(),
            cfg=_cfg(),
            board_time_cache=create_board_time_cache(),
            board_member_cache=create_board_member_cache(
                {"BK001": ["AAA.SZ"], "BK002": ["AAA.SZ"]}
            ),
        )


def test_board_timing_keeps_successful_board_when_another_fails() -> None:
    panel, store = _panel()

    class _TimingStrategy:
        @staticmethod
        def build_board_time_ok(board_code: str) -> pd.DataFrame:
            if board_code == "BK001":
                raise RuntimeError("boom")
            return pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                    "board_time_ok": [True, False],
                }
            )

    mask = resolve_board_keep_mask(
        panel,
        store,
        spec=_spec(
            use_board_timing=True,
            require_board_member=True,
            board_index_codes=("BK001", "BK002"),
        ),
        strategy=_TimingStrategy(),
        cfg=_cfg(),
        board_time_cache=create_board_time_cache(),
        board_member_cache=create_board_member_cache(
            {"BK001": ["AAA.SZ"], "BK002": ["AAA.SZ"]}
        ),
    )

    assert mask.tolist() == [True, False, False, False]


def test_timing_flags_reject_invalid_precomputed_values() -> None:
    panel, store = _panel(time_ok=["maybe", "true", "true", "true"])

    with pytest.raises(DataValidationError, match="time_ok"):
        resolve_index_timing_mask(
            panel,
            store,
            strategy=SimpleNamespace(),
            cfg=_cfg(),
            timing_cache=create_index_timing_cache(),
        )
