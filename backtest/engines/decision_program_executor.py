"""DecisionProgram execution helper for panel-native strategy batches."""
from __future__ import annotations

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
    ) -> None:
        self.descriptor = descriptor
        self.strategy = strategy
        self.spec = spec
        self.profile_timing = bool(profile_timing)
        self.timings = timings

    def _record_stage(self, *, enabled: bool, name: str, started: float) -> None:
        if enabled:
            self.timings[name] = self.timings.get(name, 0.0) + (time.perf_counter() - started)

    def compute_features(self, panel: PricePanel) -> ColumnStore:
        """Compute and register only stock-local feature columns."""
        if panel is None:
            raise DataValidationError("decision program execution requires a sealed PricePanel")
        store = ColumnStore(panel)
        panel_view = PanelView(panel, store)

        started = time.perf_counter()
        feature_plan = getattr(self.descriptor, "feature_plan", None)
        if feature_plan is not None:
            feature_batch = feature_plan.execute(panel_view)
        else:
            feature_batch = self.strategy.compute_features(panel_view)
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
        panel_view = PanelView(panel, store)

        if bool(getattr(self.spec, "use_market_features", False)):
            started = time.perf_counter()
            apply_market_features(panel, store, spec=self.spec)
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
            )
            self._record_stage(
                enabled=self.profile_timing,
                name="batch_panel_cross_section_transforms",
                started=started,
            )

        started = time.perf_counter()
        decision_program = getattr(self.descriptor, "decision_program", None)
        if decision_program is not None:
            decision_batch = decision_program.execute(panel_view)
            buy_raw, sell_raw = store.register_decisions(decision_batch)
        else:
            signal_batch = self.strategy.compute_signals(panel_view)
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
        )

    def execute(self, panel: PricePanel) -> DecisionProgramExecutionResult:
        """Execute features, full-panel transforms, and raw signal generation."""
        store = self.compute_features(panel)
        return self.execute_signal_stage(panel, store)


__all__ = ["DecisionProgramExecutionResult", "DecisionProgramExecutor"]
