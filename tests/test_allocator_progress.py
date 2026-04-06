from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd

from backtest.allocation.allocator import (
    _build_trade_day_runtime,
    _resolve_assignable_price_meta,
    _should_show_progress,
)
from core.exceptions import PriceDataError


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

    resolved_meta, idx, last_allowed_idx, skip_reason = _resolve_assignable_price_meta(
        "AAA.SZ",
        date_np=dates[0],
        buy_timing="next_open",
        allow_missing_stock_data=True,
        load_price_df=lambda _code: object(),
        get_price_meta=lambda _code, _price_df: meta,
    )

    assert resolved_meta is meta
    assert idx == 0
    assert last_allowed_idx == 1
    assert skip_reason is None


def test_resolve_assignable_price_meta_marks_last_bar_next_open_as_no_next_bar() -> None:
    dates = np.array(["2024-01-02", "2024-01-03"], dtype="datetime64[ns]")
    meta = {"dates": dates, "window_last_idx": 1, "last_idx": 1}

    resolved_meta, idx, last_allowed_idx, skip_reason = _resolve_assignable_price_meta(
        "AAA.SZ",
        date_np=dates[1],
        buy_timing="next_open",
        allow_missing_stock_data=True,
        load_price_df=lambda _code: object(),
        get_price_meta=lambda _code, _price_df: meta,
    )

    assert resolved_meta is None
    assert idx is None
    assert last_allowed_idx is None
    assert skip_reason == "no_next_bar"


def test_resolve_assignable_price_meta_keeps_fail_fast_when_missing_data_disallowed() -> None:
    try:
        _resolve_assignable_price_meta(
            "AAA.SZ",
            date_np=np.datetime64("2024-01-02", "ns"),
            buy_timing="next_open",
            allow_missing_stock_data=False,
            load_price_df=lambda _code: None,
            get_price_meta=lambda _code, _price_df: {},
        )
    except PriceDataError as exc:
        assert "AAA.SZ" in str(exc)
    else:
        raise AssertionError("missing stock data should still raise when allow_missing_stock_data is disabled")


def test_resolve_assignable_price_meta_downgrades_price_errors_when_missing_data_allowed() -> None:
    resolved_meta, idx, last_allowed_idx, skip_reason = _resolve_assignable_price_meta(
        "AAA.SZ",
        date_np=np.datetime64("2024-01-02", "ns"),
        buy_timing="next_open",
        allow_missing_stock_data=True,
        load_price_df=lambda _code: (_ for _ in ()).throw(PriceDataError("missing")),
        get_price_meta=lambda _code, _price_df: {},
    )

    assert resolved_meta is None
    assert idx is None
    assert last_allowed_idx is None
    assert skip_reason == "missing_price"


def test_build_trade_day_runtime_preserves_next_date_map_and_normalized_end_marker() -> None:
    trade_days = [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-05"),
    ]

    next_date_map, trade_days_np, trade_day_index, full_window_end_np, avail_by_day_idx = _build_trade_day_runtime(
        trade_days=trade_days,
        full_window_end_ts=pd.Timestamp("2024-01-05 15:00:00"),
    )

    assert next_date_map[trade_days[0]] == trade_days[1]
    assert trade_day_index[np.datetime64("2024-01-03", "ns")] == 1
    assert full_window_end_np == np.datetime64("2024-01-05", "ns")
    assert len(avail_by_day_idx) == 3
    assert avail_by_day_idx == [[], [], []]
