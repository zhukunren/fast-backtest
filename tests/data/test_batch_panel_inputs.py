from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from app.backtest_session_service import run_backtest_session
from app.offline_smoke_service import (
    build_offline_smoke_panel,
    materialize_offline_smoke_data,
    offline_smoke_environment,
)
from app.runtime_host import RuntimeHost
from app.runtime_request import SessionRequest
from backtest.context import prepare_backtest
from backtest.orchestration import run_prepared_backtest
from config import apply_config_overrides, get_config
from core.constants import COL_UNIVERSE_ELIGIBLE
from core.contracts.execution import get_execution_policy
from core.exceptions import DataValidationError
from data.batch_panel_inputs import BatchPanelInputs, resolve_batch_market_root
from strategies.api import load_strategy_descriptor
from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result


@pytest.fixture
def batch_inputs_config(tmp_path):
    sample = tmp_path / "data"
    materialize_offline_smoke_data(sample)
    with offline_smoke_environment(sample, output_root=tmp_path / "run"):
        yield apply_config_overrides(
            get_config(reload=True),
            {
                "panel.daily_fields": (),
                "run.exec_sell_timing": "next_open",
                "run.exec_allow_after_hours_fixed_price_sell": False,
            },
        )


@pytest.mark.parametrize("engine", ["legacy", "slot", "broker", "slot_broker", "target_weight"])
def test_mapped_cold_and_warm_runs_preserve_financial_results(batch_inputs_config, tmp_path, engine):
    overrides = {"portfolio.engine": engine}
    if engine == "target_weight":
        overrides["strategy.module"] = "strategy_library.builtin.target_weight_smoke"
    cfg = apply_config_overrides(batch_inputs_config, overrides)

    def compute(inputs=None):
        descriptor = load_strategy_descriptor(cfg.strategy.module, reload_module=True)
        prepared = prepare_backtest(
            cfg=cfg,
            spec=descriptor.spec,
            execution_policy=get_execution_policy(cfg),
            risk_cfg=descriptor.risk_control,
            strategy=descriptor.strategy,
            strategy_descriptor=descriptor,
        )
        return financial_digest_from_result(
            run_prepared_backtest(prepared, run_id="batch-parity", market_inputs=inputs)
        )

    expected = compute()
    inputs = BatchPanelInputs(tmp_path / "mapped", cfg=cfg)
    try:
        with inputs.run_scope():
            assert compute(inputs) == expected
        misses = inputs.misses
        with inputs.run_scope():
            assert compute(inputs) == expected
        assert inputs.hits > 0 and inputs.misses == misses
        assert inputs.stats()["view_builds"] == 1
        assert inputs.stats()["lease_hit_sec"] > 0
    finally:
        inputs.close()
    reopened = BatchPanelInputs(tmp_path / "mapped", cfg=cfg)
    try:
        with reopened.run_scope():
            assert compute(reopened) == expected
        assert reopened.stats()["view_builds"] == 0
        assert reopened.stats()["view_opens"] == 1
    finally:
        reopened.close()


def test_shared_market_cache_is_separate_from_data_and_run(tmp_path):
    run = tmp_path / "run"
    source = tmp_path / "source"
    default = run / "market_inputs"
    assert resolve_batch_market_root(default, None, run, source) == default
    assert resolve_batch_market_root(default, tmp_path / "shared", run, source) == tmp_path / "shared"
    for invalid in (run, default, source / "cache", tmp_path):
        with pytest.raises(ValueError, match="separate"):
            resolve_batch_market_root(default, invalid, run, source)


def test_standard_session_borrows_published_panel_and_leaves_misses_to_parquet(
    batch_inputs_config, tmp_path, monkeypatch
):
    cfg = apply_config_overrides(batch_inputs_config, {"portfolio.engine": "slot_broker"})
    request = SessionRequest.from_config(cfg)
    root = tmp_path / "shared_market"
    root.mkdir()
    host = RuntimeHost(market_cache_dir=root)

    def run():
        outcome = run_backtest_session(request, runtime_host=host, print_summary=False)
        assert outcome.result is not None
        return financial_digest_from_result(outcome.result)

    try:
        expected = run()
        assert host.stats()["market_inputs"]["uncached_views"] == 1
        assert host.stats()["market_inputs"]["view_builds"] == 0
        assert not any(root.glob("views/*/current.json"))

        publisher = BatchPanelInputs(root, cfg=cfg, cache_projected_views=True)
        try:
            with monkeypatch.context() as patch:
                patch.setattr(host, "borrow_market_inputs", lambda *_: publisher.run_scope())
                assert run() == expected
            assert publisher.stats()["view_builds"] == 1
        finally:
            publisher.close()

        def unexpected_cold_read(*_args, **_kwargs):
            pytest.fail("the published view should bypass the Parquet reader")

        with monkeypatch.context() as patch:
            patch.setattr(BatchPanelInputs, "_read_uncached", unexpected_cold_read)
            assert run() == expected
        assert host.stats()["market_inputs"]["view_opens"] == 1
        assert host.stats()["market_inputs"]["verified_view_opens"] == 1
        assert host.stats()["market_inputs"]["column_reads"] == 0
        assert run() == expected
        assert host.stats()["market_inputs"]["verified_view_opens"] == 0

        arrays = sorted(root.glob("views/*/versions/*/arrays/*.npy"), key=lambda path: str(path).casefold())
        old_stat = arrays[0].stat()
        with arrays[0].open("r+b") as stream:
            stream.seek(-1, os.SEEK_END)
            value = stream.read(1)[0]
            stream.seek(-1, os.SEEK_END)
            stream.write(bytes([value ^ 1]))
        os.utime(arrays[0], ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
        assert run() == expected
        assert host.stats()["market_inputs"]["uncached_views"] == 1
    finally:
        host.close()


def test_borrowed_inputs_are_readonly_and_mutation_invalidates_batch(batch_inputs_config, tmp_path):
    cfg = batch_inputs_config
    inputs = BatchPanelInputs(tmp_path / "mapped", cfg=cfg)
    try:
        with inputs.run_scope():
            panel = inputs.load(
                cfg=cfg,
                stock_codes=["300001.SZ"],
                start_date=cfg.backtest.start_time,
                end_date=cfg.backtest.end_time,
                columns=None,
            )
            assert isinstance(panel.columns["close"], np.ndarray)
            assert not panel.columns["close"].flags.writeable
            with pytest.raises(ValueError):
                panel.columns["close"][0] = 999
        calendar = next(path for path in inputs.files if path.name == "trade_calendar.csv")
        calendar.write_bytes(calendar.read_bytes() + b"\n")
        with pytest.raises(DataValidationError, match="inputs changed"):
            with inputs.run_scope():
                pytest.fail("changed input admitted")
    finally:
        inputs.close()


def test_oversize_views_are_released_after_each_run(batch_inputs_config, tmp_path):
    cfg = batch_inputs_config
    inputs = BatchPanelInputs(tmp_path / "mapped", cfg=cfg, max_bytes=1)
    try:
        with inputs.run_scope():
            panel = inputs.load(
                cfg=cfg,
                stock_codes=["300001.SZ"],
                start_date=cfg.backtest.start_time,
                end_date=cfg.backtest.end_time,
                columns=None,
            )
            assert inputs.stats()["views"] == 0
            assert inputs.retention_headroom(panel) == 0
            assert inputs._temporary
        assert not inputs._temporary
        assert not inputs.store._mapped
    finally:
        inputs.close()


@pytest.mark.parametrize("adjustment", ["none", "hfq"])
def test_additional_columns_share_the_verified_market_rows(batch_inputs_config, tmp_path, monkeypatch, adjustment):
    from data import panel_hot_store
    from data.market_panel import read_price_panel

    cfg = apply_config_overrides(batch_inputs_config, {"panel.price_adjustment": adjustment})
    panel_path = Path(cfg.panel.path)
    csv = panel_path.parent / "prices" / "300001.SZ.csv"
    frame = pd.read_csv(csv)
    frame["adj_factor"] = 1 + np.arange(len(frame)) / 100
    frame["change"] = frame["close"] - frame["pre_close"]
    frame["flow"] = np.arange(len(frame), dtype=np.int64)
    frame.loc[3, "open"] = np.nan
    frame.to_csv(csv, index=False)
    build_offline_smoke_panel(panel_path.parent, panel_path)
    request = {"cfg": cfg, "stock_codes": ["300001.SZ"], "start_date": None, "end_date": None}
    expected = read_price_panel(**request, columns=["change", "flow"])
    scanned = []
    read = panel_hot_store._read_source_projection

    def record_read(*args, **kwargs):
        scanned.append(tuple(kwargs["columns"]))
        return read(*args, **kwargs)

    monkeypatch.setattr(panel_hot_store, "_read_source_projection", record_read)
    inputs = BatchPanelInputs(tmp_path / "mapped", cfg=cfg)
    try:
        with inputs.run_scope():
            first = inputs.load(**request, columns=["change"])
            second = inputs.load(**request, columns=["change", "flow"])
            narrow = inputs.load(**request, columns=["flow"])
            assert first.index is second.index is narrow.index
            assert first.columns["close"] is second.columns["close"]
            assert first.columns["change"] is second.columns["change"]
            assert narrow.columns["flow"] is second.columns["flow"]
            assert "change" not in narrow.columns and "flow" not in first.columns
            assert first.row_count == len(frame) - 1
            for name in ("close", "change", "flow"):
                np.testing.assert_array_equal(second.columns[name], expected[name].to_numpy())
            with pytest.raises(ValueError):
                second.columns["flow"].setflags(write=True)
        assert len(scanned) == 3 and "change" not in scanned[0] and "flow" not in scanned[0]
        assert scanned[1:] == [("stock_code", "trade_date", "change"), ("stock_code", "trade_date", "flow")]
        assert inputs.stats()["view_builds"] == 1 and inputs.stats()["columns_loaded"] == 2
    finally:
        inputs.close()


def test_row_space_copy_is_reserved_before_retaining_hot_window(batch_inputs_config, tmp_path):
    from quant_runtime.row_space import RowSpace

    cfg = batch_inputs_config
    request = dict(cfg=cfg, stock_codes=["300001.SZ"], start_date=None, end_date=None, columns=None)
    root = tmp_path / "mapped"
    inputs = BatchPanelInputs(root, cfg=cfg)
    try:
        with inputs.run_scope():
            panel = inputs.load(**request)
            window = next(iter(inputs._leases.values()))
            row_space = RowSpace.from_panel(panel)
            local_layout = row_space._layout
            copied = sum(
                getattr(local_layout, name).nbytes
                for name in (
                    "stock_id_by_row",
                    "stock_offsets",
                    "trade_dates",
                    "date_id_by_row",
                    "rows_by_date",
                    "date_offsets",
                    "next_row_by_row",
                )
                if getattr(local_layout, name) is not getattr(panel.index, name)
            )
            required = window.lease.snapshot.mapped_size_bytes + copied
            assert copied > 0
            assert inputs.stats()["mapped_bytes"] >= required
            assert inputs.retention_headroom(panel) <= inputs.max_bytes - required
            identity = row_space.identity()
    finally:
        inputs.close()
    limited = BatchPanelInputs(root, cfg=cfg, max_bytes=required - 1)
    try:
        with limited.run_scope():
            temporary = limited.load(**request)
            assert limited.stats()["views"] == 0
            assert limited.retention_headroom(temporary) == 0
            assert RowSpace.from_panel(temporary).identity() == identity
    finally:
        limited.close()
    assert row_space.identity() == identity


def test_replacing_projections_releases_their_mapped_mask_reservations(batch_inputs_config, tmp_path, monkeypatch):
    cfg = batch_inputs_config
    inputs = BatchPanelInputs(tmp_path / "mapped", cfg=cfg)
    open_view = inputs.store.open
    mask_path = tmp_path / "eligible.npy"

    def open_with_mapped_eligibility(*args, **kwargs):
        lease = open_view(*args, **kwargs)
        panel = lease.panel
        np.save(mask_path, np.ones(panel.row_count, dtype=bool))
        mask = np.load(mask_path, mmap_mode="r")
        lease._mapped.panel = replace(panel, columns={**panel.columns, COL_UNIVERSE_ELIGIBLE: mask})
        return lease

    monkeypatch.setattr(inputs.store, "open", open_with_mapped_eligibility)
    try:
        with inputs.run_scope():
            request = (cfg, ["300001.SZ"], None, None)
            key, window = inputs._get_window(*request, ["open", "close"])
            base_size = window.size
            mask_bytes = window.projection.universe_eligible.nbytes
            projected = inputs._project_window(key, window, *request, ["open", COL_UNIVERSE_ELIGIBLE], False)
            assert window.size == base_size + mask_bytes
            annotated = inputs.annotate(projected, cfg=cfg, industry_map=None)
            assert annotated.universe_eligible is projected.universe_eligible
            assert inputs.stats()["annotation_retained_bytes"] >= mask_bytes
            assert window.size == base_size + mask_bytes + inputs.stats()["annotation_retained_bytes"]
            inputs._project_window(key, window, *request, ["close"], False)
            assert window.size == base_size
            assert inputs.stats()["annotation_retained_bytes"] == 0
    finally:
        inputs.close()


def test_annotation_budget_hits_rejections_and_industry_identity(batch_inputs_config, tmp_path):
    cfg = batch_inputs_config
    retention_changes = []
    inputs = BatchPanelInputs(tmp_path / "mapped", cfg=cfg, before_retention_change=lambda: retention_changes.append(1))
    try:
        with inputs.run_scope():
            panel = inputs.load(
                cfg=cfg,
                stock_codes=["300001.SZ"],
                start_date=cfg.backtest.start_time,
                end_date=cfg.backtest.end_time,
                columns=None,
            )
            raw_size = inputs.stats()["mapped_bytes"]
            inputs.max_bytes = raw_size
            first = inputs.annotate(panel, cfg=cfg, industry_map={"300001.SZ": "A"})
            assert inputs.stats()["annotation_admission_rejections"] == 1
            assert id(panel) not in inputs._annotations
            assert len(retention_changes) == 1
            inputs.max_bytes = raw_size + inputs.stats()["annotation_bytes"] + 1024
            second = inputs.annotate(panel, cfg=cfg, industry_map={"300001.SZ": "A"})
            assert inputs.annotate(panel, cfg=cfg, industry_map={"300001.SZ": "A"}) is second
            assert len(retention_changes) == 2
            np.testing.assert_array_equal(first.columns["stock_name"], second.columns["stock_name"])
            other = inputs.annotate(panel, cfg=cfg, industry_map={"300001.SZ": "B"})
            assert other is not second
            assert set(other.columns["industry"]) == {"B"}
            assert set(second.columns["industry"]) == {"A"}
            assert "industry" not in panel.columns
            assert inputs.stats()["mapped_bytes"] <= inputs.max_bytes
            assert inputs.retention_headroom(other) == inputs.max_bytes - inputs.stats()["mapped_bytes"]
            assert len(retention_changes) == 3
    finally:
        inputs.close()
    assert len(retention_changes) == 4


def test_disk_view_limit_uses_canonical_reader_for_new_shapes(batch_inputs_config, tmp_path):
    cfg = batch_inputs_config
    inputs = BatchPanelInputs(tmp_path / "mapped", cfg=cfg, max_disk_views=1)
    try:
        with inputs.run_scope():
            inputs.load(
                cfg=cfg,
                stock_codes=["300001.SZ"],
                start_date=cfg.backtest.start_time,
                end_date=cfg.backtest.end_time,
                columns=None,
            )
        with inputs.run_scope():
            panel = inputs.load(
                cfg=cfg, stock_codes=["300001.SZ"], start_date="20250201", end_date=cfg.backtest.end_time, columns=None
            )
            assert panel.row_count > 0
        assert inputs.stats()["uncached_views"] == 1
        assert len(list((tmp_path / "mapped" / "views").glob("*/current.json"))) == 1
    finally:
        inputs.close()


def test_shared_cache_refreshes_an_existing_shape_at_capacity(batch_inputs_config, tmp_path):
    cfg = batch_inputs_config
    root = tmp_path / "shared"
    request = {
        "cfg": cfg,
        "stock_codes": ["300001.SZ"],
        "start_date": cfg.backtest.start_time,
        "end_date": cfg.backtest.end_time,
        "columns": None,
    }
    first = BatchPanelInputs(root, cfg=cfg, max_disk_views=1)
    try:
        with first.run_scope():
            prices = first.load(**request).columns["close"].copy()
        source = next(path for path in first.files if path.name == "stock_basic.csv")
    finally:
        first.close()
    stat = source.stat()
    os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    updated = BatchPanelInputs(root, cfg=cfg, max_disk_views=1)
    try:
        with updated.run_scope():
            np.testing.assert_array_equal(updated.load(**request).columns["close"], prices)
        assert updated.stats()["view_builds"] == 1
        assert len(list((root / "views").glob("*/current.json"))) == 1
        assert len(list((root / "views").glob("*/versions/*"))) == 1
    finally:
        updated.close()


def test_nullable_text_columns_keep_original_values(batch_inputs_config, tmp_path, monkeypatch):
    from data.market_panel import read_price_panel

    cfg = batch_inputs_config
    frame = read_price_panel(["300001.SZ"], cfg=cfg)
    frame["category"] = [None, "", *("A" for _ in range(len(frame) - 2))]
    inputs = BatchPanelInputs(tmp_path / "mapped", cfg=cfg)
    monkeypatch.setattr("data.market_panel.read_price_panel", lambda *args, **kwargs: frame)
    try:
        with inputs.run_scope():
            panel = inputs.load(
                cfg=cfg, stock_codes=["300001.SZ"], start_date=None, end_date=None, columns=["category"]
            )
            assert panel.columns["category"][0] is None
            assert panel.columns["category"][1] == ""
        assert inputs.stats()["uncached_views"] == 1
        assert inputs.stats()["views"] == 0
    finally:
        inputs.close()


def _daily_st_load_request(cfg, codes):
    return dict(
        requested_codes=codes,
        start_read=cfg.backtest.start_time,
        end_read=cfg.backtest.end_time,
        cfg=cfg,
        spec=SimpleNamespace(price_columns=()),
        descriptor=SimpleNamespace(advanced=SimpleNamespace(auxiliary_data=(), reference_series=())),
        pit_snapshot=None,
        strategy_data_inputs=None,
        stock_industry_map=None,
        universe_df=None,
        source="parquet",
        profile_timing=False,
        timings={},
    )


def test_daily_st_uses_historical_names_and_reuses_mask_across_projections(batch_inputs_config, tmp_path):
    from backtest.runners.batch_support import load_and_seal_panel, resolve_backtest_universe

    cfg = apply_config_overrides(batch_inputs_config, {"backtest.exclude_st": True})
    path = Path(cfg.panel.path)
    csv = path.parent / "prices" / "300001.SZ.csv"
    prices = pd.read_csv(csv)
    prices.loc[:4, "stock_name"] = ["Normal", " ＊st Alpha", None, "Normal again", " "]
    prices["extra_score"] = 1.0
    prices.to_csv(csv, index=False)
    catalog = path.parent / "stock_basic.csv"
    pd.read_csv(catalog).assign(stock_name="*ST Today").to_csv(catalog, index=False)
    build_offline_smoke_panel(path.parent, path)
    codes = list(resolve_backtest_universe(cfg=cfg).stock_code_list)
    assert codes == ["300001.SZ"]
    request = _daily_st_load_request(cfg, codes)
    ordinary, _, _ = load_and_seal_panel(**request)
    assert ordinary.universe_eligible[:5].tolist() == [True, False, False, True, False]
    assert ordinary.row_count == len(prices)
    inputs = BatchPanelInputs(tmp_path / "mapped", cfg=cfg)
    try:
        first_mask = None
        for fields in [(), ("extra_score",), ()]:
            request["spec"].price_columns = fields
            with inputs.run_scope():
                cached, _, _ = load_and_seal_panel(**request, market_inputs=inputs)
                np.testing.assert_array_equal(cached.universe_eligible, ordinary.universe_eligible)
                np.testing.assert_array_equal(cached.columns["stock_name"], ordinary.columns["stock_name"])
                np.testing.assert_array_equal(cached.columns["close"], ordinary.columns["close"])
                assert cached.universe_eligible is not None
                if first_mask is None:
                    first_mask = cached.universe_eligible
                assert cached.universe_eligible is first_mask
                with pytest.raises(ValueError):
                    cached.universe_eligible.setflags(write=True)
        with inputs.run_scope():
            disabled = apply_config_overrides(cfg, {"backtest.exclude_st": False})
            unfiltered, _, _ = load_and_seal_panel(**{**request, "cfg": disabled}, market_inputs=inputs)
            assert unfiltered.universe_eligible is None
        assert inputs.stats()["view_builds"] == 1 and inputs.stats()["uncached_views"] == 0
    finally:
        inputs.close()


@pytest.mark.parametrize("resident", [False, True])
def test_daily_st_requires_historical_column_on_legacy_bundles(batch_inputs_config, tmp_path, resident):
    from backtest.runners.batch_support import load_and_seal_panel

    cfg = apply_config_overrides(batch_inputs_config, {"backtest.exclude_st": True})
    path = Path(cfg.panel.path)
    csv = path.parent / "prices" / "300001.SZ.csv"
    pd.read_csv(csv).drop(columns="stock_name").to_csv(csv, index=False)
    build_offline_smoke_panel(path.parent, path)
    request = _daily_st_load_request(cfg, ["300001.SZ"])
    if not resident:
        with pytest.raises(DataValidationError, match="stock_name"):
            load_and_seal_panel(**request)
        return
    inputs = BatchPanelInputs(tmp_path / "mapped", cfg=cfg)
    try:
        with inputs.run_scope(), pytest.raises(DataValidationError, match="stock_name"):
            load_and_seal_panel(**request, market_inputs=inputs)
    finally:
        inputs.close()


@pytest.mark.parametrize("source", ["panel", "batch", "pit"])
def test_filtered_market_input_cannot_drop_buy_eligibility(batch_inputs_config, tmp_path, monkeypatch, source):
    from backtest.runners.batch_support import load_and_seal_panel

    cfg = apply_config_overrides(batch_inputs_config, {"backtest.exclude_st": source != "pit"})
    request = _daily_st_load_request(cfg, ["300001.SZ"])
    if source == "batch":
        inputs = BatchPanelInputs(tmp_path / "mapped", cfg=cfg)

        def drop_membership(panel, **_):
            return replace(panel, columns={k: v for k, v in panel.columns.items() if k != COL_UNIVERSE_ELIGIBLE})

        monkeypatch.setattr(inputs, "annotate", drop_membership)
        try:
            with inputs.run_scope(), pytest.raises(DataValidationError, match="buy eligibility"):
                load_and_seal_panel(**request, market_inputs=inputs)
        finally:
            inputs.close()
        return
    if source == "pit":
        request["pit_snapshot"] = SimpleNamespace(
            universe_provider=lambda: SimpleNamespace(annotate_panel=lambda frame, **_: frame)
        )
    else:
        monkeypatch.setattr("backtest.runners.batch_support.annotate_historical_st", lambda frame: frame)
    with pytest.raises(DataValidationError, match="buy eligibility"):
        load_and_seal_panel(**request)


@pytest.mark.parametrize("kind", ["auxiliary", "pit"])
def test_per_strategy_data_alignment_detaches_mapped_inputs(batch_inputs_config, tmp_path, monkeypatch, kind):
    from backtest.runners.batch_support import load_and_seal_panel

    cfg = batch_inputs_config
    advanced = SimpleNamespace(auxiliary_data=("fixture",) if kind == "auxiliary" else (), reference_series=())
    monkeypatch.setattr(
        "strategies.point_in_time.apply_declared_data_inputs",
        lambda frame, *_: frame.assign(aux_value=np.arange(len(frame), dtype=float)),
    )
    pit = None
    if kind == "pit":
        pit = SimpleNamespace(
            universe_provider=lambda: SimpleNamespace(
                annotate_panel=lambda frame, **_: frame.assign(**{COL_UNIVERSE_ELIGIBLE: True})
            )
        )
    kwargs = dict(
        requested_codes=["300001.SZ"],
        start_read=cfg.backtest.start_time,
        end_read=cfg.backtest.end_time,
        cfg=cfg,
        spec=SimpleNamespace(price_columns=()),
        descriptor=SimpleNamespace(advanced=advanced),
        pit_snapshot=pit,
        strategy_data_inputs=None,
        stock_industry_map=None,
        universe_df=None,
        source="parquet",
        profile_timing=False,
    )
    expected, _, _ = load_and_seal_panel(**kwargs, timings={})
    inputs = BatchPanelInputs(tmp_path / "mapped", cfg=cfg)
    try:
        for _ in range(2):
            with inputs.run_scope():
                actual, _, _ = load_and_seal_panel(**kwargs, timings={}, market_inputs=inputs)
                assert tuple(actual.columns) == tuple(expected.columns)
                for name in actual.columns:
                    np.testing.assert_array_equal(actual.columns[name], expected.columns[name])
                raw = inputs.load(
                    cfg=cfg,
                    stock_codes=["300001.SZ"],
                    start_date=cfg.backtest.start_time,
                    end_date=cfg.backtest.end_time,
                    columns=(),
                )
                assert "aux_value" not in raw.columns and COL_UNIVERSE_ELIGIBLE not in raw.columns
    finally:
        inputs.close()
