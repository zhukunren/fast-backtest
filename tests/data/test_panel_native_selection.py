from __future__ import annotations

import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.panel_native import ColumnStore, FeatureBatch, PanelView, PricePanel
from backtest.panel_native.selection import build_selection, finalize_raw_signals, select_topn_rows
from backtest.panel_native.selection_helpers import _argpartition_candidate_rows, _stable_sort_rows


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
    require_next_bar: bool = True,
    enable_no_trade_day: bool = True,
    enable_limit: bool = True,
    candidate_factor: float = 1.5,
) -> SimpleNamespace:
    return SimpleNamespace(
        run=SimpleNamespace(topn_candidate_factor=candidate_factor),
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
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-02", "2024-01-04"]),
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
    assert diagnostics["candidates_before_timing"] == 3
    assert diagnostics["candidates_after_timing"] == 2
    assert diagnostics["blocked_candidate_count"] == 1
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


@pytest.mark.parametrize("future", ["locked", "unlocked_later", "no_volume", "missing"])
def test_topn_is_invariant_to_future_execution_data(future) -> None:
    """P1 repro: neither later OHLCV nor a missing next row can replace Top1."""
    rows = [
        ("600001.SH", "2024-01-02", 10.0, 10.0, 10.0, 1000.0, 2.0),
        ("600001.SH", "2024-01-03", 11.0, 11.0, 11.0, 1000.0, 0.0),
        ("600002.SH", "2024-01-02", 10.0, 10.0, 10.0, 1000.0, 1.0),
        ("600002.SH", "2024-01-03", 10.5, 10.5, 10.5, 1000.0, 0.0),
    ]
    frame = pd.DataFrame(rows, columns=["stock_code", "trade_date", "open", "low", "close", "volume", "score"])
    frame["high"] = frame["open"]
    frame["quality"] = 1.0
    if future == "unlocked_later":
        frame.loc[1, ["low", "close"]] = 10.9
    elif future == "no_volume":
        frame.loc[1, "volume"] = 0.0
    elif future == "missing":
        frame = frame.drop(index=1)
    panel, store = _price_panel(frame)
    raw = panel.index.trade_dates == np.datetime64("2024-01-02", "ns")
    selection = build_selection(
        panel,
        store,
        buy_raw=raw,
        sell_raw=np.zeros(panel.row_count, dtype=bool),
        spec=_spec(top_n=1),
        cfg=_cfg(candidate_factor=1),
        execution_policy=_policy("next_open"),
        start_eval="2024-01-02",
        end_eval="2024-01-04",
    )
    assert panel.stock_code_by_row[selection.selected_rows].tolist() == ["600001.SH"]
    assert len(selection.buy_rows) == 2
    assert set(selection.diagnostics) == {"finalization", "topn"}


def test_stable_topn_uses_multi_key_stock_tiebreak_and_nan_last() -> None:
    panel, store = _ranking_panel()
    rows = np.arange(panel.row_count, dtype=np.int64)

    candidates, selected, diagnostics = select_topn_rows(panel, store, rows, spec=_spec(), cfg=_cfg())

    assert candidates.tolist() == [2, 0, 4, 5, 3, 1]
    assert selected.tolist() == [2, 0, 5, 3]
    assert diagnostics["candidate_n"] == 3
    assert diagnostics["daily_counts"] == ((0, 3, 3, 2), (1, 3, 3, 2))


def test_stable_topn_parallel_wave_matches_sequential() -> None:
    panel, store = _ranking_panel()
    rows = np.arange(panel.row_count, dtype=np.int64)
    sequential = select_topn_rows(panel, store, rows, spec=_spec(), cfg=_cfg())
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="test-selection") as executor:
        parallel = select_topn_rows(
            panel, store, rows, spec=_spec(), cfg=_cfg(), parallel_executor=executor, parallel_workers=2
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
        cfg=_cfg(),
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
    "sort_spec", [(("score", False),), (("score", True), ("quality", False)), (("score", False), ("quality", True))]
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
        rows, view=panel_view, sort_spec=list(sort_spec), candidate_n=candidate_n
    )
    bounded = _stable_sort_rows(bounded_rows, view=panel_view, sort_spec=list(sort_spec))[:candidate_n]

    assert bounded.tolist() == full.tolist()


@pytest.mark.parametrize("index_timing", [False, True])
@pytest.mark.parametrize("board_filter", [False, True])
@pytest.mark.parametrize("has_signals", [False, True])
def test_timing_counts_exclude_window_universe_and_terminal_filters(index_timing, board_filter, has_signals) -> None:
    frame = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ"] * 3 + ["BBB.SZ"] * 3,
            "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"] * 2),
            "open": [10.0] * 6,
            "high": [10.0] * 6,
            "low": [10.0] * 6,
            "close": [10.0] * 6,
            "volume": [100.0] * 6,
            "__universe_eligible": [True, True, True, True, False, True],
            "time_ok": [False, True, False, False, True, True],
        }
    )
    panel, store = _price_panel(frame)
    raw = np.full(6, has_signals, dtype=bool)
    raw.setflags(write=False)
    buy, sell, diagnostics = finalize_raw_signals(
        panel,
        store,
        buy_raw=raw,
        sell_raw=raw,
        spec=_spec(use_index_timing=index_timing, require_board_member=board_filter),
        execution_policy=_policy("next_open"),
        start_eval="2024-01-02",
        end_eval="2024-01-03",
        additional_buy_mask=np.array([True, True, True, True, True, False]) if board_filter else None,
    )
    before = 3 if has_signals else 0
    after = (3 - int(index_timing) - int(board_filter)) if has_signals else 0
    assert diagnostics["candidates_before_timing"] == before
    assert diagnostics["candidates_after_timing"] == after
    assert diagnostics["blocked_candidate_count"] == before - after
    assert diagnostics["terminal_buy_removed"] == (after - 1 if has_signals else 0)
    assert buy.tolist() == [False, has_signals, False, False, False, False]
    assert sell.tolist() == [False, has_signals, has_signals, False, has_signals, has_signals]
    assert raw.tolist() == [has_signals] * 6


@pytest.mark.parametrize("dtype", ["float16", "float32", "float64", "int32", "uint64"])
@pytest.mark.parametrize("ascending", [False, True])
@pytest.mark.parametrize("candidate_factor", [1.0, 1.5, 20.0])
def test_topn_numeric_dtypes_match_independent_full_sort(dtype, ascending, candidate_factor) -> None:
    rng = np.random.default_rng(20261105)
    stocks, days = 40, 5
    size = stocks * days
    frame = pd.DataFrame(
        {
            "stock_code": np.repeat([f"{index:06d}.SZ" for index in range(stocks)], days),
            "trade_date": np.tile(pd.date_range("2024-01-02", periods=days).to_numpy(), stocks),
            **{name: np.ones(size) for name in ("open", "high", "low", "close", "volume")},
        }
    )
    panel, store = _price_panel(frame)
    score = rng.integers(0, 8, size=size).astype(dtype)
    quality = rng.integers(0, 4, size=size).astype(dtype)
    if np.issubdtype(score.dtype, np.floating):
        score[::7] = np.nan
        score[1::11] = np.inf
        quality[::13] = -np.inf
        score[3::days] = np.nan  # An entire date with missing primary scores.
    elif dtype == "uint64":
        score += np.uint64(2**63)  # Preserve the existing float64 tie semantics.
    original_score, original_quality = score.copy(), quality.copy()
    store.register_features(FeatureBatch(columns={"score": score, "quality": quality}))
    rows = np.flatnonzero((rng.random(size) < 0.8) & (np.arange(size) % days != 1))[::-1]
    spec = _spec(top_n=3, sort_spec=(("score", ascending), ("quality", not ascending)))
    cfg = _cfg(candidate_factor=candidate_factor)

    oracle = frame.assign(score=score.astype(np.float64), quality=quality.astype(np.float64))
    oracle[["score", "quality"]] = oracle[["score", "quality"]].replace([np.inf, -np.inf], np.nan)
    ranked = oracle.loc[rows].sort_values(
        ["trade_date", "score", "quality", "stock_code"],
        ascending=[True, ascending, not ascending, True],
        na_position="last",
        kind="mergesort",
    )
    expected_candidates = ranked.groupby("trade_date", sort=True).head(int(np.ceil(3 * candidate_factor))).index
    expected_selected = ranked.groupby("trade_date", sort=True).head(3).index
    sequential = select_topn_rows(panel, store, rows, spec=spec, cfg=cfg)
    with ThreadPoolExecutor(max_workers=3) as executor:
        parallel = select_topn_rows(
            panel, store, rows, spec=spec, cfg=cfg, parallel_executor=executor, parallel_workers=3
        )

    np.testing.assert_array_equal(sequential[0], expected_candidates.to_numpy())
    np.testing.assert_array_equal(sequential[1], expected_selected.to_numpy())
    np.testing.assert_array_equal(parallel[0], sequential[0])
    np.testing.assert_array_equal(parallel[1], sequential[1])
    assert parallel[2] == sequential[2]
    assert not sequential[0].flags.writeable
    assert not sequential[1].flags.writeable
    np.testing.assert_array_equal(score, original_score)
    np.testing.assert_array_equal(quality, original_quality)


def test_batched_topn_preserves_cutoff_ties_and_nonfinite_diagnostics(monkeypatch) -> None:
    from backtest.panel_native import selection

    days = 100
    dates = pd.date_range("2024-01-01", periods=days)
    panel, store = _price_panel(
        pd.DataFrame(
            {
                "stock_code": np.repeat([f"{stock:06d}.SZ" for stock in range(40)], days),
                "trade_date": np.tile(dates, 40),
            }
        )
    )
    scores = np.ones(panel.row_count, dtype=np.float32)
    scores[8::days] = -np.inf
    quality = np.arange(panel.row_count, dtype=np.uint64) + 2**63
    store.register_features(FeatureBatch(columns={"score": scores, "quality": quality}))
    rows = np.flatnonzero((np.arange(panel.row_count) // days < 8) & (np.arange(panel.row_count) % days != 12))[::-1]
    spec = _spec(top_n=3)
    args = {"spec": spec, "cfg": _cfg()}
    with monkeypatch.context() as patch:
        patch.setattr(selection, "select_batched_numeric_rows", lambda *_: None)
        reference = selection.select_topn_rows(panel, store, rows, **args)

    def unexpected_daily_select(*_args):
        pytest.fail("the sparse batch should run the batched numeric ranker")

    monkeypatch.setattr(selection, "_select_date_rows", unexpected_daily_select)
    result = selection.select_topn_rows(panel, store, rows, **args)
    np.testing.assert_array_equal(result[0], reference[0])
    np.testing.assert_array_equal(result[1], reference[1])
    assert result[2] == reference[2]
    batched_with_executor = selection.select_topn_rows(
        panel,
        store,
        rows,
        **args,
        parallel_executor=SimpleNamespace(submit=unexpected_daily_select),
        parallel_workers=4,
    )
    np.testing.assert_array_equal(batched_with_executor[0], reference[0])
    np.testing.assert_array_equal(batched_with_executor[1], reference[1])
    assert batched_with_executor[2] == reference[2]


@pytest.mark.parametrize("dtype", ["float32", "int32", "float64"])
@pytest.mark.parametrize("partition", [False, True])
def test_sparse_topn_does_not_allocate_a_full_panel_float_column(dtype, partition) -> None:
    # Measure only selection: unrelated rows must not require a full float64 copy.
    values = np.arange(500_000, dtype=dtype)
    values.setflags(write=False)
    view = SimpleNamespace(column=lambda _name: values)
    rows = np.arange(0, len(values), 10_000, dtype=np.int64)
    tracemalloc.start()
    try:
        if partition:
            result = _argpartition_candidate_rows(rows, view=view, sort_spec=[("score", False)], candidate_n=5)
        else:
            result = _stable_sort_rows(rows, view=view, sort_spec=[("score", False)])
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert peak < 512 * 1024, f"sparse TopN allocated {peak} bytes for only {len(rows)} candidate rows"
    np.testing.assert_array_equal(result, rows[-5:] if partition else rows[::-1])
