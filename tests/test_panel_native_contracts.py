from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from backtest.panel_native import ColumnStore, FeatureBatch, PanelView, PricePanel, SignalBatch
from core.exceptions import StrategyError
from quant_runtime.exceptions import ContractError


def _runtime_row_space(panel: PricePanel):
    from backtest.engines.decision_program_executor import DecisionProgramExecutor

    return DecisionProgramExecutor._row_space_adapter(panel)


def _price_panel() -> PricePanel:
    return PricePanel.from_frame(
        pd.DataFrame(
            {
                "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ"],
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-02"]),
                "open": [10.0, 11.0, 20.0],
                "high": [11.0, 12.0, 21.0],
                "low": [9.0, 10.0, 19.0],
                "close": [10.5, 11.5, 20.5],
                "volume": [100.0, 110.0, 200.0],
            }
        )
    )


@pytest.mark.parametrize("with_eligibility", [False, True])
def test_runtime_row_space_borrows_sealed_heap_indexes_and_masks(with_eligibility: bool) -> None:
    panel = _price_panel()
    if with_eligibility:
        eligible = np.array([True, False, True])
        eligible.setflags(write=False)
        panel = replace(panel, columns={**panel.columns, "__universe_eligible": eligible})
    result = _runtime_row_space(panel)
    for destination, source in (
        ("asset_id_by_row", "stock_id_by_row"),
        ("date_id_by_row", "date_id_by_row"),
        ("asset_offsets", "stock_offsets"),
        ("date_offsets", "date_offsets"),
        ("rows_by_date", "rows_by_date"),
    ):
        assert getattr(result, destination) is getattr(panel.index, source)
        assert not getattr(result, destination).flags.writeable
    assert result.universe_mask is result.eligibility_mask
    if with_eligibility:
        assert result.universe_mask is panel.universe_eligible
    else:
        assert result.universe_mask.tolist() == [True, True, True]
    assert result._panel_owner is panel
    assert result.rows_for_date("2024-01-02").tolist() == [0, 2]
    assert result.mask_for().tolist() == ([True, False, True] if with_eligibility else [True, True, True])
    detached = replace(result)
    assert detached._panel_owner is None
    assert not np.shares_memory(detached.asset_id_by_row, result.asset_id_by_row)


@pytest.mark.parametrize("defect", ["writable", "strided", "dtype", "shape", "length"])
def test_runtime_row_space_rejects_unsealed_or_misaligned_panel_indexes(defect: str) -> None:
    panel = _price_panel()
    stock_ids = np.array(panel.index.stock_id_by_row, copy=True)
    if defect == "strided":
        stock_ids = np.repeat(stock_ids, 2)[::2]
    elif defect == "dtype":
        stock_ids = stock_ids.astype(np.float64)
    elif defect == "shape":
        stock_ids = stock_ids.reshape(-1, 1)
    elif defect == "length":
        stock_ids = stock_ids[:-1]
    if defect != "writable":
        stock_ids.setflags(write=False)
    malformed = replace(panel, index=replace(panel.index, stock_id_by_row=stock_ids))
    with pytest.raises(ContractError):
        _runtime_row_space(malformed)


@pytest.mark.parametrize("as_view", [False, True])
def test_runtime_row_space_detaches_mapped_arrays_without_a_lease(tmp_path, as_view: bool) -> None:
    panel = _price_panel()
    path = tmp_path / "stock_ids.npy"
    np.save(path, panel.index.stock_id_by_row)
    mapped = np.load(path, mmap_mode="r")
    source = np.asarray(mapped) if as_view else mapped
    result = _runtime_row_space(replace(panel, index=replace(panel.index, stock_id_by_row=source)))
    assert not np.shares_memory(result.asset_id_by_row, mapped)
    mapped._mmap.close()
    assert result.asset_id_by_row.tolist() == [0, 0, 1]
    assert not result.asset_id_by_row.flags.writeable


def test_feature_and_signal_batches_register_readonly_aligned_columns() -> None:
    panel = _price_panel()
    store = ColumnStore(panel)
    view = PanelView(panel, store)

    momentum = np.array([0.0, 0.1, 0.2], dtype=np.float64)
    store.register_features(FeatureBatch(columns={"momentum": momentum}))
    assert view.column_names[-1] == "momentum"
    assert view.column("momentum").tolist() == [0.0, 0.1, 0.2]
    assert view.column("momentum").flags.writeable is False
    assert view.series("momentum").tolist() == [0.0, 0.1, 0.2]

    buy, sell = store.register_signals(
        SignalBatch(
            buy_raw=np.array([False, True, True], dtype=bool),
            sell_raw=np.array([False, False, True], dtype=bool),
            columns={"score": np.array([1.0, 2.0, 3.0])},
        )
    )
    assert buy.tolist() == [False, True, True]
    assert sell.tolist() == [False, False, True]
    assert buy.flags.writeable is False
    assert store.column("score").flags.writeable is False
    with pytest.raises(ValueError):
        store.column("score")[0] = 99.0


@pytest.mark.parametrize("name", ["close", "trade_date", "buy_signal_raw", "momentum"])
def test_column_store_rejects_owned_or_duplicate_columns(name: str) -> None:
    panel = _price_panel()
    store = ColumnStore(panel)
    if name == "momentum":
        store.register("momentum", np.arange(3.0), owner="compute_features")
    with pytest.raises(StrategyError, match="cannot overwrite"):
        store.register(name, np.arange(3.0), owner="compute_features")


def test_column_store_rejects_bad_shape_dtype_and_shared_base_storage() -> None:
    panel = _price_panel()
    store = ColumnStore(panel)

    with pytest.raises(StrategyError, match="shape"):
        store.register_features(FeatureBatch(columns={"short": np.array([1.0])}))
    with pytest.raises(StrategyError, match="bool dtype"):
        store.register_signals(
            SignalBatch(buy_raw=np.array([0, 1, 0], dtype=np.int8), sell_raw=np.zeros(3, dtype=bool), columns={})
        )
    with pytest.raises(StrategyError, match="shares writable storage"):
        store.register("alias", panel.columns["close"], owner="compute_features")


def test_strategy_view_does_not_expose_mutable_panel_columns() -> None:
    panel = _price_panel()
    view = PanelView(panel, ColumnStore(panel))

    assert view.stock_id_by_row.tolist() == [0, 0, 1]
    assert view.date_id_by_row.tolist() == [0, 1, 0]
    with pytest.raises(ValueError):
        view.column("close")[0] = 0.0
    with pytest.raises(KeyError, match="unknown panel column"):
        view.column("missing")


def test_panel_view_full_and_empty_subsets_preserve_index_contract() -> None:
    panel = _price_panel()
    store = ColumnStore(panel)
    view = PanelView(panel, store)

    assert view.stock_slice(0) == slice(0, 2)
    assert view.date_rows(0).tolist() == [0, 2]

    empty = view.subset([])
    assert empty.row_count == 0
    assert empty.column("close").tolist() == []
    with pytest.raises(IndexError, match="stock_id out of range"):
        empty.stock_slice(0)
    with pytest.raises(IndexError, match="date_id out of range"):
        empty.date_rows(0)

    nested = view.subset([0, 2]).subset([1])
    assert nested.row_positions.tolist() == [2]
