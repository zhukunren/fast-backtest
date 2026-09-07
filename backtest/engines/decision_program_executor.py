"""DecisionProgram execution helper for panel-native strategy batches."""
from __future__ import annotations

from concurrent.futures import Executor
from dataclasses import dataclass
import time

import numpy as np

from backtest.panel_native import ColumnStore, PanelView, PricePanel
from core.exceptions import DataValidationError
from strategies.market_features import apply_cross_section_transforms, apply_market_features


@dataclass(frozen=True, slots=True)
class DecisionProgramExecutionResult:
    """Aligned column store plus raw buy/sell decision masks."""

    column_store: ColumnStore
    buy_raw: np.ndarray
    sell_raw: np.ndarray
    feature_names: tuple[str, ...]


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
    ) -> None:
        self.descriptor = descriptor
        self.strategy = strategy
        self.spec = spec
        self.profile_timing = bool(profile_timing)
        self.timings = timings
        self.parallel_executor = parallel_executor
        self.parallel_workers = max(1, int(parallel_workers))
        self.parallel_signal_stages = bool(parallel_signal_stages)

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
            and getattr(plan, "parallel_feature_safe", False)
        )

    def _compute_stock_kernel_features(self, panel: PricePanel) -> ColumnStore:
        """Run an explicitly stock-local kernel once per complete stock history."""
        plan = self.descriptor.plan
        merged_arrays: dict[str, np.ndarray] | None = None
        expected_names: tuple[str, ...] | None = None
        row_cursor = 0

        for stock_id in range(len(panel.index.stock_codes)):
            stock_panel = panel.stock_range(stock_id, stock_id + 1)
            stock_store = ColumnStore(stock_panel)
            feature_batch = plan.execute_features(PanelView(stock_panel, stock_store))
            stock_store.register_features(feature_batch)
            names = stock_store.names
            if expected_names is None:
                expected_names = names
                merged_arrays = {
                    name: np.empty(
                        panel.row_count,
                        dtype=np.asarray(stock_store.column(name)).dtype,
                    )
                    for name in names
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
                        f"stock feature kernel changed dtype for {name!r}: "
                        f"expected={target.dtype} got={values.dtype}"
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

    def compute_features(self, panel: PricePanel) -> ColumnStore:
        """Compute and register only stock-local feature columns."""
        if panel is None:
            raise DataValidationError("decision program execution requires a sealed PricePanel")

        started = time.perf_counter()
        if getattr(self.descriptor.plan, "feature_graph", None) is not None:
            from .panel_wave_executor import PanelWaveExecutor

            store = PanelWaveExecutor(
                descriptor=self.descriptor,
                executor=self.parallel_executor,
                workers=self.parallel_workers,
            ).execute_feature_graph(panel)
        elif self._has_explicit_stock_kernel():
            store = self._compute_stock_kernel_features(panel)
        else:
            store = ColumnStore(panel)
            feature_batch = self.descriptor.plan.execute_features(PanelView(panel, store))
            store.register_features(feature_batch)
        self._record_stage(
            enabled=self.profile_timing,
            name="batch_panel_build_features",
            started=started,
        )
        return store

    def execute_signal_stage(
        self,
        panel: PricePanel,
        store: ColumnStore,
    ) -> DecisionProgramExecutionResult:
        """Apply full-panel stages and generate raw signals from features."""
        if panel is None:
            raise DataValidationError("decision program execution requires a sealed PricePanel")
        if store is None:
            raise DataValidationError("decision program signal stage requires a ColumnStore")
        feature_names = store.names
        panel_view = PanelView(panel, store)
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
            self._record_stage(
                enabled=self.profile_timing,
                name="batch_panel_prepare_market_features",
                started=started,
            )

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
                enabled=self.profile_timing,
                name="batch_panel_cross_section_transforms",
                started=started,
            )
        if (
            self._signal_executor is not None
            and self._signal_workers > 1
            and (
                bool(getattr(self.spec, "use_market_features", False))
                or bool(cross_section_transforms)
            )
        ):
            self._record_stage(
                enabled=self.profile_timing,
                name="batch_panel_cross_section_wave",
                started=cross_section_started,
            )

        started = time.perf_counter()
        signal_kernel = getattr(self.descriptor.plan, "signal_kernel", None)
        if signal_kernel is not None:
            from .panel_wave_executor import PanelWaveExecutor

            buy_raw, sell_raw = PanelWaveExecutor(
                descriptor=self.descriptor,
                executor=self._signal_executor,
                workers=self._signal_workers,
            ).execute_signal_kernel(panel, store)
        else:
            signal_batch = self.descriptor.plan.execute_signals(panel_view)
            buy_raw, sell_raw = store.register_signals(signal_batch)
        self._record_stage(
            enabled=self.profile_timing,
            name="batch_panel_build_signals",
            started=started,
        )
        return DecisionProgramExecutionResult(
            column_store=store,
            buy_raw=buy_raw,
            sell_raw=sell_raw,
            feature_names=feature_names,
        )

    def execute(self, panel: PricePanel) -> DecisionProgramExecutionResult:
        """Execute features, full-panel transforms, and raw signal generation."""
        store = self.compute_features(panel)
        return self.execute_signal_stage(panel, store)


__all__ = ["DecisionProgramExecutionResult", "DecisionProgramExecutor"]
