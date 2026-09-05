from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.panel_native import ColumnStore, FeatureBatch, PanelView, PricePanel
from backtest.panel_native.selection import (
    _argpartition_candidate_rows,
    _stable_sort_rows,
    build_selection,
    finalize_raw_signals,
    precheck_tradable_rows,
    select_topn_rows,
)


def _policy(timing: str) -> SimpleNamespace:
    return SimpleNamespace(buy_timing=timing)


def _spec(**changes) -> SimpleNamespace:
    values = {
        "top_n": 2,
        "sort_spec": (("score", False), ("quality", False)),
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
    }
    values.update(changes)
    return SimpleNamespace(**values)


def _cfg(
    *,
    precheck: bool = True,
    require_next_bar: bool = True,
    enable_no_trade_day: bool = True,
    enable_limit: bool = True,
    candidate_factor: float = 1.5,
) -> SimpleNamespace:
    return SimpleNamespace(
        run=SimpleNamespace(
            precheck_tradable_topn=precheck,
            topn_candidate_factor=candidate_factor,
        ),
        trade_constraints=SimpleNamespace(
            require_next_bar=require_next_bar,
            enable_no_trade_day=enable_no_trade_day,
            enable_limit=enable_limit,
            limit_up_pct=0.1,
        ),
    )


def _price_panel(frame: pd.DataFrame) -> tuple[PricePanel, ColumnStore]:
    panel = PricePanel.from_frame(frame)
    return panel, ColumnStore(panel)


def test_finalize_raw_signals_applies_window_timing_and_terminal_rules() -> None:
    frame = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"],
            "trade_date": pd.to_datetime(
                ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-02", "2024-01-04"]
            ),
            "open": [10.0] * 5,
            "high": [10.0] * 5,
            "low": [10.0] * 5,
            "close": [10.0] * 5,
            "volume": [100.0] * 5,
            "time_ok": [True, True, True, False, True],
        }
    )
    panel, store = _price_panel(frame)
    raw = np.ones(5, dtype=bool)

    buy, sell, diagnostics = finalize_raw_signals(
        panel,
        store,
        buy_raw=raw,
        sell_raw=raw,
        spec=_spec(use_index_timing=True),
        execution_policy=_policy("next_open"),
        start_eval="2024-01-02",
        end_eval="2024-01-03",
    )

    assert buy.tolist() == [True, False, False, False, False]
    assert sell.tolist() == [True, True, False, True, False]
    assert diagnostics["terminal_buy_removed"] == 1
    assert buy.flags.writeable is False

    close_buy, _, _ = finalize_raw_signals(
        panel,
        store,
        buy_raw=raw,
        sell_raw=np.zeros(5, dtype=bool),
        spec=_spec(use_index_timing=False),
        execution_policy=_policy("signal_close"),
        start_eval="2024-01-02",
        end_eval="2024-01-03",
    )
    assert close_buy.tolist() == [True, True, False, True, False]


def test_precheck_truth_table_handles_next_bar_no_trade_limit_and_stock_boundary() -> None:
    frame = pd.DataFrame(
        {
            "stock_code": [
                "300001.SZ",
                "300001.SZ",
                "AAA.SZ",
                "AAA.SZ",
                "BBB.SZ",
                "CCC.SZ",
                "CCC.SZ",
            ],
            "trade_date": pd.to_datetime(
                ["2024-01-02", "2024-01-03"]
                + ["2024-01-02", "2024-01-03"]
                + ["2024-01-02"]
                + ["2024-01-02", "2024-01-03"]
            ),
            "open": [10.0, 12.0, 10.0, 10.1, 8.0, 6.0, 6.1],
            "high": [10.0, 12.0, 10.0, 10.2, 8.0, 6.0, 6.2],
            "low": [10.0, 12.0, 10.0, 10.0, 8.0, 6.0, 6.0],
            "close": [10.0, 12.0, 10.0, 10.1, 8.0, 6.0, 6.1],
            "volume": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 0.0],
        }
    )
    panel, _ = _price_panel(frame)
    rows = np.array([0, 2, 4, 5], dtype=np.int64)

    kept, diagnostics = precheck_tradable_rows(
        panel.quote_store(),
        rows,
        cfg=_cfg(),
        execution_policy=_policy("next_open"),
        end_eval="2024-01-03",
    )

    assert kept.tolist() == [2]
    assert diagnostics["drop_limit"] == 1
    assert diagnostics["drop_missing_price"] == 1
    assert diagnostics["drop_no_trade"] == 1
    assert panel.index.next_row_by_row[4] == -1


def test_precheck_can_warn_and_keep_missing_next_bar() -> None:
    frame = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ"],
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "open": [10.0],
            "high": [10.0],
            "low": [10.0],
            "close": [10.0],
            "volume": [100.0],
        }
    )
    panel, _ = _price_panel(frame)
    kept, diagnostics = precheck_tradable_rows(
        panel.quote_store(),
        np.array([0]),
        cfg=_cfg(
            require_next_bar=False,
            enable_no_trade_day=False,
            enable_limit=False,
        ),
        execution_policy=_policy("next_open"),
        end_eval="2024-01-03",
    )

    assert kept.tolist() == [0]
    assert diagnostics["warn_missing_price"] == 1
    assert diagnostics["drop_missing_price"] == 0


def test_precheck_prefers_execution_day_pre_close_on_adjustment_day() -> None:
    frame = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "open": [20.0, 11.0],
            "high": [20.0, 11.0],
            "low": [20.0, 11.0],
            "close": [20.0, 11.0],
            "pre_close": [float("nan"), 10.0],
            "volume": [1000.0, 1000.0],
        }
    )
    panel, _ = _price_panel(frame)

    kept, diagnostics = precheck_tradable_rows(
        panel.quote_store(),
        np.array([0], dtype=np.int64),
        cfg=_cfg(enable_no_trade_day=False, enable_limit=True),
        execution_policy=_policy("next_open"),
        end_eval="2024-01-03",
    )

    assert kept.tolist() == []
    assert diagnostics["drop_limit"] == 1


def _ranking_panel() -> tuple[PricePanel, ColumnStore]:
    frame = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"] * 3),
            "open": [1.0] * 6,
            "high": [1.0] * 6,
            "low": [1.0] * 6,
            "close": [1.0] * 6,
            "volume": [100.0] * 6,
        }
    )
    panel, store = _price_panel(frame)
    store.register_features(
        FeatureBatch(
            columns={
                "score": np.array([10.0, 5.0, 10.0, 6.0, np.nan, 6.0]),
                "quality": np.array([1.0, 1.0, 2.0, 0.0, 9.0, 2.0]),
            }
        )
    )
    return panel, store


def test_stable_topn_uses_multi_key_stock_tiebreak_and_nan_last() -> None:
    panel, store = _ranking_panel()
    rows = np.arange(panel.row_count, dtype=np.int64)

    candidates, selected, diagnostics = select_topn_rows(
        panel,
        store,
        rows,
        spec=_spec(),
        cfg=_cfg(precheck=False),
    )

    assert candidates.tolist() == [2, 0, 4, 5, 3, 1]
    assert selected.tolist() == [2, 0, 5, 3]
    assert diagnostics["candidate_n"] == 3
    assert diagnostics["daily_counts"] == ((0, 3, 3, 2), (1, 3, 3, 2))


def test_stable_topn_parallel_wave_matches_sequential() -> None:
    panel, store = _ranking_panel()
    rows = np.arange(panel.row_count, dtype=np.int64)
    sequential = select_topn_rows(
        panel,
        store,
        rows,
        spec=_spec(),
        cfg=_cfg(precheck=False),
    )
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="test-selection") as executor:
        parallel = select_topn_rows(
            panel,
            store,
            rows,
            spec=_spec(),
            cfg=_cfg(precheck=False),
            parallel_executor=executor,
            parallel_workers=2,
        )

    assert np.array_equal(sequential[0], parallel[0])
    assert np.array_equal(sequential[1], parallel[1])
    assert sequential[2] == parallel[2]


def test_build_selection_keeps_arrays_internal_and_filters_trade_days() -> None:
    panel, store = _ranking_panel()
    raw = np.ones(panel.row_count, dtype=bool)

    result = build_selection(
        panel,
        store,
        buy_raw=raw,
        sell_raw=np.zeros(panel.row_count, dtype=bool),
        spec=_spec(),
        cfg=_cfg(precheck=False),
        execution_policy=_policy("signal_close"),
        start_eval="2024-01-02",
        end_eval="2024-01-03",
        trade_days=[pd.Timestamp("2024-01-02")],
    )

    assert result.buy_rows.tolist() == [0, 2, 4]
    assert result.candidate_rows.tolist() == [2, 0, 4]
    assert result.selected_rows.tolist() == [2, 0]
    assert result.selected_rows.flags.writeable is False


@pytest.mark.parametrize(
    "sort_spec",
    [
        (("score", False),),
        (("score", True), ("quality", False)),
        (("score", False), ("quality", True)),
    ],
)
def test_argpartition_topn_boundary_matches_full_stable_sort(sort_spec) -> None:
    rng = np.random.default_rng(20260901)
    row_count = 240
    dates = pd.date_range("2024-01-02", periods=8, freq="D")
    frame = pd.DataFrame(
        {
            "stock_code": [f"{index:06d}.SZ" for index in range(row_count)],
            "trade_date": [dates[index % len(dates)] for index in range(row_count)],
            "open": np.ones(row_count),
            "high": np.ones(row_count),
            "low": np.ones(row_count),
            "close": np.ones(row_count),
            "volume": np.ones(row_count),
        }
    )
    panel = PricePanel.from_frame(frame)
    store = ColumnStore(panel)
    score = rng.integers(-5, 6, size=row_count).astype(float)
    quality = rng.integers(-3, 4, size=row_count).astype(float)
    score[::19] = np.nan
    quality[::23] = np.nan
    store.register_features(FeatureBatch(columns={"score": score, "quality": quality}))
    panel_view = PanelView(panel, store)
    rows = panel.index.date_rows(3)
    candidate_n = 11

    full = _stable_sort_rows(rows, view=panel_view, sort_spec=list(sort_spec))[:candidate_n]
    bounded_rows = _argpartition_candidate_rows(
        rows,
        view=panel_view,
        sort_spec=list(sort_spec),
        candidate_n=candidate_n,
    )
    bounded = _stable_sort_rows(bounded_rows, view=panel_view, sort_spec=list(sort_spec))[:candidate_n]

    assert bounded.tolist() == full.tolist()
