from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from quant_runtime.contracts import RunContract, UniverseEvidence
from quant_runtime.exceptions import CausalityError, ContractError, OwnershipError
from quant_runtime.features import CustomKernel, FeatureGraph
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
    assert row_space.trade_dates == (
        "2024-01-01",
        "2024-01-02",
        "2024-01-03",
        "2024-01-04",
    )
    assert np.array_equal(row_space.asset_offsets, [0, 4, 8, 12])
    assert np.array_equal(np.sort(row_space.rows_by_date), np.arange(12))
    with_horizon = row_space.with_horizons((1, 2))
    assert int(with_horizon.target_rows_by_horizon[1][0]) == 1
    assert int(with_horizon.target_rows_by_horizon[2][0]) == 2
    assert int(with_horizon.target_rows_by_horizon[1][-1]) == -1
    horizon_map = HorizonMap.build(
        row_space,
        TradingCalendar.from_values(pd.date_range("2024-01-01", periods=6, freq="D")),
        1,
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
    assert result.get(momentum)[5] == pytest.approx(
        base.get(close)[5] - base.get(close)[4]
    )
    bad_graph = FeatureGraph()
    with pytest.raises(CausalityError):
        bad_graph.add("identity", (LabelRef("future"),), output_name="leak")
    with pytest.raises(CausalityError):
        bad_graph.add("shift", (close,), output_name="future_shift", params={"periods": -1})
    with pytest.raises(CausalityError):
        bad_graph.add("rolling_mean", (close,), output_name="centered", params={"window": 3, "center": True})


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


def test_run_contract_hash_changes_when_result_changing_identity_changes() -> None:
    evidence = UniverseEvidence(stock_snapshot_sha256="snapshot", stock_code_list_sha256="codes")
    first = RunContract(dataset_id="demo", horizons=(1, 5), universe=evidence)
    second = RunContract(dataset_id="demo", horizons=(1, 10), universe=evidence)
    assert first.identity_hash() != second.identity_hash()
    assert RunContract.from_mapping(first.to_dict()).identity_hash() == first.identity_hash()


def test_static_universe_provider_applies_declared_code_prefixes() -> None:
    frame = pd.DataFrame(
        {
            "stock_code": ["600001.SH", "300001.SZ", "688001.SH"],
            "trade_date": pd.to_datetime(["2024-01-01"] * 3),
        }
    )
    row_space = RowSpace.from_frame(frame)
    universe = StaticSnapshotUniverseProvider(
        row_space.stock_codes,
        code_prefixes=("300", "301", "688"),
    ).resolve(row_space)
    selected = [row_space.stock_codes[int(asset)] for row, asset in enumerate(row_space.asset_id_by_row) if universe.mask[row]]
    assert selected == ["300001.SZ", "688001.SH"]
