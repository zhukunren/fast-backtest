"""DecisionProgram execution helper for panel-native strategy batches."""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import Executor
from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np

from backtest.panel_native import ColumnStore, PanelView, PricePanel
from core.exceptions import DataValidationError
from strategies.market_features import apply_cross_section_transforms, apply_market_features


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


def _date_row_ranges(panel: PricePanel, workers: int) -> list[np.ndarray]:
    date_count = len(panel.index.date_offsets) - 1
    actual = min(max(1, int(workers)), max(1, int(date_count)))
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
        chunks = [panel.index.date_rows(date_id) for date_id in range(boundaries[index], boundaries[index + 1])]
        rows.append(np.concatenate(chunks).astype(np.int64, copy=False))
    return rows


def _invoke_signal_kernel(
    panel: PricePanel, store: ColumnStore, kernel: object, rows: np.ndarray
) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    panel_view = PanelView(panel, store, rows)
    execute = getattr(kernel, "execute", None)
    result = execute(panel_view) if callable(execute) else kernel(panel_view)  # type: ignore[operator]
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
    columns = getattr(result, "columns", {})
    if not isinstance(columns, Mapping):
        raise DataValidationError("signal kernel columns must be a mapping")
    normalized_columns = {str(name): np.asarray(values) for name, values in columns.items()}
    for name, values in normalized_columns.items():
        if values.ndim != 1 or len(values) != len(rows):
            raise DataValidationError(f"signal kernel output {name!r} is not aligned with its row block")
    return buy_raw, sell_raw, normalized_columns


@dataclass(frozen=True, slots=True)
class DecisionProgramExecutionResult:
    """Aligned column store plus raw buy/sell decision masks."""

    column_store: ColumnStore
    buy_raw: np.ndarray
    sell_raw: np.ndarray
    feature_names: tuple[str, ...]
    feature_execution_path: str = "shared"
    feature_node_count: int = 0


class DecisionProgramExecutor:
    """Execute the descriptor-owned feature and decision program on one sealed panel."""

    def __init__(
        self,
        *,
        descriptor,
        strategy,
        spec,
        profile_timing: bool,
        timings: dict[str, float],
        parallel_executor: Executor | None = None,
        parallel_workers: int = 1,
        parallel_signal_stages: bool = True,
        execution_cache: Any | None = None,
        node_cache_identity: Mapping[str, object] | None = None,
        check_cancelled: Callable[[], None] | None = None,
    ) -> None:
        self.descriptor = descriptor
        self.strategy = strategy
        self.spec = spec
        self.profile_timing = bool(profile_timing)
        self.timings = timings
        self.parallel_executor = parallel_executor
        self.parallel_workers = max(1, int(parallel_workers))
        self.parallel_signal_stages = bool(parallel_signal_stages)
        self.execution_cache = execution_cache
        self.node_cache_identity = node_cache_identity
        self._cancellation_check = check_cancelled
        self._feature_execution_path = "shared"
        self._feature_node_count = 0

    def _check_cancelled(self) -> None:
        if self._cancellation_check is not None:
            self._cancellation_check()

    @property
    def _signal_executor(self) -> Executor | None:
        return self.parallel_executor if self.parallel_signal_stages else None

    @property
    def _signal_workers(self) -> int:
        return self.parallel_workers if self.parallel_signal_stages else 1

    def _record_stage(self, *, enabled: bool, name: str, started: float) -> None:
        if enabled:
            self.timings[name] = self.timings.get(name, 0.0) + (time.perf_counter() - started)

    def _has_explicit_stock_kernel(self) -> bool:
        plan = getattr(self.descriptor, "plan", None)
        return bool(
            getattr(plan, "feature_kernel", None) is not None
            and callable(getattr(plan.feature_kernel, "execute", None))
        )

    def _compute_stock_kernel_features(self, panel: PricePanel) -> ColumnStore:
        """Run an explicitly stock-local kernel once per complete stock history."""
        plan = self.descriptor.plan
        merged_arrays: dict[str, np.ndarray] | None = None
        expected_names: tuple[str, ...] | None = None
        row_cursor = 0
        kernel = getattr(plan, "feature_kernel", None)
        if kernel is None or not callable(getattr(kernel, "execute", None)):
            raise DataValidationError("typed stock feature execution requires a callable FEATURE_KERNEL")

        for stock_id in range(len(panel.index.stock_codes)):
            self._check_cancelled()
            stock_panel = panel.stock_range(stock_id, stock_id + 1)
            stock_store = ColumnStore(stock_panel)
            feature_batch = kernel.execute(PanelView(stock_panel, stock_store))
            stock_store.register_features(feature_batch)
            names = stock_store.names
            if expected_names is None:
                expected_names = names
                merged_arrays = {
                    name: np.empty(panel.row_count, dtype=np.asarray(stock_store.column(name)).dtype) for name in names
                }
            elif names != expected_names:
                raise DataValidationError(
                    "stock feature kernel returned different columns for different stocks: "
                    f"expected={expected_names} got={names}"
                )

            row_stop = row_cursor + stock_panel.row_count
            if row_stop > panel.row_count:
                raise DataValidationError("stock feature kernel exceeded the panel row space")
            for name in expected_names or ():
                values = np.asarray(stock_store.column(name))
                target = merged_arrays[name]
                if values.dtype != target.dtype:
                    raise DataValidationError(
                        f"stock feature kernel changed dtype for {name!r}: expected={target.dtype} got={values.dtype}"
                    )
                target[row_cursor:row_stop] = values
            row_cursor = row_stop

        if row_cursor != panel.row_count:
            raise DataValidationError(
                "stock feature kernel did not cover the full panel row space: "
                f"covered={row_cursor} rows={panel.row_count}"
            )

        store = ColumnStore(panel)
        for name in expected_names or ():
            store.register(name, merged_arrays[name], owner="stock_feature_kernel")
        return store

    def _shared_feature_plan(self):
        plan = getattr(self.descriptor, "plan", None)
        shared = getattr(plan, "shared_plan", None)
        if shared is None:
            return None
        if str(getattr(shared, "execution_mode", "")).strip().casefold() != "panel":
            raise DataValidationError("panel execution requires a shared strategy plan with execution_mode='panel'")
        feature_plan = getattr(shared, "feature_plan", None)
        return feature_plan

    def _author_hook_compatibility_enabled(self) -> bool:
        plan = getattr(self.descriptor, "plan", None)
        return bool(getattr(plan, "author_hook_compatibility", False))

    @staticmethod
    def _row_space_adapter(panel: PricePanel):
        RowSpace = getattr(__import__("quant_runtime.row_space", fromlist=("RowSpace",)), "RowSpace")

        trade_dates = tuple(str(value) for value in np.datetime_as_string(panel.index.unique_trade_dates, unit="D"))
        eligible = panel.universe_eligible
        if eligible is None:
            eligible = np.ones(panel.row_count, dtype=bool)
            eligible.setflags(write=False)
        return RowSpace(
            stock_codes=tuple(panel.index.stock_codes),
            trade_dates=trade_dates,
            asset_id_by_row=panel.index.stock_id_by_row,
            date_id_by_row=panel.index.date_id_by_row,
            asset_offsets=panel.index.stock_offsets,
            date_offsets=panel.index.date_offsets,
            rows_by_date=panel.index.rows_by_date,
            target_rows_by_horizon={},
            universe_mask=eligible,
            availability_masks={},
            eligibility_mask=eligible,
            calendar_dates=trade_dates,
            row_by_asset_date={},
        )

    def _compute_shared_feature_plan(self, panel: PricePanel, feature_plan) -> ColumnStore:
        stores = __import__("quant_runtime.stores", fromlist=("BaseColumnStore", "BaseRef"))
        BaseColumnStore, BaseRef = stores.BaseColumnStore, stores.BaseRef

        row_space = self._row_space_adapter(panel)
        refs: dict[str, BaseRef] = {}
        for node in feature_plan.nodes:
            for ref in node.inputs:
                if isinstance(ref, BaseRef):
                    refs.setdefault(ref.name, ref)
        missing = sorted(name for name in refs if name not in panel.columns)
        if missing:
            raise DataValidationError(f"shared feature plan inputs are missing from PricePanel: {missing}")
        base_store = BaseColumnStore.borrowed(row_space, ((ref, panel.columns[ref.name]) for ref in refs.values()))
        output_boundaries = getattr(self.descriptor.plan, "output_boundaries", None)
        boundary_names = tuple(
            str(name).strip() for name in getattr(output_boundaries, "feature", ()) if str(name).strip()
        )
        if not boundary_names:
            boundary_names = tuple(node.output.name for node in feature_plan.nodes if node.export)
        refs_by_name = {node.output.name: node.output for node in feature_plan.nodes}
        refs_by_name.update({alias.name: alias for alias in getattr(feature_plan, "aliases", {})})
        unknown = sorted(set(boundary_names).difference(refs_by_name), key=str.casefold)
        if unknown:
            raise DataValidationError(f"shared feature output boundary contains unknown columns: {unknown}")
        feature_store = feature_plan.execute(
            base_store,
            parameters=getattr(self.descriptor, "parameters", None),
            node_cache=self.execution_cache,
            node_cache_identity=self.node_cache_identity,
            requested_outputs=boundary_names,
            parallel_executor=self.parallel_executor,
            parallel_workers=self.parallel_workers,
        )
        output = ColumnStore(panel)
        for name in boundary_names:
            node_ref = refs_by_name[name]
            output.register(name, feature_store.get(node_ref), owner="shared_feature_plan")
        self._feature_execution_path = "shared"
        self._feature_node_count = len(feature_plan.nodes)
        self.timings["batch_shared_feature_node_count"] = float(len(feature_plan.nodes))
        if self.profile_timing:
            for name, value in feature_store.execution_diagnostics.items():
                if name.startswith("parallel_"):
                    self.timings[f"batch_shared_{name}"] = float(value)
        return output

    def compute_features(self, panel: PricePanel) -> ColumnStore:
        """Compute and register only stock-local feature columns."""
        self._check_cancelled()
        if panel is None:
            raise DataValidationError("decision program execution requires a sealed PricePanel")

        shared = getattr(getattr(self.descriptor, "plan", None), "shared_plan", None)
        if getattr(shared, "transition", {}).get("sandbox_session_bound"):
            # The callback belongs to the platform-owned proxy; candidate
            # Python runs only behind its isolated data port.
            self.strategy._isolated_validate_panel(
                panel,
                lambda checked_panel: self._compute_shared_feature_plan(checked_panel, self._shared_feature_plan()),
            )

        started = time.perf_counter()
        shared_feature_plan = self._shared_feature_plan()
        if shared_feature_plan is not None:
            store = self._compute_shared_feature_plan(panel, shared_feature_plan)
        elif self._has_explicit_stock_kernel():
            store = self._compute_stock_kernel_features(panel)
            self._feature_execution_path = "typed_kernel"
        elif getattr(self.descriptor.plan, "signal_kernel", None) is not None:
            # A signal-only typed plan is allowed to consume raw panel columns.
            # It still travels through the same descriptor-owned plan boundary.
            store = ColumnStore(panel)
        elif self._author_hook_compatibility_enabled():
            # This branch is available only to a direct StrategyPlan.compile()
            # call that explicitly omitted a feature graph.  Descriptor-loaded
            # production plans are required to carry a compiled shared plan.
            store = ColumnStore(panel)
            feature_batch = self.descriptor.plan.execute_features(PanelView(panel, store))
            store.register_features(feature_batch)
            self._feature_execution_path = "author_hook_compatibility"
        else:
            raise DataValidationError("panel execution requires a compiled shared feature plan or typed FEATURE_KERNEL")
        self._record_stage(enabled=self.profile_timing, name="batch_panel_build_features", started=started)
        self._check_cancelled()
        return store

    def apply_market_stages(self, panel: PricePanel, store: ColumnStore) -> None:
        """Apply causal market and cross-section features for either decision kind."""
        self._check_cancelled()
        if panel is None:
            raise DataValidationError("decision program execution requires a sealed PricePanel")
        if store is None:
            raise DataValidationError("decision program signal stage requires a ColumnStore")
        cross_section_started = time.perf_counter()

        if bool(getattr(self.spec, "use_market_features", False)):
            started = time.perf_counter()
            apply_market_features(
                panel,
                store,
                spec=self.spec,
                parallel_executor=self._signal_executor,
                parallel_workers=self._signal_workers,
            )
            self._record_stage(enabled=self.profile_timing, name="batch_panel_prepare_market_features", started=started)

        self._check_cancelled()
        advanced = getattr(self.descriptor, "advanced", None)
        cross_section_transforms = getattr(advanced, "cross_section_transforms", ())
        if cross_section_transforms:
            started = time.perf_counter()
            apply_cross_section_transforms(
                panel,
                store,
                cross_section_transforms,
                parallel_executor=self._signal_executor,
                parallel_workers=self._signal_workers,
            )
            self._record_stage(
                enabled=self.profile_timing, name="batch_panel_cross_section_transforms", started=started
            )
        if (
            self._signal_executor is not None
            and self._signal_workers > 1
            and (bool(getattr(self.spec, "use_market_features", False)) or bool(cross_section_transforms))
        ):
            self._record_stage(
                enabled=self.profile_timing, name="batch_panel_cross_section_wave", started=cross_section_started
            )
        self._check_cancelled()

    def execute_signal_stage(self, panel: PricePanel, store: ColumnStore) -> DecisionProgramExecutionResult:
        """Apply full-panel stages and generate raw signals from features."""
        self._check_cancelled()
        if panel is None or store is None:
            self.apply_market_stages(panel, store)
        feature_names = store.names
        panel_view = PanelView(panel, store)
        self.apply_market_stages(panel, store)
        self._check_cancelled()
        started = time.perf_counter()
        signal_kernel = getattr(self.descriptor.plan, "signal_kernel", None)
        if signal_kernel is not None:
            parallel = bool(
                self._signal_executor is not None
                and self._signal_workers > 1
                and bool(getattr(signal_kernel, "deterministic", False))
                and bool(getattr(signal_kernel, "parallel_safe", False))
            )
            scope = str(getattr(signal_kernel, "scope", "row") or "row").strip().casefold()
            rows = (
                _date_row_ranges(panel, self._signal_workers if parallel else 1)
                if scope == "date"
                else _row_ranges(panel.row_count, self._signal_workers if parallel else 1)
            )
            if parallel and len(rows) > 1:
                futures = [
                    self._signal_executor.submit(_invoke_signal_kernel, panel, store, signal_kernel, block)
                    for block in rows
                ]
                results = [future.result() for future in futures]
            else:
                results = [_invoke_signal_kernel(panel, store, signal_kernel, block) for block in rows]
            buy_raw = np.empty(panel.row_count, dtype=bool)
            sell_raw = np.empty(panel.row_count, dtype=bool)
            coverage = np.zeros(panel.row_count, dtype=bool)
            expected_names: tuple[str, ...] | None = None
            expected_dtypes: dict[str, np.dtype] = {}
            signal_columns: dict[str, np.ndarray] = {}
            for block, (buy_block, sell_block, block_columns) in zip(rows, results, strict=True):
                if len(block) and bool(coverage[block].any()):
                    raise DataValidationError("signal kernel returned overlapping row blocks")
                coverage[block] = True
                buy_raw[block] = buy_block
                sell_raw[block] = sell_block
                names = tuple(block_columns)
                if expected_names is None:
                    expected_names = names
                elif names != expected_names:
                    raise DataValidationError("signal kernel returned different columns across row blocks")
                for name, values in block_columns.items():
                    dtype = expected_dtypes.setdefault(name, values.dtype)
                    if values.dtype != dtype:
                        raise DataValidationError(f"signal kernel output {name!r} changed dtype across row blocks")
                    if name not in signal_columns:
                        signal_columns[name] = np.empty(panel.row_count, dtype=dtype)
                    signal_columns[name][block] = values
            if not bool(coverage.all()):
                raise DataValidationError("signal kernel did not cover the full panel row space")
            from core.panel_contracts import SignalBatch

            buy_raw, sell_raw = store.register_signals(
                SignalBatch(buy_raw=buy_raw, sell_raw=sell_raw, columns=signal_columns)
            )
        else:
            signal_batch = self.descriptor.plan.execute_signals(panel_view)
            buy_raw, sell_raw = store.register_signals(signal_batch)
        self._record_stage(enabled=self.profile_timing, name="batch_panel_build_signals", started=started)
        self._check_cancelled()
        return DecisionProgramExecutionResult(
            column_store=store,
            buy_raw=buy_raw,
            sell_raw=sell_raw,
            feature_names=feature_names,
            feature_execution_path=self._feature_execution_path,
            feature_node_count=self._feature_node_count,
        )

    def execute(self, panel: PricePanel) -> DecisionProgramExecutionResult:
        """Execute features, full-panel transforms, and raw signal generation."""
        store = self.compute_features(panel)
        return self.execute_signal_stage(panel, store)


__all__ = ["DecisionProgramExecutionResult", "DecisionProgramExecutor"]
