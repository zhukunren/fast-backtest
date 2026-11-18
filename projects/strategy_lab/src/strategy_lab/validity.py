"""Prefix evidence for the strategy portion of a frozen panel signal run."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from time import perf_counter
from types import MappingProxyType
from typing import TYPE_CHECKING

import numpy as np
from core.caching.array_identity import ArrayFingerprintMemo, InputFingerprintUnavailable
from core.panel_storage import PanelIndex, PricePanel

if TYPE_CHECKING:
    from backtest.pipeline_result import BatchBacktestResult
    from strategies.descriptor import LoadedStrategyDescriptor

PREFIX_AUDIT = "panel-prefix-causality-v1"


class PrefixViolation(ValueError):
    """A compiled feature or signal changed in an already-observable prefix."""


def _prefix(panel: PricePanel, rows: np.ndarray) -> PricePanel:
    columns = {name: np.asarray(values)[rows] for name, values in panel.columns.items()}
    for values in columns.values():
        values.setflags(write=False)
    codes = columns["stock_code"]
    index = PanelIndex.build(codes, columns["trade_date"], assume_normalized=True)
    columns["trade_date"] = index.trade_dates
    return PricePanel(index=index, stock_code_by_row=codes, columns=MappingProxyType(columns))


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
        self, *, candidate_id: str, context: str, descriptor_factory: Callable[[], LoadedStrategyDescriptor]
    ) -> None:
        self.descriptor_factory = descriptor_factory
        self.seconds = 0.0
        self.evidence = {
            "schema": PREFIX_AUDIT,
            "candidate_id": candidate_id,
            "context": context,
            "status": "unknown",
            "reason": "prefix_check_unavailable",
            "prefixes": [],
        }

    def __call__(self, batch: BatchBacktestResult) -> None:
        started = perf_counter()
        try:
            self._check_prefixes(batch)
        finally:
            self.seconds = perf_counter() - started

    def _check_prefixes(self, batch: BatchBacktestResult) -> None:
        from backtest.engines.decision_program_executor import DecisionProgramExecutor

        panel = batch.price_panel
        dates = panel.index.unique_trade_dates
        if len(dates) < 3:
            self.evidence["reason"] = "insufficient_trade_dates"
            return
        cutoffs = (len(dates) // 3 - 1, 2 * len(dates) // 3 - 1)
        for cutoff in cutoffs:
            rows = np.flatnonzero(panel.index.date_id_by_row <= cutoff)
            prefix = _prefix(panel, rows)
            descriptor = self.descriptor_factory()
            shortened = DecisionProgramExecutor(
                descriptor=descriptor,
                strategy=descriptor.strategy,
                spec=descriptor.spec,
                timings={},
                profile_timing=False,
            ).execute(prefix)
            self.evidence["prefixes"].append({"through": str(dates[cutoff].astype("datetime64[D]")), "rows": len(rows)})
            try:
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
