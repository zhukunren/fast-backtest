from __future__ import annotations

import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import tools._support.panel_build_enrichment as enrichment
import tools.update_panel_online as online
from core.exceptions import DataValidationError
from core.panel_identity import validate_manifest_identity_contract
from core.research_identity import sha256_file
from tools._support.panel_build_moneyflow import (
    FLOAT_SHARE_FIELD,
    TOTAL_SHARE_FIELD,
    attach_moneyflow,
    attach_raw_field,
    fetch_moneyflow,
    fetch_raw_field,
    normalize_moneyflow,
    normalize_raw_field,
)


def _flow(date="20240102", codes=("300002.SZ", "300001.SZ"), values=(-2.5, 0.0)):
    return pd.DataFrame({"ts_code": codes, "trade_date": date, "net_mf_amount": values})


def _panel(tmp_path):
    output = tmp_path / "stock_daily.parquet"
    frame = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["20240103", "20240102", "20240103", "20240102"]),
            "stock_code": ["300002.SZ", "300001.SZ", "300001.SZ", "300002.SZ"],
            "open": [10.0, 20.0, 21.0, 11.0],
            "high": [11.0, 22.0, 22.0, 12.0],
            "low": [9.0, 19.0, 20.0, 10.0],
            "close": [10.5, 21.0, 21.5, 11.5],
            "volume": [100.0, 200.0, 300.0, 400.0],
            "amount": [105.0, 420.0, 645.0, 460.0],
        }
    )
    frame.to_parquet(output, index=False)
    calendar = pd.DataFrame({"cal_date": ["20240101", "20240102", "20240103"], "is_open": [0, 1, 1]})
    calendar.to_csv(tmp_path / "trade_calendar.csv", index=False)
    pd.DataFrame({"ts_code": ["300001.SZ", "300002.SZ"]}).to_csv(tmp_path / "stock_basic.csv", index=False)
    sidecars = {
        name: {"file": f"{name}.csv", "file_sha256": sha256_file(tmp_path / f"{name}.csv"), "rows": count}
        for name, count in (("trade_calendar", 3), ("stock_basic", 2))
    }
    online._write_manifest(
        output=output,
        stats=online._stats(frame),
        sidecars=sidecars,
        source="tushare_daily",
        mode="incremental",
        start_date="20240102",
        end_date="20240103",
    )
    args = SimpleNamespace(
        start_date="20240102", end_date="20240103", progress_every=1, quiet=True, dry_run=False, json_out=""
    )
    return output, frame, args


def test_transport_paginates_and_does_not_fabricate_missing_values():
    calls = []
    rows = pd.concat([_flow(), _flow(codes=("688001.SH",), values=(np.nan,))], ignore_index=True)

    def request(**kwargs):
        calls.append(kwargs["offset"])
        return rows.iloc[kwargs["offset"] : kwargs["offset"] + kwargs["limit"]]

    result = fetch_moneyflow(request, trade_date="20240102", page_size=2)
    assert calls == [0, 2]
    assert result.net_mf_amount.tolist()[:2] == [-2.5, 0.0]
    assert pd.isna(result.net_mf_amount.iloc[2])


def test_transport_rejects_repeated_pagination_and_wrong_market_date():
    with pytest.raises(DataValidationError, match="repeats"):
        fetch_moneyflow(lambda **kwargs: _flow(), trade_date="20240102", page_size=2)
    with pytest.raises(DataValidationError, match="different trade date"):
        normalize_moneyflow(_flow("20240103"), trade_date="20240102")
    duplicate = pd.concat([_flow(), _flow()], ignore_index=True)
    with pytest.raises(DataValidationError, match="duplicate"):
        normalize_moneyflow(duplicate)


def test_attachment_preserves_price_keys_dtypes_order_and_nulls():
    prices = pd.DataFrame(
        {
            "ts_code": ["688001.SH", "300001.SZ", "300002.SZ"],
            "trade_date": ["20240102"] * 3,
            "close": np.array([3, 4, 5], dtype=np.float32),
        }
    )
    attached = attach_moneyflow(prices, _flow())
    pd.testing.assert_frame_equal(attached[prices.columns], prices, check_exact=True)
    assert attached.net_mf_amount.iloc[1:].tolist() == [0.0, -2.5]
    assert pd.isna(attached.net_mf_amount.iloc[0])


def test_enrichment_verifies_every_original_value_and_keeps_sidecars(tmp_path):
    output, before, args = _panel(tmp_path)
    sidecar_hash = sha256_file(tmp_path / "stock_basic.csv")
    result = enrichment.enrich_moneyflow(args, output=output, fetch_day=lambda day: _flow(day))
    after = pd.read_parquet(output)
    pd.testing.assert_frame_equal(after[before.columns], before, check_exact=True)
    assert after.net_mf_amount.tolist() == [-2.5, 0.0, 0.0, -2.5]
    manifest = json.loads(output.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    validate_manifest_identity_contract(manifest)
    assert manifest["file_sha256"] == sha256_file(output)
    assert manifest["source_config"]["field_sources"]["net_mf_amount"]["source_table"] == "moneyflow"
    assert result["verify"]["base_columns_exact"]
    assert result["verify"]["matched_non_null_rows"] == len(before)
    assert sha256_file(tmp_path / "stock_basic.csv") == sidecar_hash


def test_failed_fetch_keeps_published_pair_and_resume_skips_completed_days(tmp_path):
    output, before, args = _panel(tmp_path)
    original = output.read_bytes(), output.with_suffix(".manifest.json").read_bytes()

    def fail_second(day):
        if day == "20240103":
            raise RuntimeError("network unavailable")
        return _flow(day)

    with pytest.raises(RuntimeError, match="network"):
        enrichment.enrich_moneyflow(args, output=output, fetch_day=fail_second)
    assert (output.read_bytes(), output.with_suffix(".manifest.json").read_bytes()) == original
    requests = []

    def resume(day):
        requests.append(day)
        return _flow(day)

    enrichment.enrich_moneyflow(args, output=output, fetch_day=resume)
    assert requests == ["20240103"]
    pd.testing.assert_frame_equal(pd.read_parquet(output)[before.columns], before, check_exact=True)


def test_manifest_publication_failure_restores_original_price_file(tmp_path, monkeypatch):
    output, _, args = _panel(tmp_path)
    original = output.read_bytes(), output.with_suffix(".manifest.json").read_bytes()
    replace = enrichment.os.replace

    def fail_manifest(source, target):
        if target == output.with_suffix(".manifest.json"):
            raise OSError("manifest publication failed")
        return replace(source, target)

    monkeypatch.setattr(enrichment.os, "replace", fail_manifest)
    with pytest.raises(OSError, match="manifest publication"):
        enrichment.enrich_moneyflow(args, output=output, fetch_day=lambda day: _flow(day))
    assert (output.read_bytes(), output.with_suffix(".manifest.json").read_bytes()) == original


def test_dry_run_and_future_range_never_fetch_or_mutate_prices(tmp_path):
    output, _, args = _panel(tmp_path)
    original = output.read_bytes()
    args.dry_run = True
    result = enrichment.enrich_moneyflow(args, output=output, fetch_day=lambda day: pytest.fail("unexpected fetch"))
    assert result["request_count"] == 2 and output.read_bytes() == original
    args.end_date = "20240104"
    with pytest.raises(DataValidationError, match="cutoff"):
        enrichment.enrich_moneyflow(args, output=output, fetch_day=lambda day: pytest.fail("unexpected fetch"))


def test_incremental_daily_refresh_fetches_moneyflow_when_column_is_present(monkeypatch):
    prices = pd.DataFrame({"ts_code": ["300001.SZ"], "trade_date": ["20240102"], "close": [10.0]})
    pro = SimpleNamespace(daily=lambda **kwargs: prices)
    monkeypatch.setattr(online, "_call_with_retry", lambda call, **kwargs: call())
    monkeypatch.setattr(online, "_moneyflow", lambda *args, **kwargs: _flow())
    result = online._daily(
        pro, trade_date="20240102", columns=["trade_date", "stock_code", "close", "net_mf_amount"], token="test"
    )
    assert result.close.tolist() == [10.0]
    assert result.net_mf_amount.tolist() == [0.0]


def test_enrichment_preserves_multiple_batches_and_missing_raw_values(tmp_path, monkeypatch):
    output, before, args = _panel(tmp_path)
    monkeypatch.setattr(enrichment, "_BATCH_ROWS", 2)
    result = enrichment.enrich_moneyflow(
        args, output=output, fetch_day=lambda day: _flow(day, codes=("300001.SZ",), values=(0.0,))
    )
    after = pd.read_parquet(output)
    pd.testing.assert_frame_equal(after[before.columns], before, check_exact=True)
    assert result["verify"]["matched_non_null_rows"] == 2
    assert after.net_mf_amount.notna().tolist() == [False, True, True, False]
    assert after.net_mf_amount.dropna().tolist() == [0.0, 0.0]


def test_failed_rollback_retains_recoverable_original(tmp_path, monkeypatch):
    output, before, args = _panel(tmp_path)
    replace = enrichment.os.replace

    def fail_manifest_and_rollback(source, target):
        if target == output.with_suffix(".manifest.json") or str(source).endswith(".original"):
            raise OSError("injected replacement failure")
        return replace(source, target)

    monkeypatch.setattr(enrichment.os, "replace", fail_manifest_and_rollback)
    with pytest.raises(DataValidationError, match="original retained"):
        enrichment.enrich_moneyflow(args, output=output, fetch_day=lambda day: _flow(day))
    backups = sorted(tmp_path.glob("*.original"), key=lambda path: path.name.casefold())
    assert len(backups) == 1
    pd.testing.assert_frame_equal(pd.read_parquet(backups[0]), before, check_exact=True)


@pytest.mark.parametrize("mode", ["enrich-moneyflow", "enrich-float-share", "enrich-total-share"])
def test_enrichment_entry_rejects_a_strategy_specific_market_path(tmp_path, monkeypatch, mode):
    output, _, _ = _panel(tmp_path)
    cfg = SimpleNamespace(
        panel=SimpleNamespace(path=str(output), incomplete_ohlcv_policy="drop_warn"),
        paths=SimpleNamespace(repo_root=tmp_path),
    )
    monkeypatch.setattr(online, "get_config", lambda reload=True: cfg)
    args = online.build_parser().parse_args(
        [
            "--mode",
            mode,
            "--output",
            str(tmp_path / "another.parquet"),
            "--start-date",
            "20240102",
            "--end-date",
            "20240103",
        ]
    )
    with pytest.raises(DataValidationError, match="global panel.path"):
        online.update_panel(args)


def test_full_online_build_also_uses_raw_moneyflow(monkeypatch):
    prices = pd.DataFrame({"ts_code": ["300001.SZ"], "trade_date": ["20240102"], "close": [10.0]})
    import tushare

    monkeypatch.setattr(tushare, "pro_bar", lambda **kwargs: prices)
    monkeypatch.setattr(online, "_call_with_retry", lambda call, **kwargs: call())
    monkeypatch.setattr(online, "_moneyflow", lambda *args, **kwargs: _flow())
    result = online._pro_bar(
        object(),
        stock_code="300001.SZ",
        start_date="20240102",
        end_date="20240103",
        columns=["trade_date", "stock_code", "close", "net_mf_amount"],
        token="test",
    )
    assert result.close.tolist() == [10.0] and result.net_mf_amount.tolist() == [0.0]


@pytest.mark.parametrize("field", [FLOAT_SHARE_FIELD, TOTAL_SHARE_FIELD])
def test_raw_share_values_remain_raw_and_reject_negative_counts(field):
    raw = _flow(values=(20000.0, 10000.0)).rename(columns={"net_mf_amount": field})
    result = fetch_raw_field(lambda **kwargs: raw, field=field, trade_date="20240102")
    assert result[field].tolist() == [20000.0, 10000.0]
    invalid = raw.copy()
    invalid.loc[0, field] = -1
    with pytest.raises(DataValidationError, match="negative"):
        normalize_raw_field(invalid, field=field)
    with pytest.raises(DataValidationError, match="unsupported"):
        fetch_raw_field(lambda **kwargs: pytest.fail("unexpected request"), field="unregistered")


def test_float_share_enrichment_preserves_existing_flow_and_never_computes_cap(tmp_path):
    output, before, args = _panel(tmp_path)
    before["net_mf_amount"] = [np.nan, 0.0, -3.0, 2.0]
    before.to_parquet(output, index=False)
    manifest = json.loads(output.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    online._write_manifest(
        output=output,
        stats=online._stats(before),
        sidecars=manifest["sidecars"],
        source="tushare_daily",
        mode="incremental",
        start_date="20240102",
        end_date="20240103",
    )

    def shares(day):
        return _flow(day, values=(20000.0, 10000.0)).rename(columns={"net_mf_amount": FLOAT_SHARE_FIELD})

    result = enrichment.enrich_raw_field(args, output=output, fetch_day=shares, field=FLOAT_SHARE_FIELD)
    after = pd.read_parquet(output)
    pd.testing.assert_frame_equal(after[before.columns], before, check_exact=True)
    assert after.float_share.tolist() == [20000.0, 10000.0, 10000.0, 20000.0]
    assert "net_mf_amount" in result["verify"]["preserved_columns"]
    stored = json.loads(output.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    assert set(stored["source_config"]["field_sources"]) == {"net_mf_amount", "float_share"}
    assert stored["source_config"]["field_sources"]["float_share"]["source_table"] == "daily_basic"
    assert result["mode"] == "enrich-float-share"


def test_default_price_update_makes_no_optional_raw_requests(monkeypatch):
    prices = pd.DataFrame({"ts_code": ["300001.SZ"], "trade_date": ["20240102"], "close": [10.0]})
    pro = SimpleNamespace(daily=lambda **kwargs: prices)
    monkeypatch.setattr(online, "_call_with_retry", lambda call, **kwargs: call())
    monkeypatch.setattr(online, "_moneyflow", lambda *args, **kwargs: pytest.fail("unexpected flow"))
    monkeypatch.setattr(online, "_float_share", lambda *args, **kwargs: pytest.fail("unexpected shares"))
    result = online._daily(pro, trade_date="20240102", columns=["stock_code", "trade_date", "close"], token="test")
    assert result.close.tolist() == [10.0]


def test_daily_and_full_refresh_attach_shares_without_altering_prices(monkeypatch):
    import tushare

    prices = pd.DataFrame({"ts_code": ["300001.SZ"], "trade_date": ["20240102"], "close": [10.0]})
    shares = _flow(values=(20000.0, 10000.0)).rename(columns={"net_mf_amount": FLOAT_SHARE_FIELD})
    attached = attach_raw_field(prices, shares, field=FLOAT_SHARE_FIELD)
    pd.testing.assert_frame_equal(attached[prices.columns], prices, check_exact=True)
    monkeypatch.setattr(online, "_call_with_retry", lambda call, **kwargs: call())
    monkeypatch.setattr(online, "_float_share", lambda *args, **kwargs: shares)
    monkeypatch.setattr(tushare, "pro_bar", lambda **kwargs: prices)
    pro = SimpleNamespace(daily=lambda **kwargs: prices)
    columns = ["trade_date", "stock_code", "close", "float_share"]
    daily = online._daily(pro, trade_date="20240102", columns=columns, token="test")
    full = online._pro_bar(
        pro, stock_code="300001.SZ", start_date="20240102", end_date="20240103", columns=columns, token="test"
    )
    assert daily.float_share.tolist() == full.float_share.tolist() == [10000.0]
    assert daily.close.tolist() == full.close.tolist() == [10.0]


@pytest.mark.parametrize("field", [FLOAT_SHARE_FIELD, TOTAL_SHARE_FIELD])
def test_share_input_catalog_has_explicit_nullable_unit(field):
    from strategies.authoring.fields import field_definition, validate_declared_fields

    definition = field_definition(field)
    assert definition.unit == "ten_thousand_shares" and definition.nullable
    assert validate_declared_fields(required_fields=["close", field], price_columns=[field]) == ()


def test_total_share_enrichment_preserves_float_flow_and_prices(tmp_path):
    output, before, args = _panel(tmp_path)
    before["net_mf_amount"] = [np.nan, 0.0, -3.0, 2.0]
    before["float_share"] = [20000.0, 10000.0, 10000.0, 20000.0]
    before.to_parquet(output, index=False)
    previous = json.loads(output.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    online._write_manifest(
        output=output,
        stats=online._stats(before),
        sidecars=previous["sidecars"],
        source="tushare_daily",
        mode="incremental",
        start_date="20240102",
        end_date="20240103",
    )

    def issued(day):
        return _flow(day, values=(50000.0, 30000.0)).rename(columns={"net_mf_amount": TOTAL_SHARE_FIELD})

    result = enrichment.enrich_raw_field(args, output=output, fetch_day=issued, field=TOTAL_SHARE_FIELD)
    after = pd.read_parquet(output)
    pd.testing.assert_frame_equal(after[before.columns], before, check_exact=True)
    assert after.total_share.tolist() == [50000.0, 30000.0, 30000.0, 50000.0]
    assert set(result["verify"]["preserved_columns"]) == set(before.columns)
    assert result["mode"] == "enrich-total-share"
    stored = json.loads(output.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    assert set(stored["source_config"]["field_sources"]) == {"net_mf_amount", "float_share", "total_share"}


def test_total_share_daily_and_full_refresh(monkeypatch):
    import tushare

    prices = pd.DataFrame({"ts_code": ["300001.SZ"], "trade_date": ["20240102"], "close": [10.0]})
    raw = _flow(values=(50000.0, 30000.0)).rename(columns={"net_mf_amount": TOTAL_SHARE_FIELD})
    monkeypatch.setattr(online, "_call_with_retry", lambda call, **kwargs: call())
    monkeypatch.setattr(online, "_total_share", lambda *args, **kwargs: raw)
    monkeypatch.setattr(tushare, "pro_bar", lambda **kwargs: prices)
    pro = SimpleNamespace(daily=lambda **kwargs: prices)
    columns = ["trade_date", "stock_code", "close", "total_share"]
    daily = online._daily(pro, trade_date="20240102", columns=columns, token="test")
    full = online._pro_bar(
        pro, stock_code="300001.SZ", start_date="20240102", end_date="20240103", columns=columns, token="test"
    )
    assert daily.total_share.tolist() == full.total_share.tolist() == [30000.0]
    assert daily.close.tolist() == full.close.tolist() == [10.0]
