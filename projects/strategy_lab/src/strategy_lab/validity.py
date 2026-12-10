"""Prefix evidence for the strategy portion of a frozen panel signal run."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from sys import getsizeof
from types import MappingProxyType
from typing import TYPE_CHECKING
from weakref import ReferenceType, ref

import numpy as np
from core.caching.array_identity import ArrayFingerprintMemo, InputFingerprintUnavailable, sealed_storage
from core.panel.storage import PanelIndex, PricePanel

if TYPE_CHECKING:
    from backtest.orchestration.mode_runners import StageTimer
    from backtest.pipeline_result import BatchBacktestResult
    from strategies.descriptor import LoadedStrategyDescriptor

PREFIX_AUDIT = "panel-prefix-causality-v1"


class PrefixViolation(ValueError):
    """A compiled feature or signal changed in an already-observable prefix."""


@dataclass(frozen=True, slots=True)
class PrefixIndex:
    rows: np.ndarray
    index: PanelIndex

    @property
    def retained_bytes(self) -> int:
        index = self.index
        arrays = (
            self.rows,
            index.stock_id_by_row,
            index.stock_offsets,
            index.trade_dates,
            index.date_id_by_row,
            index.rows_by_date,
            index.date_offsets,
            index.next_row_by_row,
        )
        date_memo_bytes = (len(index.date_offsets) - 1) * index.trade_dates.dtype.itemsize
        return (
            sum(array.nbytes for array in arrays)
            + getsizeof(index.stock_codes)
            + sum(getsizeof(code) for code in index.stock_codes)
            + date_memo_bytes
        )


class PrefixIndexCache:
    """Keep the two read-only indexes for the current sealed row space."""

    def __init__(self) -> None:
        self._source: tuple[ReferenceType[np.ndarray], ...] = ()
        self._indexes: dict[int, PrefixIndex] = {}
        self.retained_bytes = 0
        self.hits = 0
        self.misses = 0
        self.admission_rejections = 0

    def select(self, panel: PricePanel, cutoff: int, timer: StageTimer, *, budget_bytes: int) -> PrefixIndex:
        arrays = (panel.columns["stock_code"], panel.columns["trade_date"], panel.index.date_id_by_row)
        cacheable = budget_bytes > 0 and all(sealed_storage(array) for array in arrays)
        if (
            not cacheable
            or self.retained_bytes > budget_bytes
            or len(self._source) != len(arrays)
            or any(reference() is not array for reference, array in zip(self._source, arrays, strict=True))
        ):
            self.clear()
            if cacheable:
                self._source = tuple(ref(array) for array in arrays)
        cached = self._indexes.get(cutoff)
        if cached is not None:
            self.hits += 1
            return cached
        self.misses += 1
        with timer.measure("panel_prefix_row_select"):
            rows = np.flatnonzero(panel.index.date_id_by_row <= cutoff)
            rows.setflags(write=False)
        with timer.measure("panel_prefix_index_build"):
            dates = np.asarray(arrays[1])[rows]
            dates.setflags(write=False)
            index = PanelIndex.build(np.asarray(arrays[0])[rows], dates, assume_normalized=True)
        result = PrefixIndex(rows, index)
        if cacheable:
            size = result.retained_bytes
            if self.retained_bytes + size <= budget_bytes:
                self._indexes[cutoff] = result
                self.retained_bytes += size
            else:
                self.admission_rejections += 1
        return result

    def counters(self) -> dict[str, int]:
        return {"hits": self.hits, "misses": self.misses, "admission_rejections": self.admission_rejections}

    def clear(self) -> None:
        self._source = ()
        self._indexes.clear()
        self.retained_bytes = 0


def _prefix(panel: PricePanel, layout: PrefixIndex, timer: StageTimer) -> PricePanel:
    with timer.measure("panel_prefix_input_slice"):
        columns = {
            name: layout.index.trade_dates if name == "trade_date" else np.asarray(values)[layout.rows]
            for name, values in panel.columns.items()
        }
        for values in columns.values():
            values.setflags(write=False)
    return PricePanel(index=layout.index, stock_code_by_row=columns["stock_code"], columns=MappingProxyType(columns))


def _equal(expected: np.ndarray, observed: np.ndarray) -> bool:
    if expected.dtype != observed.dtype:
        return False
    if expected.dtype.hasobject:
        memo = ArrayFingerprintMemo(1)
        return memo.fingerprint({"values": expected}) == memo.fingerprint({"values": observed})
    return bool(np.array_equal(expected, observed, equal_nan=expected.dtype.kind in "fcmM"))


def _compare(batch, shortened, rows: np.ndarray) -> str | None:
    if set(batch.column_store.names) != set(shortened.column_store.names):
        return "derived_column_schema"
    for name in batch.column_store.names:
        if not _equal(batch.column_store.column(name)[rows], shortened.column_store.column(name)):
            return name
    for name in ("buy_raw", "sell_raw"):
        if not _equal(np.asarray(getattr(batch, name))[rows], getattr(shortened, name)):
            return name
    return None


class PanelPrefixAudit:
    """Compare the actual compiled program on complete-date market prefixes."""

    def __init__(
        self,
        *,
        candidate_id: str,
        context: str,
        descriptor_factory: Callable[[], LoadedStrategyDescriptor],
        prefix_indexes: PrefixIndexCache,
        retention_headroom: Callable[[PricePanel], int] | None,
    ) -> None:
        from backtest.orchestration.mode_runners import StageTimer

        self.descriptor_factory = descriptor_factory
        self.prefix_indexes = prefix_indexes
        self.retention_headroom = retention_headroom
        self.timer = StageTimer(enabled=True)
        self.index_delta: dict[str, int] = {}
        self.evidence = {
            "schema": PREFIX_AUDIT,
            "candidate_id": candidate_id,
            "context": context,
            "status": "unknown",
            "reason": "prefix_check_unavailable",
            "prefixes": [],
        }

    def __call__(self, batch: BatchBacktestResult) -> None:
        before = self.prefix_indexes.counters()
        with self.timer.measure("panel_prefix_audit"):
            try:
                self._check_prefixes(batch)
            finally:
                self.index_delta = {
                    name: value - before[name] for name, value in self.prefix_indexes.counters().items()
                }

    def _check_prefixes(self, batch: BatchBacktestResult) -> None:
        from backtest.engines.decision_program_executor import DecisionProgramExecutor

        panel = batch.price_panel
        dates = panel.index.unique_trade_dates
        if len(dates) < 3:
            self.evidence["reason"] = "insufficient_trade_dates"
            return
        cutoffs = (len(dates) // 3 - 1, 2 * len(dates) // 3 - 1)
        budget = self.retention_headroom(panel) if self.retention_headroom is not None else 0
        for cutoff in cutoffs:
            layout = self.prefix_indexes.select(panel, cutoff, self.timer, budget_bytes=budget)
            rows = layout.rows
            prefix = _prefix(panel, layout, self.timer)
            with self.timer.measure("panel_prefix_descriptor"):
                descriptor = self.descriptor_factory()
            stages: dict[str, float] = {}
            with self.timer.measure("panel_prefix_compute"):
                shortened = DecisionProgramExecutor(
                    descriptor=descriptor,
                    strategy=descriptor.strategy,
                    spec=descriptor.spec,
                    timings=stages,
                    profile_timing=True,
                ).execute(prefix)
            self.timer.add_many(
                {
                    "panel_prefix_features": stages.get("batch_panel_build_features", 0.0),
                    "panel_prefix_cross_section": stages.get("batch_panel_cross_section", 0.0),
                    "panel_prefix_signals": stages.get("batch_panel_build_signals", 0.0),
                }
            )
            self.evidence["prefixes"].append({"through": str(dates[cutoff].astype("datetime64[D]")), "rows": len(rows)})
            try:
                with self.timer.measure("panel_prefix_compare"):
                    mismatch = _compare(batch, shortened, rows)
            except InputFingerprintUnavailable:
                self.evidence["reason"] = "uncomparable_feature_values"
                return
            if mismatch is not None:
                self.evidence.update(status="failed", reason="causality_failed", column=mismatch)
                raise PrefixViolation(f"panel prefix changed at {self.evidence['prefixes'][-1]['through']}: {mismatch}")
            del shortened, prefix
        spec = descriptor.spec
        names = batch.column_store.names
        if (spec.use_index_timing and "time_ok" not in names) or (
            spec.use_board_timing and ("board_time_ok" not in names or len(spec.board_index_codes) > 1)
        ):
            self.evidence["reason"] = "external_timing_not_probed"
        else:
            self.evidence.update(status="passed", reason="checked_date_prefixes")


def validity_status(result: Mapping, candidate_id: str) -> str:
    evidence = result.get("validity")
    strategy = result.get("strategy_evidence")
    if not isinstance(evidence, Mapping) or not isinstance(strategy, Mapping):
        return "unknown"
    if (
        evidence.get("schema") != PREFIX_AUDIT
        or evidence.get("candidate_id") != candidate_id
        or not evidence.get("context")
        or evidence["context"] != strategy.get("behavior_context")
        or evidence.get("status") not in {"passed", "failed"}
        or not evidence.get("prefixes")
    ):
        return "unknown"
    return evidence["status"]
