from __future__ import annotations

import gc
import weakref
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.engines.decision_program_executor import DecisionProgramExecutor
from backtest.runners.batch_cache import build_node_cache_identity
from backtest.runners.batch_parallel_common import _resolve_parallel_execution_plan
from backtest.runners.batch_support import load_and_seal_panel
from core.caching.plan_cache import ExecutionCache, NodeCacheKey
from core.exceptions import DataValidationError, StrategyError
from core.panel.contracts import SignalBatch
from core.panel.storage import PanelIndex, PricePanel
from core.panel.views import ColumnStore
from core.research_identity import stable_hash
from quant_runtime.exceptions import ContractError, OwnershipError
from quant_runtime.features import FeatureGraph
from quant_runtime.planning import FeatureCompiler
from quant_runtime.planning.execution_plan import CompiledFeaturePlan
from quant_runtime.row_space import RowSpace
from quant_runtime.stores import BaseColumnStore, BaseRef

pytestmark = pytest.mark.unit


def _frame(*, alternate=False):
    return pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"],
            "trade_date": pd.to_datetime(
                ["2024-01-01", "2024-01-04", "2024-01-02", "2024-01-03"]
                if alternate
                else ["2024-01-01", "2024-01-03", "2024-01-02", "2024-01-04"]
            ),
            "close": np.array([1.0, np.nan, 3.0, 4.0], dtype=np.float32),
        }
    )


def _identity():
    return {
        "manifest_consistent": True,
        "immutable_snapshot": True,
        **{
            name: "same-snapshot"
            for name in (
                "dataset_id",
                "content_sha256",
                "manifest_sha256",
                "semantic_fingerprint",
                "source_config_hash",
            )
        },
    }


def test_sealing_a_frame_detaches_keys_and_data_without_freezing_the_callers_buffers():
    source = _frame()
    retained = source["close"].to_numpy()
    panel = PricePanel.from_frame(source)
    row_hash = panel.index.identity_hash
    assert retained.flags.writeable
    retained[0] = 99
    source.loc[0, "trade_date"] = pd.Timestamp("2030-01-01")
    source.loc[0, "stock_code"] = "ZZZ.SZ"
    assert panel.columns["close"].dtype == np.dtype("float32")
    assert panel.columns["close"][0] == 1
    assert np.isnan(panel.columns["close"][1])
    assert panel.stock_code_by_row[0] == "AAA.SZ"
    assert panel.index.trade_dates[0] == np.datetime64("2024-01-01")
    assert panel.index.identity_hash == row_hash


@pytest.mark.parametrize("readonly", [False, True])
def test_author_outputs_are_detached_even_when_the_author_marks_them_readonly(readonly):
    panel = PricePanel.from_frame(_frame())
    store = ColumnStore(panel)
    source = np.arange(4, dtype=np.float32)
    source.setflags(write=not readonly)
    stored = store.register("score", source, owner="author")
    source.setflags(write=True)
    source[:] = -100
    np.testing.assert_array_equal(stored, np.arange(4, dtype=np.float32))
    assert not np.shares_memory(source, stored)
    backing = np.zeros(8, dtype=bool)
    view = backing[::2]
    view.setflags(write=False)
    buy, _ = store.register_signals(SignalBatch(buy_raw=view, sell_raw=np.zeros(4, dtype=bool), columns={}))
    backing[:] = True
    assert not buy.any()


@pytest.mark.parametrize("buffer_kind", ["numpy", "memoryview"])
def test_borrowing_rejects_readonly_views_over_writable_storage(buffer_kind):
    space = RowSpace.from_frame(_frame())
    if buffer_kind == "numpy":
        parent = np.arange(8, dtype=float)
        view = parent[::2]
        view.setflags(write=False)
    else:
        parent = bytearray(32)
        view = np.frombuffer(memoryview(parent).toreadonly(), dtype=np.float64)
    with pytest.raises(OwnershipError, match="read-only"):
        BaseColumnStore.borrowed(space, [(BaseRef("close"), view)])


def test_borrowed_slices_keep_and_account_for_the_whole_backing_buffer_once():
    space = RowSpace.from_frame(_frame())
    parent = np.arange(100, dtype=float)
    parent.setflags(write=False)
    first, second = parent[:4], parent[10:14]
    store = BaseColumnStore.borrowed(space, [(BaseRef("first"), first), (BaseRef("second"), second)])
    assert store.get(BaseRef("first")) is first
    assert store.memory_bytes == parent.nbytes
    del parent
    np.testing.assert_array_equal(store.get(BaseRef("second")), [10, 11, 12, 13])
    raw = bytes(800)
    bounded = np.frombuffer(raw, dtype=np.float64, count=4)
    byte_store = BaseColumnStore.borrowed(space, [(BaseRef("bytes"), bounded)])
    assert byte_store.memory_bytes == len(raw)


def test_panel_rows_are_reused_across_concurrent_consumers_and_horizon_views():
    panel = PricePanel.from_frame(_frame())
    with ThreadPoolExecutor(max_workers=4) as executor:
        spaces = tuple(executor.map(lambda _: RowSpace.from_panel(panel), range(12)))
    space = spaces[0]
    assert all(item is space for item in spaces)
    future = space.with_horizons((1, 2))
    for row_name, panel_name in (
        ("asset_id_by_row", "stock_id_by_row"),
        ("date_id_by_row", "date_id_by_row"),
        ("asset_offsets", "stock_offsets"),
        ("date_offsets", "date_offsets"),
        ("rows_by_date", "rows_by_date"),
    ):
        assert getattr(space, row_name) is getattr(panel.index, panel_name)
        assert getattr(future, row_name) is getattr(space, row_name)
    assert space.asset_id_by_row.dtype == np.dtype("int32")
    factor_rows = RowSpace.from_frame(_frame())
    assert factor_rows.asset_id_by_row.dtype == np.dtype("int64")
    assert space.universe_mask is space.eligibility_mask
    assert panel.index.unique_trade_dates is panel.index.unique_trade_dates
    assert dict(space.row_by_asset_date) == {(0, 0): 0, (0, 2): 1, (1, 1): 2, (1, 3): 3}
    assert space.row_by_asset_date.get((0, 1), -1) == -1


def test_shared_strategy_execution_borrows_the_same_rows_and_sealed_feature_output(monkeypatch):
    panel = PricePanel.from_frame(_frame())
    graph = FeatureGraph()
    ref = graph.add("add_scalar", (BaseRef("close"),), output_name="score", params={"scalar": 2.0})
    plan = FeatureCompiler().compile(graph)
    observations = []
    original = CompiledFeaturePlan.execute

    def observe(self, base, **kwargs):
        output = original(self, base, **kwargs)
        observations.append((base.row_space, base.get(BaseRef("close")), output.get(ref)))
        return output

    monkeypatch.setattr(CompiledFeaturePlan, "execute", observe)
    descriptor = SimpleNamespace(
        parameters={}, plan=SimpleNamespace(output_boundaries=SimpleNamespace(feature=("score",)))
    )
    runtime = DecisionProgramExecutor(descriptor=descriptor, strategy=None, spec=None, profile_timing=False, timings={})
    first = runtime._compute_shared_feature_plan(panel, plan)
    second = runtime._compute_shared_feature_plan(panel, plan)
    assert observations[0][0] is observations[1][0] is RowSpace.from_panel(panel)
    assert observations[0][1] is panel.columns["close"]
    assert first.column("score") is observations[0][2]
    assert second.column("score") is observations[1][2]
    np.testing.assert_array_equal(first.column("score"), [3, np.nan, 5, 6])
    with pytest.raises(StrategyError, match="sealed runtime storage"):
        first._register_runtime_output("bad", np.zeros(4), owner="runtime")


def test_different_missing_bar_placements_cannot_reuse_the_same_node_cache_entry(monkeypatch):
    monkeypatch.setattr("core.panel.identity.immutable_panel_data_identity", lambda *args, **kwargs: _identity())
    panels = [PricePanel.from_frame(_frame()), PricePanel.from_frame(_frame(alternate=True).assign(close=20.0))]
    # Both layouts have the same stock/date sets and identical group sizes.
    np.testing.assert_array_equal(panels[0].index.stock_offsets, panels[1].index.stock_offsets)
    np.testing.assert_array_equal(panels[0].index.date_offsets, panels[1].index.date_offsets)
    np.testing.assert_array_equal(panels[0].index.unique_trade_dates, panels[1].index.unique_trade_dates)
    cache = ExecutionCache()
    ctx = SimpleNamespace(execution_cache=cache, cfg=object())
    graph = FeatureGraph()
    ref = graph.add("identity", (BaseRef("close"),), output_name="score")
    plan = FeatureCompiler().compile(graph)
    identities = []
    outputs = []
    for panel in panels:
        identity = build_node_cache_identity(ctx, panel=panel, start_date="20240101", end_date="20240104")
        identities.append(identity)
        base = BaseColumnStore.borrowed(RowSpace.from_panel(panel), [(BaseRef("close"), panel.columns["close"])])
        outputs.append(plan.execute(base, node_cache=cache, node_cache_identity=identity).get(ref))
    assert identities[0]["row_space_identity"] != identities[1]["row_space_identity"]
    assert cache.stats()["node_computations"] == 2
    np.testing.assert_array_equal(outputs[1], [20, 20, 20, 20])
    cache.clear()
    np.testing.assert_array_equal(outputs[0], [1, np.nan, 3, 4])


@pytest.mark.parametrize("seed", range(8))
def test_sparse_calendar_horizons_match_exact_key_lookup_without_copying_layout(seed):
    rng = np.random.default_rng(seed)
    calendar = pd.bdate_range("2024-01-01", periods=12)
    keys = [(code, day) for code in ("AAA", "BBB", "CCC") for day in calendar if rng.random() > 0.3]
    frame = pd.DataFrame(keys, columns=["stock_code", "trade_date"])
    space = RowSpace.from_frame(frame.sample(frac=1, random_state=seed), trading_dates=calendar)
    horizons = (1, 2, 5, 100, 10**30)
    actual = space.with_horizons(horizons)
    ordered = sorted(keys)
    row_by_key = {key: index for index, key in enumerate(ordered)}
    for horizon in horizons:
        expected = []
        for code, date in ordered:
            position = calendar.get_loc(date) + horizon
            expected.append(row_by_key.get((code, calendar[position]), -1) if position < len(calendar) else -1)
        np.testing.assert_array_equal(actual.target_rows_by_horizon[horizon], np.array(expected, dtype=np.int64))
    assert actual.asset_id_by_row is space.asset_id_by_row
    assert actual.date_id_by_row is space.date_id_by_row


@pytest.mark.parametrize("changed", ["universe", "eligibility", "availability", "calendar", "targets"])
def test_row_identity_includes_every_mask_calendar_and_target_dependency(changed):
    space = RowSpace.from_frame(_frame(), availability_masks={"close": [True] * 4}).with_horizons((1,))
    if changed == "universe":
        alternate = replace(space, universe_mask=np.array([False, True, True, True]))
    elif changed == "eligibility":
        alternate = replace(space, eligibility_mask=np.array([False, True, True, True]))
    elif changed == "availability":
        alternate = replace(space, availability_masks={"close": np.array([False, True, True, True])})
    elif changed == "calendar":
        alternate = replace(space, calendar_dates=(*space.calendar_dates, "2024-01-05"))
    else:
        alternate = replace(space, target_rows_by_horizon={1: np.array([1, -1, 3, -1], dtype=np.int64)})
    assert alternate.identity() != space.identity()
    exported = space.identity()
    exported["stock_codes"].append("unowned")
    assert "unowned" not in space.identity()["stock_codes"]


def test_layout_identity_and_node_digest_do_not_rehash_on_repeated_access(monkeypatch):
    panel = PricePanel.from_frame(_frame())
    digest = panel.index.identity_hash
    monkeypatch.setattr("core.panel.storage.array_identity_hash", lambda _: pytest.fail("layout rehashed"))
    assert panel.index.identity_hash == digest
    key = NodeCacheKey(
        strategy_identity={
            "owner": "fixture.strategy",
            "source_sha256": "source",
            "contract_hash": "contract",
            "plan_hash": "plan",
        },
        snapshot_identity={
            name: "same"
            for name in (
                "dataset_id",
                "content_sha256",
                "manifest_sha256",
                "semantic_fingerprint",
                "source_config_hash",
                "pit_identity",
                "sidecar_hash",
                "row_space_hash",
            )
        },
        row_space_identity=digest,
        window={"start": "20240101"},
        operation_id="identity",
        operation_version="1",
        parameter_digest="parameters",
        source_closure_sha256="source",
        upstream_key_digests=(),
        numeric_semantics={"dtype": "float32"},
        output_schema={"score": "float32"},
    )
    expected = stable_hash(key.to_dict())
    monkeypatch.setattr("core.caching.plan_cache_keys.stable_hash", lambda _: pytest.fail("node key rehashed"))
    for _ in range(4):
        assert key.digest == expected
        assert hash(key) == hash(expected)


def test_borrowed_layout_cannot_be_replaced_with_an_unrelated_row_array():
    rows = RowSpace.from_frame(_frame())
    with pytest.raises(ContractError, match="does not borrow"):
        replace(rows, asset_id_by_row=rows.asset_id_by_row.copy())


def test_empty_rows_and_horizons_remain_aligned_and_readonly():
    frame = pd.DataFrame({"stock_code": pd.Series(dtype=str), "trade_date": pd.Series(dtype="datetime64[ns]")})
    panel = PricePanel.from_frame(frame)
    rows = RowSpace.from_panel(panel)
    future = rows.with_horizons((1, 2))
    assert future.n_rows == 0
    assert future.asset_offsets.tolist() == [0]
    assert future.date_offsets.tolist() == [0]
    assert future.target_rows_by_horizon[1].dtype == np.dtype("int64")
    assert not future.target_rows_by_horizon[1].flags.writeable
    assert rows.identity()["layout_sha256"] == panel.index.identity_hash
    with pytest.raises(ContractError, match="one-dimensional"):
        replace(rows, universe_mask=np.empty((0, 1), dtype=bool))


def test_mapped_index_rejects_duplicate_keys_even_when_the_permutations_are_consistent():
    with pytest.raises(DataValidationError, match="unique and increasing"):
        PanelIndex.from_arrays(
            stock_codes=("AAA",),
            stock_id_by_row=np.array([0, 0]),
            stock_offsets=np.array([0, 2]),
            trade_dates=np.array(["2024-01-01", "2024-01-01"], dtype="datetime64[ns]"),
            date_id_by_row=np.array([0, 0]),
            rows_by_date=np.array([0, 1]),
            date_offsets=np.array([0, 2]),
            next_row_by_row=np.array([1, -1]),
        )


def test_sealed_batch_drops_the_input_frame_and_returns_its_memory_estimate(monkeypatch):
    frames = []

    def read(*args, **kwargs):
        frame = _frame().assign(stock_name="fixture")
        frames.append(weakref.ref(frame))
        return frame

    monkeypatch.setattr("data.market_panel.read_price_panel", read)
    panel, memory_bytes, sidecar = load_and_seal_panel(
        requested_codes=["AAA.SZ", "BBB.SZ"],
        start_read="20240101",
        end_read="20240104",
        cfg=SimpleNamespace(),
        spec=SimpleNamespace(price_columns=None),
        descriptor=SimpleNamespace(advanced=SimpleNamespace(auxiliary_data=(), reference_series=())),
        pit_snapshot=None,
        strategy_data_inputs=None,
        stock_industry_map=None,
        universe_df=None,
        source="parquet",
        profile_timing=False,
        timings={},
    )
    gc.collect()
    assert frames[0]() is None
    assert isinstance(memory_bytes, int)
    assert memory_bytes >= sum(array.nbytes for array in panel.columns.values())
    assert sidecar is None
    assert panel.columns["close"][0] == 1


def test_parallel_planning_uses_the_same_memory_guard_with_a_sealed_byte_count(monkeypatch):
    monkeypatch.setattr("psutil.virtual_memory", lambda: SimpleNamespace(available=4 * 1024**3))
    frame = _frame()
    arguments = dict(panel_row_count=2_000_000, units=12, max_partitions=4, threshold=0, scratch_bytes_per_row=1024)
    sealed_input = _resolve_parallel_execution_plan(4, panel_memory_bytes=400, **arguments)
    assert sealed_input.actual_workers == 4
    assert sealed_input.cpu_tokens == 4
    assert sealed_input.scratch_bytes == 2_048_000_800
    with pytest.raises(TypeError, match="panel_frame"):
        _resolve_parallel_execution_plan(4, panel_frame=frame, panel_memory_bytes=100, **arguments)
    with pytest.raises(ValueError, match="non-negative"):
        _resolve_parallel_execution_plan(4, panel_memory_bytes=-1, **arguments)


@pytest.mark.parametrize("invalid", [None, True, "100", 1.5, -1])
def test_scheduler_rejects_unknown_or_invalid_bytes_even_for_serial_work(invalid):
    from backtest.runners.batch_parallel_common import _resolve_parallel_execution_plan

    with pytest.raises(ValueError, match="non-negative integer"):
        _resolve_parallel_execution_plan(1, panel_row_count=10, units=1, panel_memory_bytes=invalid, max_partitions=4)


@pytest.mark.parametrize("field", ["stock_id_by_row", "trade_dates", "next_row_by_row", "eligibility"])
@pytest.mark.parametrize("as_view", [False, True])
def test_row_space_outlives_an_unleased_mapping(tmp_path, field, as_view):
    panel = PricePanel.from_frame(_frame())
    expected_identity = RowSpace.from_panel(panel).identity()
    original = np.ones(panel.row_count, dtype=bool) if field == "eligibility" else getattr(panel.index, field)
    path = tmp_path / "mapped.npy"
    np.save(path, original)
    mapped = np.load(path, mmap_mode="r")
    source = np.asarray(mapped) if as_view else mapped
    if field == "eligibility":
        panel = replace(panel, columns={**panel.columns, "__universe_eligible": source})
    else:
        panel = replace(panel, index=replace(panel.index, **{field: source}))
    result = RowSpace.from_panel(panel)
    owned = result.eligibility_mask if field == "eligibility" else getattr(result._layout, field)
    assert not np.shares_memory(owned, mapped)
    mapped._mmap.close()
    np.testing.assert_array_equal(owned, original)
    assert not owned.flags.writeable
    assert result.identity() == expected_identity
