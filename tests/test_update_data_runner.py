from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

import pandas as pd
import pytest

import tools.update_data as data_entry


def test_cli_dry_run_state_is_published_to_data_owner(monkeypatch) -> None:
    seen: dict[str, object] = {}

    def fake_main(**kwargs):
        seen.update(kwargs)

    monkeypatch.setattr(data_entry, "main", fake_main)
    monkeypatch.setattr(data_entry, "DRY_RUN", False)

    assert (
        data_entry.cli_main(["--start-date", "20260101", "--end-date", "20260131", "--dry-run", "--codes", "000001.SZ"])
        == 0
    )

    assert seen["code_lists"] == {"stock": ["000001.SZ"]}
    assert data_entry._gap_runtime().dry_run is True
    assert data_entry.DRY_RUN is True


def test_extended_data_specs_use_explicit_api_names() -> None:
    specs = data_entry._client.stock_extended_specs()

    assert [spec.api_name for spec in specs] == [
        "daily_basic",
        "moneyflow",
        "adj_factor",
        "stk_limit",
        "suspend_d",
        "margin_detail",
        "bak_daily",
    ]
    assert not hasattr(data_entry, "pro")
    assert not hasattr(data_entry, "bind_runtime")


@pytest.mark.parametrize("first_failed,last_failed", [((), ()), (("B",), ()), (("A", "B"), ("B",))])
def test_main_retries_only_failures_and_preserves_progress(monkeypatch, first_failed, last_failed) -> None:
    calls, progress, logs = [], [], []

    @contextmanager
    def progress_bar(**kwargs):
        updates = []
        yield SimpleNamespace(update=updates.append)
        progress.append((kwargs["desc"], kwargs["total"], sum(updates)))

    def update(code, retries, *args):
        calls.append((code, retries, args))
        return code if code in (first_failed if retries == 3 else last_failed) else None

    monkeypatch.setattr(data_entry, "CHECK_MISSING_GAPS", False)
    monkeypatch.setattr(data_entry, "API_MAX_CONCURRENCY", 1)
    monkeypatch.setattr(data_entry, "preflight_mysql_for_symbol_types", lambda _: None)
    monkeypatch.setattr(data_entry, "_warm_symbol_meta", lambda _: None)
    monkeypatch.setattr(data_entry, "_log", logs.append)
    monkeypatch.setattr(data_entry, "tqdm", progress_bar)
    monkeypatch.setattr(data_entry, "update_with_retry", update)
    inputs = {"stock": ["A", "B"], "etf": []}
    data_entry.main("20260101", "20260131", week_freq="W-MON", max_workers=4, code_lists=inputs)

    args = ("20260101", "20260131", "stock", "W-MON")
    assert calls == [("A", 3, args), ("B", 3, args)] + [(code, 2, args) for code in first_failed]
    assert progress == [("stock 更新中", 2, 2)] + (
        [("stock 失败重试", len(first_failed), len(first_failed))] if first_failed else []
    )
    expected = (
        list(last_failed) if last_failed else "stock: " + ("重试后全部成功 OK" if first_failed else "OK 全部成功")
    )
    assert expected in logs
    assert inputs == {"stock": ["A", "B"], "etf": []}


def test_daily_normalization_keeps_latest_row_without_mutating_input() -> None:
    frame = pd.DataFrame(
        {"trade_date": ["20260103", "invalid", "20260102", "20260103"], "close": ["5", "6", "bad", "7"]},
        index=[4, 2, 9, 1],
    )
    original = frame.copy(deep=True)
    expected = pd.DataFrame(
        {"trade_date": pd.to_datetime(["2026-01-02", "2026-01-03"]), "close": ["bad", "7"]}, index=[9, 1]
    )
    pd.testing.assert_frame_equal(data_entry.normalize_trade_date_df(frame), expected)
    expected["close"] = [float("nan"), 7.0]
    pd.testing.assert_frame_equal(data_entry.prepare_bar_df(frame), expected)
    pd.testing.assert_frame_equal(frame, original)


@pytest.mark.parametrize("kind", ["stock", "index", "etf"])
def test_metadata_warming_and_list_reads_keep_distinct_missing_code_behavior(monkeypatch, kind) -> None:
    monkeypatch.setitem(data_entry._SYMBOL_META_WARMED, kind, False)
    monkeypatch.setattr(data_entry, "ts_call", lambda *args, **kwargs: pd.DataFrame({"name": ["Unknown"]}))

    assert data_entry._warm_symbol_meta(kind) is None
    assert data_entry._SYMBOL_META_WARMED[kind] is False
    with pytest.raises(KeyError):
        getattr(data_entry, f"get_{kind}_list")()
