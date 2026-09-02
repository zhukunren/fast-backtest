from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

from backtest.allocation.allocator import (
    _resolve_segment_end,
    _selection_records_by_date,
    _should_show_progress,
)
from backtest.allocation.state import build_trade_day_runtime
from backtest.allocation.transition import (
    apply_assigned_candidate,
    resolve_assignable_price_meta,
    resolve_assignable_segment,
)
from tests_support.panel_native_fixtures import make_panel_selection


def _make_cfg(*, quiet: bool):
    return SimpleNamespace(run=SimpleNamespace(quiet=quiet))


def test_should_show_progress_disabled_in_quiet_mode(monkeypatch):
    monkeypatch.setattr("backtest.allocation.allocator.sys.stdout.isatty", lambda: True)
    assert _should_show_progress(cfg=_make_cfg(quiet=True), total=10_000) is False


def test_should_show_progress_disabled_for_small_workloads(monkeypatch):
    monkeypatch.setattr("backtest.allocation.allocator.sys.stdout.isatty", lambda: True)
    assert _should_show_progress(cfg=_make_cfg(quiet=False), total=256) is False
    assert _should_show_progress(cfg=_make_cfg(quiet=False), total=128) is False


def test_should_show_progress_requires_tty_for_large_workloads(monkeypatch):
    monkeypatch.setattr("backtest.allocation.allocator.sys.stdout.isatty", lambda: False)
    assert _should_show_progress(cfg=_make_cfg(quiet=False), total=4096) is False

    monkeypatch.setattr("backtest.allocation.allocator.sys.stdout.isatty", lambda: True)
    assert _should_show_progress(cfg=_make_cfg(quiet=False), total=4096) is True


def test_resolve_assignable_price_meta_returns_assignment_indexes_for_valid_next_open() -> None:
    dates = np.array(["2024-01-02", "2024-01-03"], dtype="datetime64[ns]")
    meta = {"dates": dates, "window_last_idx": 1, "last_idx": 1}

    resolved_meta, idx, last_allowed_idx, skip_reason = resolve_assignable_price_meta(
        "AAA.SZ",
        date_np=dates[0],
        buy_timing="next_open",
        allow_missing_stock_data=True,
        get_price_meta=lambda _code: meta,
    )

    assert resolved_meta is meta
    assert idx == 0
    assert last_allowed_idx == 1
    assert skip_reason is None


def test_resolve_assignable_price_meta_marks_last_bar_next_open_as_no_next_bar() -> None:
    dates = np.array(["2024-01-02", "2024-01-03"], dtype="datetime64[ns]")
    meta = {"dates": dates, "window_last_idx": 1, "last_idx": 1}

    resolved_meta, idx, last_allowed_idx, skip_reason = resolve_assignable_price_meta(
        "AAA.SZ",
        date_np=dates[1],
        buy_timing="next_open",
        allow_missing_stock_data=True,
        get_price_meta=lambda _code: meta,
    )

    assert resolved_meta is None
    assert idx is None
    assert last_allowed_idx is None
    assert skip_reason == "no_next_bar"


def test_resolve_assignable_price_meta_keeps_fail_fast_when_missing_data_disallowed() -> None:
    try:
        resolve_assignable_price_meta(
            "AAA.SZ",
            date_np=np.datetime64("2024-01-02", "ns"),
            buy_timing="next_open",
            allow_missing_stock_data=False,
            get_price_meta=lambda _code: (_ for _ in ()).throw(KeyError(_code)),
        )
    except KeyError as exc:
        assert "AAA.SZ" in str(exc)
    else:
        raise AssertionError("missing stock data should still raise when allow_missing_stock_data is disabled")


def test_resolve_assignable_price_meta_downgrades_price_errors_when_missing_data_allowed() -> None:
    resolved_meta, idx, last_allowed_idx, skip_reason = resolve_assignable_price_meta(
        "AAA.SZ",
        date_np=np.datetime64("2024-01-02", "ns"),
        buy_timing="next_open",
        allow_missing_stock_data=True,
        get_price_meta=lambda _code: (_ for _ in ()).throw(KeyError("missing")),
    )

    assert resolved_meta is None
    assert idx is None
    assert last_allowed_idx is None
    assert skip_reason == "missing_price"


def test_resolve_segment_end_marks_window_last_next_open_as_terminal_mark() -> None:
    meta = {"sell_pos": np.array([2], dtype=np.int64)}

    seg_end, window_end_mark, defer_sell_to_end = _resolve_segment_end(
        meta,
        idx=0,
        last_allowed_idx=2,
        sell_timing="next_open",
    )

    assert seg_end == 2
    assert window_end_mark is True
    assert defer_sell_to_end is False


def test_resolve_assignable_segment_returns_segment_bounds_and_warning_reason() -> None:
    dates = np.array(["2024-01-02", "2024-01-03"], dtype="datetime64[ns]")
    meta = {"dates": dates, "window_last_idx": 1, "last_idx": 1}

    resolved_meta, idx, seg_end, window_end_mark, defer_sell_to_end, skip_reason, warn_reason = resolve_assignable_segment(
        "AAA.SZ",
        date_np=dates[0],
        buy_timing="next_open",
        sell_timing="signal_close",
        allow_missing_stock_data=True,
        cons_cfg=SimpleNamespace(),
        get_price_meta=lambda _code: meta,
        check_meta=lambda **_kwargs: (True, "missing_price"),
        resolve_segment_end=lambda _meta, *, idx, last_allowed_idx, sell_timing: (
            last_allowed_idx,
            idx >= last_allowed_idx,
            False,
        ),
    )

    assert resolved_meta is meta
    assert idx == 0
    assert seg_end == 1
    assert window_end_mark is False
    assert defer_sell_to_end is False
    assert skip_reason is None
    assert warn_reason == "missing_price"


def test_resolve_assignable_segment_surfaces_constraint_skip_reason() -> None:
    dates = np.array(["2024-01-02", "2024-01-03"], dtype="datetime64[ns]")
    meta = {"dates": dates, "window_last_idx": 1, "last_idx": 1}

    resolved_meta, idx, seg_end, window_end_mark, defer_sell_to_end, skip_reason, warn_reason = resolve_assignable_segment(
        "AAA.SZ",
        date_np=dates[0],
        buy_timing="next_open",
        sell_timing="signal_close",
        allow_missing_stock_data=True,
        cons_cfg=SimpleNamespace(),
        get_price_meta=lambda _code: meta,
        check_meta=lambda **_kwargs: (False, "limit_locked"),
        resolve_segment_end=lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("should not resolve segment")),
    )

    assert resolved_meta is None
    assert idx is None
    assert seg_end is None
    assert window_end_mark is False
    assert defer_sell_to_end is False
    assert skip_reason == "limit_locked"
    assert warn_reason is None


def test_resolve_assignable_segment_downgrades_invalid_segment_end_to_missing_price() -> None:
    dates = np.array(["2024-01-02", "2024-01-03"], dtype="datetime64[ns]")
    meta = {"dates": dates, "window_last_idx": 1, "last_idx": 1}

    resolved_meta, idx, seg_end, window_end_mark, defer_sell_to_end, skip_reason, warn_reason = resolve_assignable_segment(
        "AAA.SZ",
        date_np=dates[0],
        buy_timing="next_open",
        sell_timing="signal_close",
        allow_missing_stock_data=True,
        cons_cfg=SimpleNamespace(),
        get_price_meta=lambda _code: meta,
        check_meta=lambda **_kwargs: (True, "ok"),
        resolve_segment_end=lambda _meta, *, idx, last_allowed_idx, sell_timing: (idx - 1, False, False),
    )

    assert resolved_meta is None
    assert idx is None
    assert seg_end is None
    assert window_end_mark is False
    assert defer_sell_to_end is False
    assert skip_reason == "missing_price"
    assert warn_reason is None


def test_apply_assigned_candidate_updates_group_count_and_relax_counter() -> None:
    dates = np.array(["2024-01-02", "2024-01-03"], dtype="datetime64[ns]")
    rows = [
        {
            "trade_date": pd.Timestamp(dates[0]),
            "stock_code": None,
            "open": np.nan,
            "close": np.nan,
            "high": np.nan,
            "low": np.nan,
            "direction": None,
            "volume": np.nan,
        }
    ]
    group_assign_count = {"cluster-a": 1}
    meta = {
        "dates": dates,
        "stock_codes": np.array(["AAA.SZ", "AAA.SZ"], dtype=object),
        "open": np.array([10.0, 11.0]),
        "close": np.array([10.5, 11.5]),
        "high": np.array([10.8, 11.8]),
        "low": np.array([9.8, 10.8]),
        "dir": np.array(["", ""], dtype=object),
        "volume": None,
    }

    relax_inc = apply_assigned_candidate(
        rows=rows,
        last_row=rows[0],
        meta=meta,
        idx=0,
        seg_end=1,
        row_is_empty=True,
        group_key="cluster-a",
        relax_phase=True,
        check_group=lambda **_kwargs: (True, "ok"),
        group_assign_count=group_assign_count,
    )

    assert relax_inc == 1
    assert group_assign_count == {"cluster-a": 2}
    assert rows[0]["stock_code"] == "AAA.SZ"
    assert rows[0]["direction"] == "buy"
    assert rows[1]["direction"] == ""
    assert pd.isna(rows[1]["volume"])


def test_apply_assigned_candidate_skips_group_updates_when_group_cap_disabled() -> None:
    date = np.datetime64("2024-01-02", "ns")
    rows = [
        {
            "trade_date": pd.Timestamp(date),
            "stock_code": None,
            "open": np.nan,
            "close": np.nan,
            "high": np.nan,
            "low": np.nan,
            "direction": None,
            "volume": np.nan,
        }
    ]
    group_assign_count = {"cluster-a": 1}
    meta = {
        "dates": np.array([date], dtype="datetime64[ns]"),
        "stock_codes": np.array(["AAA.SZ"], dtype=object),
        "open": np.array([10.0]),
        "close": np.array([10.5]),
        "high": np.array([10.8]),
        "low": np.array([9.8]),
        "dir": np.array([""], dtype=object),
        "volume": np.array([100.0]),
    }

    relax_inc = apply_assigned_candidate(
        rows=rows,
        last_row=rows[0],
        meta=meta,
        idx=0,
        seg_end=0,
        row_is_empty=True,
        group_key="cluster-a",
        relax_phase=True,
        check_group=None,
        group_assign_count=group_assign_count,
    )

    assert relax_inc == 0
    assert group_assign_count == {"cluster-a": 1}
    assert rows[0]["stock_code"] == "AAA.SZ"
    assert rows[0]["direction"] == "buy"
    assert rows[0]["volume"] == 100.0


def test_build_trade_day_runtime_preserves_next_date_map_and_normalized_end_marker() -> None:
    trade_days = [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-05"),
    ]

    next_date_map, trade_days_np, trade_day_index, full_window_end_np, avail_by_day_idx = build_trade_day_runtime(
        trade_days=trade_days,
        full_window_end_ts=pd.Timestamp("2024-01-05 15:00:00"),
    )

    assert next_date_map[trade_days[0]] == trade_days[1]
    assert trade_day_index[np.datetime64("2024-01-03", "ns")] == 1
    assert full_window_end_np == np.datetime64("2024-01-05", "ns")
    assert len(avail_by_day_idx) == 3
    assert avail_by_day_idx == [[], [], []]


def test_selection_records_warns_about_filtered_end_day_rows() -> None:
    trade_days = pd.DatetimeIndex(["2024-01-02", "2024-01-05"])
    price_frames = {
        code: pd.DataFrame(
            {
                "trade_date": trade_days,
                "open": [10.0, 10.1],
                "high": [10.2, 10.3],
                "low": [9.9, 10.0],
                "close": [10.1, 10.2],
                "volume": [100.0, 100.0],
            }
        )
        for code in ("AAA.SZ", "BBB.SZ", "CCC.SZ")
    }
    selected = pd.DataFrame(
        {
            "trade_date": [trade_days[-1], trade_days[-1]],
            "stock_code": ["AAA.SZ", "BBB.SZ"],
        }
    )
    candidates = pd.DataFrame(
        {
            "trade_date": [trade_days[-1]],
            "stock_code": ["CCC.SZ"],
        }
    )
    panel, selection = make_panel_selection(
        price_frames,
        selected,
        candidate_df=candidates,
    )

    with patch("backtest.allocation.allocator.log_warn") as warn_mock:
        records, normalized_days, selected_dropped, candidate_dropped = (
            _selection_records_by_date(
                selection,
                panel.quote_store(),
                trade_days=trade_days,
                buy_timing="next_open",
                use_group_cap=False,
                diversify_group_by="none",
            )
        )

    assert records == {}
    assert normalized_days == [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-05")]
    assert selected_dropped == 2
    assert candidate_dropped == 1
    assert warn_mock.call_count == 2
    assert "trade_date=2024-01-05" in str(warn_mock.call_args_list[0].args[0])
    assert "trade_date=2024-01-05" in str(warn_mock.call_args_list[1].args[0])
