from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from core.caching.plan_cache import ExecutionCache
from quant_runtime.contracts import RunContract, UniverseEvidence
from quant_runtime.exceptions import CausalityError, ContractError, OwnershipError
from quant_runtime.features import CustomKernel, FeatureGraph, ParamRef
from quant_runtime.labels import HorizonMap, LabelCompiler, LabelGraph, TradingCalendar
from quant_runtime.planning import FeatureCompiler
from quant_runtime.row_space import RowSpace
from quant_runtime.stores import BaseColumnStore, BaseRef, FeatureRef, FeatureStore, LabelRef, LabelStore
from quant_runtime.universe import StaticSnapshotUniverseProvider


def _panel() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=4, freq="D")
    rows = []
    for asset, multiplier in (("b", 1.0), ("A", 1.2), ("c", 0.8)):
        for index, date in enumerate(dates):
            rows.append({"stock_code": asset, "trade_date": date, "close": multiplier * (index + 1)})
    return pd.DataFrame(rows).sample(frac=1.0, random_state=7).reset_index(drop=True)


def test_row_space_normalizes_order_builds_date_permutation_and_exact_horizon_map() -> None:
    frame = _panel()
    row_space = RowSpace.from_frame(frame, trading_dates=pd.date_range("2024-01-01", periods=6, freq="D"))
    assert row_space.stock_codes == ("A", "B", "C")
    assert row_space.trade_dates == ("2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04")
    assert np.array_equal(row_space.asset_offsets, [0, 4, 8, 12])
    assert np.array_equal(np.sort(row_space.rows_by_date), np.arange(12))
    with_horizon = row_space.with_horizons((1, 2))
    assert int(with_horizon.target_rows_by_horizon[1][0]) == 1
    assert int(with_horizon.target_rows_by_horizon[2][0]) == 2
    assert int(with_horizon.target_rows_by_horizon[1][-1]) == -1
    horizon_map = HorizonMap.build(
        row_space, TradingCalendar.from_values(pd.date_range("2024-01-01", periods=6, freq="D")), 1
    )
    assert horizon_map.target_date_by_row[0] == "2024-01-02"


def test_row_space_rejects_duplicate_keys_and_reorders_aligned_masks() -> None:
    frame = _panel().head(4)
    duplicate = pd.concat([frame, frame.iloc[[0]]], ignore_index=True)
    with pytest.raises(ContractError, match="duplicate"):
        RowSpace.from_frame(duplicate)
    original_mask = frame["stock_code"].eq("A").to_numpy()
    row_space = RowSpace.from_frame(frame, universe_mask=original_mask)
    assert np.array_equal(row_space.universe_mask, row_space.asset_id_by_row == 0)


def test_typed_stores_are_read_only_and_cannot_cross_owners() -> None:
    row_space = RowSpace.from_frame(_panel())
    raw = np.arange(row_space.n_rows, dtype=float)
    base = BaseColumnStore(row_space)
    base_ref = BaseRef("raw")
    base.register(base_ref, raw)
    base.seal()
    raw[0] = -100.0
    assert base.get(base_ref)[0] != -100.0
    assert not base.get(base_ref).flags.writeable
    with pytest.raises(ValueError):
        base.get(base_ref)[0] = 1.0
    with pytest.raises(OwnershipError):
        base.register(FeatureRef("derived"), raw)
    feature = FeatureStore(row_space)
    with pytest.raises(OwnershipError):
        feature.register(LabelRef("future"), raw)
    labels = LabelStore(row_space)
    with pytest.raises(OwnershipError):
        labels.register(FeatureRef("derived"), raw)


def test_feature_compiler_rejects_label_refs_and_keeps_stock_local_prefix_causality() -> None:
    row_space = RowSpace.from_frame(_panel())
    base = BaseColumnStore(row_space)
    close = BaseRef("close")
    canonical = _panel().sort_values(["stock_code", "trade_date"], kind="mergesort")
    base.register(close, canonical["close"].to_numpy())
    base.seal()
    graph = FeatureGraph()
    lag = graph.add("shift", (close,), output_name="lag", params={"periods": 1}, lookback=1)
    momentum = graph.add("subtract", (close, lag), output_name="momentum")
    plan = FeatureCompiler().compile(graph)
    result = plan.execute(base)
    assert np.isnan(result.get(lag)[0])
    assert np.isfinite(result.get(momentum)[1])
    assert result.get(momentum)[5] == pytest.approx(base.get(close)[5] - base.get(close)[4])
    bad_graph = FeatureGraph()
    with pytest.raises(CausalityError):
        bad_graph.add("identity", (LabelRef("future"),), output_name="leak")
    with pytest.raises(CausalityError):
        bad_graph.add("shift", (close,), output_name="future_shift", params={"periods": -1})
    with pytest.raises(CausalityError):
        bad_graph.add("rolling_mean", (close,), output_name="centered", params={"window": 3, "center": True})


def test_shared_feature_plan_collects_param_refs_and_exports_explain() -> None:
    graph = FeatureGraph()
    close = BaseRef("close")
    mean = graph.add(
        "rolling_mean",
        (close,),
        output_name="mean",
        params={"window": ParamRef("window"), "min_periods": ParamRef("min_periods")},
        lookback=2,
        warmup=2,
        row_space="panel",
        tie_policy="stable",
        reduction="none",
        observation_time="available_at_observation",
        scratch_bytes_per_row=16,
        export=True,
    )
    plan = FeatureCompiler().compile(graph, parameters={"window": 2, "min_periods": 2})

    assert mean.name == "mean"
    assert plan.parameter_dependencies == {"mean": ("min_periods", "window")}
    explanation = plan.explain()
    assert explanation["nodes"][0]["parameter_dependencies"] == ["min_periods", "window"]
    assert explanation["nodes"][0]["row_space"] == "panel"
    assert explanation["nodes"][0]["scratch_bytes_per_row"] == 16


def test_shared_feature_graph_rejects_duplicate_output() -> None:
    graph = FeatureGraph()
    close = BaseRef("close")
    graph.add("identity", (close,), output_name="same")
    with pytest.raises(ContractError, match="duplicate feature output"):
        graph.add("identity", (close,), output_name="same")


def test_memory_plan_releases_internal_branch_after_last_use_and_preserves_alias() -> None:
    frame = _panel().sort_values(["stock_code", "trade_date"], kind="mergesort")
    row_space = RowSpace.from_frame(frame)
    base = BaseColumnStore(row_space)
    close = BaseRef("close")
    base.register(close, frame["close"].to_numpy())
    base.seal()

    graph = FeatureGraph()
    temporary = graph.add(
        "add_scalar", (close,), output_name="temporary", node_id="temporary", params={"scalar": 1.0}, export=False
    )
    first_branch = graph.add(
        "multiply_scalar", (temporary,), output_name="first_branch", node_id="first_branch", params={"scalar": 2.0}
    )
    second_branch = graph.add(
        "subtract_scalar", (temporary,), output_name="second_branch", node_id="second_branch", params={"scalar": 3.0}
    )
    graph.add("identity", (close,), output_name="canonical", node_id="canonical")
    graph.add("identity", (close,), output_name="alias", node_id="alias")
    plan = FeatureCompiler().compile(graph)
    alias_target = next(iter(plan.aliases.values()))
    alias_ref = next(iter(plan.aliases))
    assert plan.memory_plan.use_counts["temporary"] == 2
    node_positions = {node.node_id: index for index, node in enumerate(plan.nodes)}
    assert plan.memory_plan.release_after_node["temporary"] == node_positions["second_branch"]
    assert "temporary" not in plan.memory_plan.retained_outputs
    assert alias_target.name in plan.memory_plan.retained_outputs

    execution_diagnostics: dict[str, object] = {}
    result = plan.execute(base, diagnostics=execution_diagnostics)
    assert not result.has(temporary)
    assert result.has(first_branch)
    assert result.has(second_branch)
    assert result.has(alias_target)
    assert result.has(alias_ref)
    assert result.get(alias_target) is result.get(alias_ref)
    assert execution_diagnostics == dict(result.execution_diagnostics)

    assert execution_diagnostics["released_outputs"] == ("temporary",)
    live_counts = execution_diagnostics["live_buffer_counts"]
    assert live_counts[-1] == 3
    assert execution_diagnostics["peak_live_buffer_count"] == 3

    orphan_graph = FeatureGraph()
    orphan = orphan_graph.add(
        "add_scalar", (close,), output_name="orphan_output", node_id="orphan_node", params={"scalar": 1.0}, export=False
    )
    orphan_plan = FeatureCompiler().compile(orphan_graph)
    assert orphan_plan.memory_plan.release_after_node["orphan_output"] == 0
    orphan_result = orphan_plan.execute(base)
    assert not orphan_result.has(orphan)
    requested_result = plan.execute(base, requested_outputs=("temporary",))
    assert requested_result.has(temporary)
    assert "temporary" in requested_result.execution_diagnostics["retained_outputs"]

    np.testing.assert_allclose(
        result.get(first_branch), (frame["close"].to_numpy(dtype=float) + 1.0) * 2.0, equal_nan=True
    )
    np.testing.assert_allclose(
        result.get(second_branch), frame["close"].to_numpy(dtype=float) + 1.0 - 3.0, equal_nan=True
    )


def test_workspace_admission_uses_live_outputs_and_current_wave_scratch() -> None:
    graph = FeatureGraph()
    first = graph.add(
        "add_scalar",
        (BaseRef("close"),),
        output_name="first",
        params={"scalar": 1},
        export=False,
        scratch_bytes_per_row=256,
    )
    second = graph.add(
        "add_scalar", (first,), output_name="second", params={"scalar": 2}, export=False, scratch_bytes_per_row=512
    )
    graph.add("add_scalar", (second,), output_name="final", params={"scalar": 3}, scratch_bytes_per_row=128)
    plan = FeatureCompiler().compile(graph)
    # The second result and its input are live together before the first
    # result is released. The other waves' scratch has already been freed.
    assert plan.memory_plan.peak_workspace_bytes_per_row(plan.nodes) == 512 + 2 * 8


def test_order_preserving_fusion_on_off_and_barrier_are_exact() -> None:
    frame = _panel().sort_values(["stock_code", "trade_date"], kind="mergesort")
    row_space = RowSpace.from_frame(frame)
    base = BaseColumnStore(row_space)
    close = BaseRef("close")
    raw = frame["close"].to_numpy(dtype=float)
    raw[1] = np.nan
    base.register(close, raw)
    base.seal()

    graph = FeatureGraph()
    first = graph.add(
        "add_scalar", (close,), output_name="first", node_id="first", params={"scalar": 1.25}, export=False
    )
    second = graph.add(
        "multiply_scalar", (first,), output_name="second", node_id="second", params={"scalar": 2.0}, export=False
    )
    terminal = graph.add(
        "greater_than_scalar", (second,), output_name="terminal", node_id="terminal", params={"threshold": 4.0}
    )
    plan = FeatureCompiler().compile(graph)
    assert plan.fusion_blocks[0].node_ids == ("first", "second", "terminal")

    fused_diagnostics: dict[str, object] = {}
    fused = plan.execute(base, diagnostics=fused_diagnostics, enable_fusion=True)
    unfused_diagnostics: dict[str, object] = {}
    unfused = plan.execute(base, diagnostics=unfused_diagnostics, enable_fusion=False)
    assert fused_diagnostics["fusion_enabled"] is True
    assert fused_diagnostics["fusion_blocks"] == (("first", "second", "terminal"),)
    assert unfused_diagnostics["fusion_enabled"] is False
    np.testing.assert_array_equal(fused.get(terminal), unfused.get(terminal))
    assert not fused.has(first)
    assert not fused.has(second)

    requested = plan.execute(base, requested_outputs=(terminal.name,))
    assert requested.execution_diagnostics["fusion_enabled"] is True
    np.testing.assert_array_equal(requested.get(terminal), unfused.get(terminal))
    intermediate = plan.execute(base, requested_outputs=(second.name, terminal.name))
    assert intermediate.has(second)
    np.testing.assert_array_equal(intermediate.get(second), (raw + 1.25) * 2.0)
    np.testing.assert_array_equal(intermediate.get(terminal), unfused.get(terminal))
    assert intermediate.execution_diagnostics["fusion_blocks"] == (("first", "second"),)

    unavailable_cache = ExecutionCache()
    bypassed = plan.execute(base, node_cache=unavailable_cache, requested_outputs=(terminal.name,))
    assert bypassed.execution_diagnostics["fusion_enabled"] is True
    np.testing.assert_array_equal(bypassed.get(terminal), unfused.get(terminal))
    assert unavailable_cache.stats()["node_computations"] == 3
    assert unavailable_cache.stats()["node_miss_reasons"] == {"identity_unavailable": 3}

    barrier_graph = FeatureGraph()
    rolling = barrier_graph.add(
        "rolling_mean",
        (close,),
        output_name="rolling",
        node_id="rolling",
        params={"window": 2, "min_periods": 2},
        lookback=1,
        warmup=1,
        export=False,
    )
    barrier_terminal = barrier_graph.add(
        "add_scalar", (rolling,), output_name="barrier_terminal", node_id="barrier_terminal", params={"scalar": 1.0}
    )
    barrier_plan = FeatureCompiler().compile(barrier_graph)
    assert all(not block.fused for block in barrier_plan.fusion_blocks)
    barrier_on = barrier_plan.execute(base, enable_fusion=True)
    barrier_off = barrier_plan.execute(base, enable_fusion=False)
    np.testing.assert_allclose(barrier_on.get(barrier_terminal), barrier_off.get(barrier_terminal), equal_nan=True)

    cached = plan.execute(
        base,
        node_cache=ExecutionCache(max_node_entries=16),
        node_cache_identity={
            "snapshot_identity": {
                "dataset_id": "fusion-fixture",
                "content_sha256": "a" * 64,
                "manifest_sha256": "b" * 64,
                "semantic_fingerprint": "c" * 64,
                "source_config_hash": "d" * 64,
                "pit_identity": "pit-fusion",
                "sidecar_hash": "e" * 64,
                "row_space_hash": "rows-fusion",
            },
            "row_space_identity": "rows-fusion",
            "window": {"start_date": "2024-01-01", "end_date": "2024-01-10"},
        },
        enable_fusion=True,
    )
    np.testing.assert_array_equal(cached.get(terminal), fused.get(terminal))


def test_binary_fusion_resolves_later_external_inputs_in_declared_order() -> None:
    frame = _panel().sort_values(["stock_code", "trade_date"], kind="mergesort")
    row_space = RowSpace.from_frame(frame)
    base = BaseColumnStore(row_space)
    close = BaseRef("close")
    open_ = BaseRef("open")
    closing = frame["close"].to_numpy(dtype=float, copy=True)
    closing[1] = np.nan
    base.register(close, closing)
    base.register(open_, np.linspace(0.0, 5.0, len(frame)))
    base.seal()

    graph = FeatureGraph()
    prior = graph.add("add_scalar", (close,), params={"scalar": 0.125}, output_name="prior", export=False)
    spread = graph.add("subtract", (open_, prior), output_name="spread", export=False)
    output = graph.add("multiply_scalar", (spread,), params={"scalar": 2.0}, output_name="output")
    plan = FeatureCompiler().compile(graph)
    assert plan.fusion_blocks[0].nodes[-1].output == output
    assert plan.fusion_blocks[0].fused
    np.testing.assert_array_equal(plan.execute(base).get(output), plan.execute(base, enable_fusion=False).get(output))


def test_custom_kernel_rejects_implicit_io_and_captured_state() -> None:
    row_space = RowSpace.from_frame(_panel())
    close = BaseRef("close")
    output = FeatureRef("custom", node_id="custom")

    def io_kernel(values, _row_space):
        return open("not-allowed.txt", "rb").read()

    with pytest.raises(CausalityError):
        CustomKernel("custom", io_kernel, (close,), output)

    captured = 1

    def captured_kernel(values, _row_space):
        return np.full(row_space.n_rows, captured, dtype=float)

    with pytest.raises(CausalityError):
        CustomKernel("custom", captured_kernel, (close,), output)


def test_label_graph_is_separate_from_feature_store() -> None:
    frame = _panel()
    row_space = RowSpace.from_frame(frame).with_horizons((1,))
    canonical = frame.sort_values(["stock_code", "trade_date"], kind="mergesort")
    base = BaseColumnStore(row_space)
    close = BaseRef("close")
    base.register(close, canonical["close"].to_numpy())
    base.seal()
    labels = LabelGraph()
    label_ref = labels.add_forward_return(close, horizon=1, output_name="forward_1")
    compiled = LabelCompiler().compile(labels)
    store = compiled.execute(base, row_space=row_space, calendar=TradingCalendar.from_values(row_space.trade_dates))
    assert isinstance(label_ref, LabelRef)
    assert np.isnan(store.get(label_ref)[3])
    with pytest.raises(OwnershipError):
        FeatureStore(row_space).register(label_ref, np.zeros(row_space.n_rows))


def test_forward_labels_follow_explicit_calendar_across_missing_panel_dates() -> None:
    panel = pd.DataFrame(
        {
            "stock_code": ["A", "A", "A"],
            "trade_date": pd.to_datetime(["2025-01-02", "2025-01-06", "2025-01-07"]),
            "close": [10.0, 12.0, 13.2],
        }
    )
    row_space = RowSpace.from_frame(panel).with_horizons((1, 2))
    original_calendar = row_space.calendar_dates
    original_targets = row_space.target_rows_by_horizon[1].copy()
    calendar = TradingCalendar.from_values(["2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07"])
    base = BaseColumnStore(row_space)
    close = BaseRef("close")
    base.register(close, panel["close"].to_numpy())
    base.seal()
    graph = LabelGraph()
    one_day = graph.add_forward_return(close, horizon=1)
    two_days = graph.add_forward_return(close, horizon=2)
    labels = LabelCompiler().compile(graph).execute(base, row_space=row_space, calendar=calendar)

    np.testing.assert_allclose(labels.get(one_day), [np.nan, 0.1, np.nan])
    np.testing.assert_allclose(labels.get(two_days), [0.2, np.nan, np.nan])
    exact_map = HorizonMap.build(row_space, calendar, 1)
    assert exact_map.target_date_by_row == (None, "2025-01-07", None)
    assert not exact_map.target_row_by_row.flags.writeable
    assert row_space.calendar_dates == original_calendar
    np.testing.assert_array_equal(row_space.target_rows_by_horizon[1], original_targets)


def test_label_horizon_rejects_calendar_missing_a_panel_date() -> None:
    row_space = RowSpace.from_frame(
        pd.DataFrame({"stock_code": ["A", "A"], "trade_date": pd.to_datetime(["2025-01-02", "2025-01-06"])})
    )
    calendar = TradingCalendar.from_values(["2025-01-02", "2025-01-03"])

    with pytest.raises(ContractError, match="2025-01-06"):
        HorizonMap.build(row_space, calendar, 1)


def test_run_contract_hash_changes_when_result_changing_identity_changes() -> None:
    evidence = UniverseEvidence(stock_snapshot_sha256="snapshot", stock_code_list_sha256="codes")
    first = RunContract(dataset_id="demo", horizons=(1, 5), universe=evidence)
    second = RunContract(dataset_id="demo", horizons=(1, 10), universe=evidence)
    assert first.identity_hash() != second.identity_hash()
    assert RunContract.from_mapping(first.to_dict()).identity_hash() == first.identity_hash()


def test_static_universe_provider_applies_declared_code_prefixes() -> None:
    frame = pd.DataFrame(
        {"stock_code": ["600001.SH", "300001.SZ", "688001.SH"], "trade_date": pd.to_datetime(["2024-01-01"] * 3)}
    )
    row_space = RowSpace.from_frame(frame)
    universe = StaticSnapshotUniverseProvider(row_space.stock_codes, code_prefixes=("300", "301", "688")).resolve(
        row_space
    )
    selected = [
        row_space.stock_codes[int(asset)] for row, asset in enumerate(row_space.asset_id_by_row) if universe.mask[row]
    ]
    assert selected == ["300001.SZ", "688001.SH"]
