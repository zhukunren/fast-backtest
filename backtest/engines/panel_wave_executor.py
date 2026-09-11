"""Bounded stock/date/row waves for pure panel computations."""
from __future__ import annotations

from collections.abc import Mapping
from concurrent.futures import Executor

import numpy as np

from backtest.panel_native import ColumnStore, PanelView, PricePanel
from core.exceptions import DataValidationError
from strategies.protocol import FeatureNodeSpec, SignalKernel


def _row_ranges(row_count: int, workers: int) -> list[np.ndarray]:
    actual = min(max(1, int(workers)), max(1, int(row_count)))
    if row_count == 0:
        return [np.empty(0, dtype=np.int64)]
    boundaries = np.linspace(0, row_count, actual + 1, dtype=np.int64)
    return [
        np.arange(int(boundaries[index]), int(boundaries[index + 1]), dtype=np.int64)
        for index in range(actual)
        if int(boundaries[index + 1]) > int(boundaries[index])
    ]


def _stock_row_ranges(panel: PricePanel, workers: int) -> list[np.ndarray]:
    stock_count = len(panel.index.stock_codes)
    actual = min(max(1, int(workers)), max(1, stock_count))
    if stock_count == 0:
        return [np.empty(0, dtype=np.int64)]
    offsets = np.asarray(panel.index.stock_offsets, dtype=np.int64)
    boundaries = [0]
    for part in range(1, actual):
        target = int(panel.row_count) * part / actual
        candidate = int(np.searchsorted(offsets, target, side="left"))
        lower = boundaries[-1] + 1
        upper = stock_count - (actual - part)
        boundaries.append(max(lower, min(candidate, upper)))
    boundaries.append(stock_count)
    return [
        np.arange(
            int(offsets[boundaries[index]]),
            int(offsets[boundaries[index + 1]]),
            dtype=np.int64,
        )
        for index in range(actual)
    ]


def _date_row_ranges(panel: PricePanel, workers: int) -> list[np.ndarray]:
    date_count = len(panel.index.date_offsets) - 1
    actual = min(max(1, int(workers)), max(1, date_count))
    if date_count == 0:
        return [np.empty(0, dtype=np.int64)]
    offsets = np.asarray(panel.index.date_offsets, dtype=np.int64)
    boundaries = [0]
    for part in range(1, actual):
        target = int(panel.row_count) * part / actual
        candidate = int(np.searchsorted(offsets, target, side="left"))
        lower = boundaries[-1] + 1
        upper = date_count - (actual - part)
        boundaries.append(max(lower, min(candidate, upper)))
    boundaries.append(date_count)
    rows: list[np.ndarray] = []
    for index in range(actual):
        chunks = [
            panel.index.date_rows(date_id)
            for date_id in range(boundaries[index], boundaries[index + 1])
        ]
        rows.append(np.concatenate(chunks).astype(np.int64, copy=False))
    return rows


def _date_row_blocks(
    panel: PricePanel,
    workers: int,
    halo: int,
) -> list[tuple[np.ndarray, np.ndarray]]:
    date_count = len(panel.index.date_offsets) - 1
    if date_count == 0:
        empty = np.empty(0, dtype=np.int64)
        return [(empty, empty)]
    actual = min(max(1, int(workers)), date_count)
    offsets = np.asarray(panel.index.date_offsets, dtype=np.int64)
    boundaries = [0]
    for part in range(1, actual):
        target = int(panel.row_count) * part / actual
        candidate = int(np.searchsorted(offsets, target, side="left"))
        lower = boundaries[-1] + 1
        upper = date_count - (actual - part)
        boundaries.append(max(lower, min(candidate, upper)))
    boundaries.append(date_count)
    blocks: list[tuple[np.ndarray, np.ndarray]] = []
    lookback = max(0, int(halo))
    for index in range(actual):
        target_start, target_stop = boundaries[index], boundaries[index + 1]
        input_start = max(0, target_start - lookback)
        input_stop = min(date_count, target_stop + lookback)
        input_rows = np.concatenate(
            [panel.index.date_rows(date_id) for date_id in range(input_start, input_stop)]
        ).astype(np.int64, copy=False)
        target_rows = np.concatenate(
            [panel.index.date_rows(date_id) for date_id in range(target_start, target_stop)]
        ).astype(np.int64, copy=False)
        blocks.append((input_rows, target_rows))
    return blocks


def _invoke_kernel(kernel: object, panel: PanelView) -> object:
    execute = getattr(kernel, "execute", None)
    if callable(execute):
        return execute(panel)
    if callable(kernel):
        return kernel(panel)
    raise DataValidationError("declared panel kernel is not callable")


def _invoke_feature_node(
    panel: PricePanel,
    store: ColumnStore,
    node: FeatureNodeSpec,
    input_rows: np.ndarray,
    target_rows: np.ndarray,
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    result = _invoke_kernel(node.kernel, PanelView(panel, store, input_rows))
    if not hasattr(result, "columns") or not isinstance(result.columns, Mapping):
        raise DataValidationError(f"feature node {node.node_id} must return FeatureBatch")
    names = tuple(str(name) for name in result.columns)
    if names != node.output_names:
        raise DataValidationError(
            f"feature node {node.node_id} returned columns {names}; expected {node.output_names}"
        )
    columns: dict[str, np.ndarray] = {}
    for name in node.output_names:
        values = np.asarray(result.columns[name], dtype=node.output_dtype)
        if values.ndim != 1 or len(values) not in {len(input_rows), len(target_rows)}:
            raise DataValidationError(
                f"feature node {node.node_id} output {name!r} is not aligned "
                f"with its row block: expected={len(input_rows)} or {len(target_rows)} got={values.shape}"
            )
        if len(values) == len(input_rows) and len(input_rows) != len(target_rows):
            values = values[np.isin(input_rows, target_rows)]
        columns[name] = values
    return target_rows, columns


class _WaveColumnStore:
    """Read-only overlay used while one partition runs a node block."""

    __slots__ = ("_base", "_columns")

    def __init__(self, base: ColumnStore, columns: Mapping[str, np.ndarray]) -> None:
        self._base = base
        self._columns = columns

    @property
    def names(self) -> tuple[str, ...]:
        return self._base.names + tuple(
            name for name in self._columns if name not in self._base.names
        )

    def column(self, name: str) -> np.ndarray:
        if name in self._columns:
            return self._columns[name]
        return self._base.column(name)


def _invoke_feature_block(
    panel: PricePanel,
    store: ColumnStore,
    nodes: tuple[FeatureNodeSpec, ...],
    input_rows: np.ndarray,
    target_rows: np.ndarray,
    output_buffers: Mapping[str, np.ndarray],
) -> np.ndarray:
    """Execute a compatible pure node chain inside one row-space block."""

    overlay = _WaveColumnStore(store, output_buffers)
    for node in nodes:
        result = _invoke_kernel(node.kernel, PanelView(panel, overlay, input_rows))
        if not hasattr(result, "columns") or not isinstance(result.columns, Mapping):
            raise DataValidationError(f"feature node {node.node_id} must return FeatureBatch")
        names = tuple(str(name) for name in result.columns)
        if names != node.output_names:
            raise DataValidationError(
                f"feature node {node.node_id} returned columns {names}; expected {node.output_names}"
            )
        for name in node.output_names:
            values = np.asarray(result.columns[name], dtype=node.output_dtype)
            if values.ndim != 1 or len(values) not in {len(input_rows), len(target_rows)}:
                raise DataValidationError(
                    f"feature node {node.node_id} output {name!r} is not aligned "
                    f"with its row block: expected={len(input_rows)} or {len(target_rows)} "
                    f"got={values.shape}"
                )
            if len(values) == len(input_rows) and len(input_rows) != len(target_rows):
                values = values[np.isin(input_rows, target_rows)]
            if len(values) != len(target_rows):
                raise DataValidationError(
                    f"feature node {node.node_id} output {name!r} has invalid target length"
                )
            output_buffers[name][target_rows] = values
    return target_rows


def _invoke_signal_kernel(
    panel: PricePanel,
    store: ColumnStore,
    kernel: SignalKernel,
    rows: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    result = _invoke_kernel(kernel, PanelView(panel, store, rows))
    if not hasattr(result, "buy_raw") or not hasattr(result, "sell_raw"):
        raise DataValidationError("declared signal kernel must return SignalBatch")
    buy_raw = np.asarray(result.buy_raw)
    sell_raw = np.asarray(result.sell_raw)
    if (
        buy_raw.dtype != np.dtype(bool)
        or sell_raw.dtype != np.dtype(bool)
        or buy_raw.ndim != 1
        or sell_raw.ndim != 1
        or len(buy_raw) != len(rows)
        or len(sell_raw) != len(rows)
    ):
        raise DataValidationError("signal kernel masks must be aligned boolean arrays")
    columns = {str(name): np.asarray(values) for name, values in result.columns.items()}
    for name, values in columns.items():
        if values.ndim != 1 or len(values) != len(rows):
            raise DataValidationError(f"signal kernel output {name!r} is not aligned with its row block")
    return buy_raw, sell_raw, columns


class PanelWaveExecutor:
    """Execute one plan's pure graph/signal waves on a shared executor."""

    def __init__(self, *, descriptor, executor: Executor | None, workers: int) -> None:
        self.descriptor = descriptor
        self.executor = executor
        self.workers = max(1, int(workers))

    def _node_blocks(self, panel: PricePanel, node: FeatureNodeSpec) -> list[tuple[np.ndarray, np.ndarray]]:
        parallel = bool(
            self.executor is not None
            and self.workers > 1
            and node.deterministic
            and node.parallel_safe
        )
        if node.scope == "stock":
            rows = (
                _stock_row_ranges(panel, self.workers)
                if parallel
                else [np.arange(panel.row_count, dtype=np.int64)]
            )
            return [(item, item) for item in rows]
        if node.scope in {"date", "date_group"}:
            return _date_row_blocks(panel, self.workers if parallel else 1, node.halo)
        rows = _row_ranges(panel.row_count, self.workers if parallel else 1)
        return [(item, item) for item in rows]

    @staticmethod
    def _partition_kind(node: FeatureNodeSpec) -> str | None:
        scope = str(node.scope or "row").strip().casefold()
        if scope == "stock":
            return "stock"
        if scope in {"date", "date_group"}:
            return "date"
        if scope == "row":
            return "row"
        return None

    def _node_waves(self, nodes: tuple[FeatureNodeSpec, ...]) -> list[tuple[FeatureNodeSpec, ...]]:
        """Group adjacent nodes that share a legal partition boundary."""

        waves: list[tuple[FeatureNodeSpec, ...]] = []
        current: list[FeatureNodeSpec] = []
        current_kind: str | None = None
        current_parallel_safe = False
        current_has_halo = False
        for node in nodes:
            kind = self._partition_kind(node)
            parallel_safe = bool(node.deterministic and node.parallel_safe and kind is not None)
            # A date halo needs a barrier on both sides: a later node may read
            # the neighbouring block's output, which is not present in the
            # preceding wave's target-only write buffers. Non-parallel-safe
            # nodes are barriers as well and must never be fused into a wave
            # containing a pure node.
            has_halo = kind == "date" and int(node.halo) > 0
            can_fuse = bool(
                current
                and parallel_safe
                and current_parallel_safe
                and current_kind == kind
                and not current_has_halo
                and not has_halo
            )
            if not can_fuse:
                if current:
                    waves.append(tuple(current))
                current = [node]
                current_kind = kind
                current_parallel_safe = parallel_safe
                current_has_halo = has_halo
            else:
                current.append(node)
        if current:
            waves.append(tuple(current))
        return waves

    def _wave_blocks(
        self,
        panel: PricePanel,
        nodes: tuple[FeatureNodeSpec, ...],
    ) -> list[tuple[np.ndarray, np.ndarray]]:
        kind = self._partition_kind(nodes[0])
        parallel = bool(
            self.executor is not None
            and self.workers > 1
            and all(node.deterministic and node.parallel_safe for node in nodes)
        )
        workers = self.workers if parallel else 1
        if kind == "stock":
            return [(rows, rows) for rows in _stock_row_ranges(panel, workers)]
        if kind == "date":
            halo = max(int(node.halo) for node in nodes)
            return _date_row_blocks(panel, workers, halo)
        return [(rows, rows) for rows in _row_ranges(panel.row_count, workers)]

    def execute_feature_wave(
        self,
        panel: PricePanel,
        store: ColumnStore,
        nodes: tuple[FeatureNodeSpec, ...],
    ) -> None:
        blocks = self._wave_blocks(panel, nodes)
        parallel = bool(
            self.executor is not None
            and self.workers > 1
            and len(blocks) > 1
            and all(node.deterministic and node.parallel_safe for node in nodes)
        )
        output_buffers = {
            name: np.empty(panel.row_count, dtype=node.output_dtype)
            for node in nodes
            for name in node.output_names
        }
        if parallel:
            futures = [
                self.executor.submit(
                    _invoke_feature_block,
                    panel,
                    store,
                    nodes,
                    input_rows,
                    target_rows,
                    output_buffers,
                )
                for input_rows, target_rows in blocks
            ]
            results = [future.result() for future in futures]
        else:
            results = [
                _invoke_feature_block(
                    panel,
                    store,
                    nodes,
                    input_rows,
                    target_rows,
                    output_buffers,
                )
                for input_rows, target_rows in blocks
            ]
        coverage = np.zeros(panel.row_count, dtype=bool)
        for rows in results:
            if len(rows) and bool(coverage[rows].any()):
                raise DataValidationError("feature wave returned overlapping row blocks")
            coverage[rows] = True
        if not bool(coverage.all()):
            raise DataValidationError("feature wave did not cover the full panel row space")
        for node in nodes:
            for name in node.output_names:
                store.register(name, output_buffers[name], owner=f"feature_wave:{node.node_id}")

    def execute_feature_node(
        self,
        panel: PricePanel,
        store: ColumnStore,
        node: FeatureNodeSpec,
    ) -> None:
        blocks = self._node_blocks(panel, node)
        parallel = bool(
            self.executor is not None
            and self.workers > 1
            and node.deterministic
            and node.parallel_safe
            and len(blocks) > 1
        )
        if parallel:
            futures = [
                self.executor.submit(
                    _invoke_feature_node,
                    panel,
                    store,
                    node,
                    input_rows,
                    target_rows,
                )
                for input_rows, target_rows in blocks
            ]
            results = [future.result() for future in futures]
        else:
            results = [
                _invoke_feature_node(panel, store, node, input_rows, target_rows)
                for input_rows, target_rows in blocks
            ]
        coverage = np.zeros(panel.row_count, dtype=bool)
        merged: dict[str, np.ndarray] = {}
        expected_dtypes: dict[str, np.dtype] = {}
        for rows, columns in results:
            if len(rows) and bool(coverage[rows].any()):
                raise DataValidationError(
                    f"feature node {node.node_id} returned overlapping row blocks"
                )
            coverage[rows] = True
            for name in node.output_names:
                values = np.asarray(columns[name])
                dtype = expected_dtypes.setdefault(name, values.dtype)
                if values.dtype != dtype:
                    raise DataValidationError(
                        f"feature node {node.node_id} output {name!r} changed dtype "
                        "across row blocks"
                    )
                if name not in merged:
                    merged[name] = np.empty(panel.row_count, dtype=dtype)
                merged[name][rows] = values
        if not bool(coverage.all()):
            raise DataValidationError(f"feature node {node.node_id} did not cover the full panel row space")
        for name in node.output_names:
            store.register(name, merged[name], owner=f"feature_node:{node.node_id}")

    def execute_feature_graph(self, panel: PricePanel) -> ColumnStore:
        graph = getattr(self.descriptor.plan, "feature_graph", None)
        if graph is None:
            raise DataValidationError("feature graph execution requires a declared FeatureGraph")
        store = ColumnStore(panel)
        nodes = tuple(graph.topological_nodes())
        for wave in self._node_waves(nodes):
            if len(wave) > 1:
                self.execute_feature_wave(panel, store, wave)
            else:
                self.execute_feature_node(panel, store, wave[0])
        return store

    def execute_signal_kernel(
        self,
        panel: PricePanel,
        store: ColumnStore,
    ) -> tuple[np.ndarray, np.ndarray]:
        kernel = getattr(self.descriptor.plan, "signal_kernel", None)
        if kernel is None:
            raise DataValidationError(
                "signal kernel execution requires a declared SIGNAL_KERNEL"
            )
        scope = str(getattr(kernel, "scope", "row") or "row").strip().casefold()
        parallel = bool(
            self.executor is not None
            and self.workers > 1
            and bool(getattr(kernel, "deterministic", False))
            and bool(getattr(kernel, "parallel_safe", False))
        )
        rows = (
            _date_row_ranges(panel, self.workers if parallel else 1)
            if scope == "date"
            else _row_ranges(panel.row_count, self.workers if parallel else 1)
        )
        if parallel and len(rows) > 1:
            futures = [
                self.executor.submit(
                    _invoke_signal_kernel,
                    panel,
                    store,
                    kernel,
                    block,
                )
                for block in rows
            ]
            results = [future.result() for future in futures]
        else:
            results = [
                _invoke_signal_kernel(panel, store, kernel, block)
                for block in rows
            ]
        coverage = np.zeros(panel.row_count, dtype=bool)
        buy = np.empty(panel.row_count, dtype=bool)
        sell = np.empty(panel.row_count, dtype=bool)
        expected_names: tuple[str, ...] | None = None
        expected_dtypes: dict[str, np.dtype] = {}
        columns: dict[str, np.ndarray] = {}
        for block, (buy_block, sell_block, block_columns) in zip(rows, results, strict=True):
            if len(block) and bool(coverage[block].any()):
                raise DataValidationError("signal kernel returned overlapping row blocks")
            coverage[block] = True
            buy[block] = buy_block
            sell[block] = sell_block
            names = tuple(block_columns)
            if expected_names is None:
                expected_names = names
            elif names != expected_names:
                raise DataValidationError("signal kernel returned different columns across row blocks")
            for name, values in block_columns.items():
                dtype = expected_dtypes.setdefault(name, values.dtype)
                if values.dtype != dtype:
                    raise DataValidationError(
                        f"signal kernel output {name!r} changed dtype across row blocks"
                    )
                if name not in columns:
                    columns[name] = np.empty(panel.row_count, dtype=dtype)
                columns[name][block] = values
        if not bool(coverage.all()):
            raise DataValidationError("signal kernel did not cover the full panel row space")
        from core.panel_contracts import SignalBatch

        return store.register_signals(
            SignalBatch(buy_raw=buy, sell_raw=sell, columns=columns)
        )


__all__ = ["PanelWaveExecutor"]
