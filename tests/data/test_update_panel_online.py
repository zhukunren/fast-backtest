from __future__ import annotations

import csv
import json
import os
import threading
from concurrent.futures import CancelledError
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from core.exceptions import DataSourceError, DataValidationError
from data.catalog_paths import validate_sidecar_bundle
from tools._support.data import panel_online_io
from tools._support.data.panel_daily_catalog import fetch_trade_calendar
from tools._support.data.panel_daily_checkpoint import QueryCheckpoint
from tools._support.data.panel_daily_sink import merge_daily_frames
from tools._support.data.panel_daily_sources import ENDPOINTS, fetch_endpoint
from tools._support.data.panel_name_history import HistoricalNames, normalize_name_history
from tools.update_panel_online import build_parser, update_panel

pytestmark = pytest.mark.unit


def test_trade_calendar_queries_bounded_dates_and_preserves_calendar_order():
    calls = []

    def request(_endpoint, **query):
        calls.append((query["start_date"], query["end_date"]))
        if query["start_date"] == "20231229":
            return pd.DataFrame({"cal_date": [20231229], "is_open": [1], "pretrade_date": [20231228]})
        return pd.DataFrame({"cal_date": ["20240102"], "is_open": ["1"], "pretrade_date": ["20231229"]})

    calendar = fetch_trade_calendar(request, start="20231229", end="20240103")
    assert calls == [("20231229", "20231231"), ("20240101", "20240103")]
    assert calendar["cal_date"].tolist() == ["20231229", "20240102"]


class Vendor:
    def __init__(self):
        self.calls = []
        self.missing = set()
        self.failed = set()
        self.revisions = {}

    def __call__(self, endpoint, **query):
        self.calls.append((endpoint, query))
        if endpoint in self.failed:
            raise DataSourceError(f"unavailable {endpoint}")
        if endpoint == "trade_cal":
            return pd.DataFrame({"cal_date": ["20240102", "20240103", "20240104"], "is_open": "1"})
        if endpoint == "stock_basic":
            status = query["list_status"]
            codes = ["000001.SZ"] if status == "L" else ["600001.SH"] if status == "D" else []
            rows = [{field: None for field in ENDPOINTS[endpoint].fields} for _ in codes]
            for row, code in zip(rows, codes, strict=True):
                row.update(
                    ts_code=code,
                    name="普通股票",
                    list_status=status,
                    list_date="20000101",
                    delist_date="20240104" if status == "D" else None,
                )
            return pd.DataFrame(rows, columns=ENDPOINTS[endpoint].fields)
        if endpoint == "namechange":
            codes = [query["ts_code"]] if query.get("ts_code") else ["000001.SZ", "600001.SH"]
            return pd.DataFrame(
                [
                    {
                        "ts_code": code,
                        "name": "普通股票",
                        "start_date": "20000101",
                        "end_date": None,
                        "ann_date": "19991201",
                        "change_reason": "上市",
                    }
                    for code in codes
                ]
            )
        date = query["trade_date"]
        codes = ["000001.SZ", "600001.SH"] if date < "20240104" else ["000001.SZ"]
        fields = ENDPOINTS[endpoint].fields
        if endpoint in self.missing:
            return pd.DataFrame(columns=fields)
        rows = []
        for code in codes:
            row = {field: 100.0 for field in fields}
            row.update(ts_code=code, trade_date=date)
            if endpoint == "daily":
                row.update(open=10.0, high=11.0, low=9.0, close=10.5, pre_close=10.0, vol=100.0, amount=105.0)
            elif endpoint == "stk_limit":
                row.update(up_limit=11.0, down_limit=9.0)
            elif endpoint == "adj_factor":
                row["adj_factor"] = 2.0
            row.update(self.revisions.get((endpoint, code, date), {}))
            rows.append(row)
        return pd.DataFrame(rows, columns=fields)


def cfg(tmp_path):
    return SimpleNamespace(
        paths=SimpleNamespace(repo_root=tmp_path),
        panel=SimpleNamespace(incomplete_ohlcv_policy="error"),
        tushare=SimpleNamespace(exchange="SSE", trade_cal_start="20240101", trade_cal_end="20240131"),
    )


def args(tmp_path, *, start="20240102", end="20240104", mode="full", fields=""):
    result = build_parser().parse_args(
        [
            "--output",
            str(tmp_path / "stock_daily.parquet"),
            "--mode",
            mode,
            "--start-date",
            start,
            "--end-date",
            end,
            "--workers",
            "2",
            "--quiet",
        ]
    )
    result.fields = fields
    return result


def test_full_daily_includes_delisted_stock_and_preserves_units_and_sidecars(tmp_path):
    vendor = Vendor()
    result = update_panel(args(tmp_path), cfg=cfg(tmp_path), request=vendor)
    output = Path(result["output"])
    manifest = json.loads(output.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    frame = pd.read_parquet(output)
    assert result["rows"] == 5 and result["stocks"] == 2
    assert frame["volume"].eq(10_000.0).all()
    assert frame["amount"].eq(105.0).all()
    assert frame["adj_factor"].eq(2.0).all()
    assert set(frame["stock_name"]) == {"普通股票"}
    assert manifest["price_adjustment"] == "unadjusted"
    assert manifest["field_units"]["volume"] == "share"
    assert set(manifest["sidecars"]) == {"stock_basic", "trade_calendar"}
    assert manifest["output"] == str(output)
    catalog = pd.read_csv(output.parent / "stock_basic.csv")
    assert catalog.set_index("stock_code").loc["600001.SH", "list_status"] == "D"
    assert all(endpoint != "pro_bar" for endpoint, _ in vendor.calls)


def test_full_segmented_incremental_and_repair_have_identical_values(tmp_path):
    vendor = Vendor()

    def request(endpoint, **query):
        rows = vendor(endpoint, **query)
        if endpoint == "namechange":
            renamed = rows["ts_code"].eq("000001.SZ")
            st_rows = rows.loc[renamed].assign(name="*ST当日", start_date="20240103", ann_date="20240103")
            rows.loc[renamed, "end_date"] = "20240102"
            return pd.concat([rows, st_rows], ignore_index=True)
        return rows

    whole = update_panel(args(tmp_path / "whole"), cfg=cfg(tmp_path), request=request)
    expected = pd.read_parquet(whole["output"])
    assert expected.loc[expected["stock_code"].eq("000001.SZ"), "stock_name"].tolist() == [
        "普通股票",
        "*ST当日",
        "*ST当日",
    ]
    assert "stock_name_available_at" not in expected
    update_panel(args(tmp_path / "split", end="20240102"), cfg=cfg(tmp_path), request=request)
    split = update_panel(
        args(tmp_path / "split", start="20240103", mode="incremental"), cfg=cfg(tmp_path), request=request
    )
    pd.testing.assert_frame_equal(pd.read_parquet(split["output"]), expected)
    repaired = update_panel(args(tmp_path / "split", mode="repair"), cfg=cfg(tmp_path), request=request)
    pd.testing.assert_frame_equal(pd.read_parquet(repaired["output"]), expected)


def test_field_repair_preserves_all_original_values_and_keys(tmp_path):
    vendor = Vendor()
    original = update_panel(args(tmp_path, end="20240102"), cfg=cfg(tmp_path), request=vendor)
    old = pd.read_parquet(original["output"])
    vendor.revisions[("moneyflow", "000001.SZ", "20240102")] = {"net_mf_amount": 77.0}
    changed = update_panel(args(tmp_path, mode="repair", fields="net_mf_amount"), cfg=cfg(tmp_path), request=vendor)
    new = pd.read_parquet(changed["output"])
    pd.testing.assert_frame_equal(old.drop(columns="net_mf_amount"), new.drop(columns="net_mf_amount"))
    assert new.set_index("stock_code").loc["000001.SZ", "net_mf_amount"] == 77.0


def test_missing_extensions_do_not_clear_prior_values(tmp_path):
    vendor = Vendor()
    first = update_panel(args(tmp_path), cfg=cfg(tmp_path), request=vendor)
    before = pd.read_parquet(first["output"])
    vendor.missing.update({"moneyflow", "stk_limit"})
    second = update_panel(args(tmp_path, mode="repair"), cfg=cfg(tmp_path), request=vendor)
    pd.testing.assert_frame_equal(before, pd.read_parquet(second["output"]))


def test_empty_price_or_failure_does_not_replace_active_bundle(tmp_path):
    vendor = Vendor()
    first = update_panel(args(tmp_path), cfg=cfg(tmp_path), request=vendor)
    before = Path(first["output"]).read_bytes()
    vendor.missing.add("daily")
    with pytest.raises(DataSourceError, match="not ready"):
        update_panel(args(tmp_path, mode="repair"), cfg=cfg(tmp_path), request=vendor)
    assert Path(first["output"]).read_bytes() == before
    records = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in (tmp_path / ".stock_daily.parquet.daily-staging").glob("*/daily/*.json")
    ]
    assert any(row["request_status"] != "complete" for row in records)


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize(
    "failed_file", ["stock_basic.csv", "trade_calendar.csv", "stock_daily.parquet", "stock_daily.manifest.json"]
)
def test_live_bundle_is_restored_if_a_publication_step_fails(tmp_path, monkeypatch, existing, failed_file):
    output = tmp_path / "stock_daily.parquet"
    panel_cfg = cfg(tmp_path)
    panel_cfg.panel.path = str(output)
    files = [
        output,
        output.with_suffix(".manifest.json"),
        tmp_path / "stock_basic.csv",
        tmp_path / "trade_calendar.csv",
    ]
    if existing:
        update_panel(args(tmp_path, end="20240102"), cfg=panel_cfg, request=Vendor())
    before = {path: path.read_bytes() if path.exists() else None for path in files}
    replace_file = os.replace

    def fail_replace(source, destination, *positional, **keywords):
        if Path(destination) == tmp_path / failed_file:
            raise OSError(f"cannot replace {failed_file}")
        return replace_file(source, destination, *positional, **keywords)

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match=f"cannot replace {failed_file}"):
        update_panel(args(tmp_path), cfg=panel_cfg, request=Vendor())

    assert {path: path.read_bytes() if path.exists() else None for path in files} == before
    assert not (tmp_path / panel_online_io._PENDING_PUBLICATION).exists()
    if existing:
        validate_sidecar_bundle(cfg=panel_cfg)


def test_next_update_recovers_an_interrupted_rollback_before_reading_the_previous_bundle(tmp_path, monkeypatch):
    panel_cfg = cfg(tmp_path)
    output = tmp_path / "stock_daily.parquet"
    panel_cfg.panel.path = str(output)
    manifest = output.with_suffix(".manifest.json")
    update_panel(args(tmp_path, end="20240102"), cfg=panel_cfg, request=Vendor())
    before = output.read_bytes()
    before_manifest = manifest.read_bytes()
    replace_file = os.replace

    def fail_publication_and_rollback(source, destination, *positional, **keywords):
        if Path(destination) == manifest:
            raise OSError("live manifest unavailable")
        if Path(destination) == output and Path(source).name.startswith("restore-"):
            raise OSError("old Panel could not be restored yet")
        return replace_file(source, destination, *positional, **keywords)

    with monkeypatch.context() as interrupted:
        interrupted.setattr(os, "replace", fail_publication_and_rollback)
        with pytest.raises(OSError, match="live manifest unavailable") as error:
            update_panel(args(tmp_path), cfg=panel_cfg, request=Vendor())
    assert any("old Panel could not be restored yet" in note for note in error.value.__notes__)
    assert output.read_bytes() != before
    assert manifest.read_bytes() == before_manifest
    assert (tmp_path / panel_online_io._PENDING_PUBLICATION).is_dir()
    vendor = Vendor()
    seen_restored_panel = []

    def fetch(endpoint, **query):
        if endpoint == "trade_cal":
            seen_restored_panel.append(output.read_bytes() == before)
            validate_sidecar_bundle(cfg=panel_cfg)
        return vendor(endpoint, **query)

    result = update_panel(args(tmp_path, start="20240103", mode="incremental"), cfg=panel_cfg, request=fetch)

    assert seen_restored_panel and all(seen_restored_panel)
    assert result["rows"] == 5
    assert not (tmp_path / panel_online_io._PENDING_PUBLICATION).exists()
    validate_sidecar_bundle(cfg=panel_cfg)


def test_next_update_keeps_a_committed_bundle_when_journal_cleanup_was_interrupted(tmp_path, monkeypatch, caplog):
    panel_cfg = cfg(tmp_path)
    output = tmp_path / "stock_daily.parquet"
    panel_cfg.panel.path = str(output)
    update_panel(args(tmp_path, end="20240102"), cfg=panel_cfg, request=Vendor())

    def fail_cleanup(_journal):
        raise OSError("could not retire rollback directory")

    with monkeypatch.context() as pending_cleanup:
        pending_cleanup.setattr(panel_online_io, "_retire_publication", fail_cleanup)
        result = update_panel(args(tmp_path), cfg=panel_cfg, request=Vendor())

    assert result["rows"] == 5
    assert "Could not clean up committed Panel publication" in caplog.text
    assert (tmp_path / panel_online_io._PENDING_PUBLICATION).is_dir()
    committed_panel = output.read_bytes()
    validate_sidecar_bundle(cfg=panel_cfg)
    vendor = Vendor()
    seen_committed_panel = []

    def fetch(endpoint, **query):
        if endpoint == "trade_cal":
            seen_committed_panel.append(output.read_bytes() == committed_panel)
        return vendor(endpoint, **query)

    update_panel(args(tmp_path, mode="repair"), cfg=panel_cfg, request=fetch)

    assert seen_committed_panel and all(seen_committed_panel)
    assert not (tmp_path / panel_online_io._PENDING_PUBLICATION).exists()
    validate_sidecar_bundle(cfg=panel_cfg)


def test_interface_specific_pagination_requires_terminal_page(monkeypatch):
    spec = ENDPOINTS["adj_factor"]
    monkeypatch.setitem(ENDPOINTS, "adj_factor", replace(spec, page_size=2))
    offsets = []

    def request(endpoint, **query):
        offsets.append(query["offset"])
        rows = [{"ts_code": f"00000{i}.SZ", "trade_date": "20240102", "adj_factor": 1.0} for i in range(1, 5)]
        return pd.DataFrame(rows[query["offset"] : query["offset"] + 2], columns=spec.fields)

    frame, record = fetch_endpoint(request, "adj_factor", trade_date="20240102")
    assert len(frame) == 4 and offsets == [0, 2, 4] and record["pagination_terminal"]
    assert ENDPOINTS["stk_limit"].page_size == 5800


def test_ignored_offset_cannot_mark_query_complete(monkeypatch):
    monkeypatch.setitem(ENDPOINTS, "adj_factor", replace(ENDPOINTS["adj_factor"], page_size=1))
    with pytest.raises(DataValidationError, match="pagination repeats"):
        fetch_endpoint(
            lambda *a, **k: pd.DataFrame({"ts_code": ["000001.SZ"], "trade_date": ["20240102"], "adj_factor": [1.0]}),
            "adj_factor",
            trade_date="20240102",
        )


@pytest.mark.parametrize("value", [0.0, -1.0, np.inf])
def test_invalid_factor_is_rejected(value):
    with pytest.raises(DataValidationError):
        fetch_endpoint(
            lambda *a, **k: pd.DataFrame({"ts_code": ["000001.SZ"], "trade_date": ["20240102"], "adj_factor": [value]}),
            "adj_factor",
            trade_date="20240102",
        )


@pytest.mark.parametrize("announcement_date", [None, "20240104"])
def test_historical_name_uses_effective_dates_with_or_without_announcement(announcement_date):
    raw = pd.DataFrame(
        {
            "ts_code": ["000001.SZ", "000001.SZ"],
            "name": ["旧名", "*ST新名"],
            "start_date": ["20200101", "20240104"],
            "end_date": ["20240102", None],
        }
    )
    if announcement_date is not None:
        raw["ann_date"] = [None, announcement_date]
    names = HistoricalNames(normalize_name_history(raw))
    prices = pd.DataFrame({"stock_code": ["000001.SZ"] * 3, "trade_date": [20240102, 20240103, 20240104]})
    aligned = names.align(prices)
    assert aligned["stock_name"].fillna("").tolist() == ["旧名", "", "*ST新名"]
    assert names.align(prices.iloc[2:])["stock_name"].tolist() == ["*ST新名"]


def test_overlapping_names_are_rejected():
    raw = pd.DataFrame(
        {
            "ts_code": ["000001.SZ"] * 2,
            "name": ["A", "B"],
            "start_date": ["20200101", "20210101"],
            "end_date": [None, None],
            "ann_date": ["20191231", "20201231"],
        }
    )
    with pytest.raises(DataValidationError, match="overlapping"):
        normalize_name_history(raw)


def test_conflicting_names_preserve_prices_and_report_only_the_ambiguous_dates():
    raw = pd.DataFrame(
        {
            "ts_code": ["000001.SZ"] * 2,
            "name": ["A", "B"],
            "start_date": ["20200101", "20240102"],
            "end_date": ["20240102", None],
            "ann_date": ["20191231", "20231231"],
        }
    )
    names = HistoricalNames(normalize_name_history(raw, allow_conflicts=True))
    prices = pd.DataFrame(
        {
            "stock_code": ["000001.SZ"] * 3,
            "trade_date": ["20240101", "20240102", "20240103"],
            "close": [10.0, 11.0, 12.0],
        }
    )
    result = names.align(prices)
    pd.testing.assert_frame_equal(result[prices.columns], prices)
    assert result.stock_name.iloc[0] == "A" and pd.isna(result.stock_name.iloc[1]) and result.stock_name.iloc[2] == "B"
    assert names.conflicts[0]["end_date"] == "2024-01-02"
    assert result.stock_name_source.iloc[1] == "tushare.namechange.conflict"


def test_equivalent_overlapping_names_keep_the_daily_name():
    raw = pd.DataFrame(
        {
            "ts_code": ["000001.SZ"] * 2,
            "name": ["A", "A"],
            "start_date": ["20200101", "20240102"],
            "end_date": [None, None],
            "ann_date": ["20191231", "20240102"],
        }
    )
    names = HistoricalNames(normalize_name_history(raw))
    prices = pd.DataFrame({"stock_code": ["000001.SZ"] * 2, "trade_date": ["20240102", "20240103"]})
    result = names.align(prices)
    assert not names.conflicts and result.stock_name.tolist() == ["A", "A"]


def test_checkpoint_hash_and_parent_protocol_are_enforced(tmp_path):
    checkpoint = QueryCheckpoint(tmp_path, protocol={"parent": "a", "fields": ["x"]})
    query = {"trade_date": "20240102"}
    checkpoint.save("daily", query, pd.DataFrame({"x": [1]}), {"request_status": "complete"})
    assert checkpoint.load("daily", query)[0]["x"].tolist() == [1]
    checkpoint.paths("daily", query)[0].write_bytes(b"broken")
    with pytest.raises(DataValidationError, match="hash mismatch"):
        checkpoint.load("daily", query)
    other = QueryCheckpoint(tmp_path, protocol={"parent": "b", "fields": ["x"]})
    assert other.load("daily", query) is None


def test_merge_preserves_extension_on_missing_new_value():
    old = pd.DataFrame({"stock_code": ["000001.SZ"], "trade_date": ["20240102"], "close": [10.0], "adj_factor": [2.0]})
    new = old.assign(close=11.0, adj_factor=np.nan)
    merged = merge_daily_frames(old, new)
    assert merged["close"].iloc[0] == 11 and merged["adj_factor"].iloc[0] == 2


def test_full_uses_configured_start_and_never_truncates_market(tmp_path):
    options = args(tmp_path, start="")
    options.dry_run = True
    assert update_panel(options, cfg=cfg(tmp_path), request=Vendor())["start_date"] == "20240101"
    limited = args(tmp_path)
    limited.stock_limit = 1
    with pytest.raises(DataValidationError, match="truncate"):
        update_panel(limited, cfg=cfg(tmp_path), request=Vendor())


def test_a_transient_empty_price_response_is_retried_before_completing_date(tmp_path, monkeypatch):
    monkeypatch.setenv("PANEL_TUSHARE_RETRY_DELAY_SEC", "0")
    vendor = Vendor()
    attempts = {}

    def request(endpoint, **query):
        key = query.get("trade_date", "")
        if endpoint == "daily":
            attempts[key] = attempts.get(key, 0) + 1
            if attempts[key] == 1:
                return pd.DataFrame(columns=ENDPOINTS["daily"].fields)
        return vendor(endpoint, **query)

    result = update_panel(args(tmp_path, end="20240102"), cfg=cfg(tmp_path), request=request)
    assert result["rows"] == 2 and attempts["20240102"] == 2


def test_catalog_failure_reuses_the_exact_previous_sidecar_identity(tmp_path):
    vendor = Vendor()
    first = update_panel(args(tmp_path), cfg=cfg(tmp_path), request=vendor)
    before = (Path(first["output"]).parent / "stock_basic.csv").read_bytes()
    vendor.failed.add("stock_basic")
    second = update_panel(args(tmp_path, mode="repair", fields="net_mf_amount"), cfg=cfg(tmp_path), request=vendor)
    assert (Path(second["output"]).parent / "stock_basic.csv").read_bytes() == before


def test_progress_channel_failure_does_not_cancel_data_publication(tmp_path, monkeypatch):
    from tools import update_panel_online as module

    real_write = module.write_json

    def denied(path, value):
        if Path(path) == tmp_path / "progress.json":
            raise PermissionError("progress reader holds file")
        return real_write(path, value)

    monkeypatch.setattr(module, "write_json", denied)
    options = args(tmp_path, end="20240102")
    options.progress_json = str(tmp_path / "progress.json")
    result = update_panel(options, cfg=cfg(tmp_path), request=Vendor())
    assert result["rows"] == 2 and options.progress_json == ""


@pytest.mark.parametrize("verify", [False, True])
def test_supplier_price_inconsistency_warns_and_preserves_original_rows_and_prices(tmp_path, capsys, verify):
    vendor = Vendor()
    original = {"open": 15.5, "high": 18.3, "low": 17.5, "close": 17.7, "vol": 1044.0}
    vendor.revisions[("daily", "000001.SZ", "20240102")] = original
    options = args(tmp_path)
    options.verify = verify
    result = update_panel(options, cfg=cfg(tmp_path), request=vendor)
    frame = pd.read_parquet(result["output"])
    assert result["rows"] == len(frame) == 5
    row = frame.loc[frame.stock_code.eq("000001.SZ") & frame.trade_date.eq(pd.Timestamp("20240102"))].iloc[0]
    assert {name: row[name] for name in ("open", "high", "low", "close")} == {
        name: original[name] for name in ("open", "high", "low", "close")
    }
    assert row.volume == 104400.0
    warning = capsys.readouterr().err
    assert "[PANEL_DATA_WARN]" in warning and "retained original rows and prices" in warning
    assert "000001.SZ" in warning and "20240102" in warning and "'low': 17.5" in warning
    summary = json.loads((tmp_path / "stock_daily.anomalies.json").read_text())
    assert summary["count"] == 1 and summary["status"] == "completed"
    with (tmp_path / "stock_daily.anomalies.csv").open(encoding="utf-8-sig", newline="") as stream:
        recorded = list(csv.DictReader(stream))
    assert len(recorded) == 1 and recorded[0]["stock_code"] == "000001.SZ"
    assert float(recorded[0]["open"]) == 15.5 and float(recorded[0]["volume_lots"]) == 1044.0


def test_anomaly_report_records_every_row_once_and_keeps_bounded_metadata(tmp_path):
    from tools.update_panel_online import PanelDataWarnings

    frame = pd.DataFrame(
        [
            {
                "ts_code": f"{code:06d}.SZ",
                "trade_date": "19911107",
                "open": 15.5,
                "high": 18.3,
                "low": 17.5,
                "close": 17.7,
                "vol": 1044.0,
            }
            for code in range(30)
        ]
    )
    report = PanelDataWarnings(tmp_path / "panel.parquet")
    report.record("19911107", frame)
    report.record("19911107", frame)
    report.finish("completed")
    summary = json.loads(report.summary_path.read_text())
    assert summary["count"] == 30 and summary["status"] == "completed"
    assert report.summary_path.stat().st_size < 1024
    with report.csv_path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 30 and rows[-1]["stock_code"] == "000029.SZ"
    replacement = PanelDataWarnings(tmp_path / "panel.parquet")
    assert replacement.summary["report_id"] != summary["report_id"]
    assert json.loads(report.summary_path.read_text())["count"] == 0


def test_resuming_cached_daily_data_rebuilds_the_current_anomaly_report(tmp_path):
    vendor = Vendor()
    vendor.revisions[("daily", "000001.SZ", "20240102")] = {"open": 8.0, "low": 9.0}
    update_panel(args(tmp_path, end="20240102"), cfg=cfg(tmp_path), request=vendor)
    first = json.loads((tmp_path / "stock_daily.anomalies.json").read_text())
    vendor.calls.clear()
    update_panel(args(tmp_path, end="20240102"), cfg=cfg(tmp_path), request=vendor)
    second = json.loads((tmp_path / "stock_daily.anomalies.json").read_text())
    assert second["report_id"] != first["report_id"] and second["count"] == first["count"] == 1
    assert not any(endpoint == "daily" for endpoint, query in vendor.calls)


def test_anomalies_remain_available_when_a_later_date_fails(tmp_path):
    vendor = Vendor()
    vendor.revisions[("daily", "000001.SZ", "20240102")] = {"open": 8.0, "low": 9.0}

    def request(endpoint, **query):
        if endpoint == "daily" and query["trade_date"] == "20240103":
            raise DataSourceError("later date unavailable")
        return vendor(endpoint, **query)

    options = args(tmp_path)
    options.workers = "1"
    with pytest.raises(DataSourceError, match="later date unavailable"):
        update_panel(options, cfg=cfg(tmp_path), request=request)
    summary = json.loads((tmp_path / "stock_daily.anomalies.json").read_text())
    assert summary["status"] == "failed" and summary["count"] == 1
    with (tmp_path / "stock_daily.anomalies.csv").open(encoding="utf-8-sig", newline="") as stream:
        assert len(list(csv.DictReader(stream))) == 1


@pytest.mark.parametrize("value", [0.0, -1.0, np.inf, np.nan])
def test_unusable_numeric_prices_still_fail_without_publishing(tmp_path, value):
    vendor = Vendor()
    vendor.revisions[("daily", "000001.SZ", "20240102")] = {"open": value}
    with pytest.raises(DataValidationError):
        update_panel(args(tmp_path, end="20240102"), cfg=cfg(tmp_path), request=vendor)
    assert not (tmp_path / "stock_daily.parquet").exists()


def test_price_failure_is_reported_before_waiting_for_names_and_cancels_names(tmp_path, monkeypatch, capsys):
    from tools import update_panel_online as online

    names_started, failure_reported, names_cancelled = threading.Event(), threading.Event(), threading.Event()
    errors = []
    vendor = Vendor()

    def names(fetch, *a, **k):
        names_started.set()
        assert failure_reported.wait(3), "price failure must be reported before waiting for names"
        try:
            fetch("namechange", {"ts_code": "000001.SZ"})
        except CancelledError:
            names_cancelled.set()
            raise

    def request(endpoint, **query):
        if endpoint == "daily":
            assert names_started.wait(3)
            raise DataSourceError("daily failed for 20240102")
        return vendor(endpoint, **query)

    def progress(options, stage, **details):
        if stage == "failed":
            errors.append(details["error"])
            failure_reported.set()

    monkeypatch.setattr(online, "collect_name_history", names)
    monkeypatch.setattr(online, "report_progress", progress)
    options = args(tmp_path, end="20240102")
    options.workers = "1"
    with pytest.raises(DataSourceError, match="daily failed for 20240102"):
        update_panel(options, cfg=cfg(tmp_path), request=request)
    assert failure_reported.is_set() and names_cancelled.is_set()
    assert errors == ["daily failed for 20240102"]
    assert "daily failed for 20240102" in capsys.readouterr().err
    assert not (tmp_path / "stock_daily.parquet").exists()


def test_name_failure_stops_price_download_before_all_dates(tmp_path, monkeypatch):
    from tools import update_panel_online as online

    names_failed = threading.Event()
    vendor = Vendor()
    dates = []

    def names(*a, **k):
        names_failed.set()
        raise DataSourceError("name history failed")

    def request(endpoint, **query):
        if endpoint == "daily":
            assert names_failed.wait(3)
            dates.append(query["trade_date"])
        return vendor(endpoint, **query)

    monkeypatch.setattr(online, "collect_name_history", names)
    options = args(tmp_path)
    options.workers = "1"
    with pytest.raises(DataSourceError, match="name history failed"):
        update_panel(options, cfg=cfg(tmp_path), request=request)
    assert dates == ["20240102"]
    assert not (tmp_path / "stock_daily.parquet").exists()
