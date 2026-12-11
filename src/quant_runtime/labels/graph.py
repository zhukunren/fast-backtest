"""Future-label graph executed after feature sealing."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping

import numpy as np

from core.research_identity import stable_hash

from ..exceptions import CausalityError, ContractError
from ..stores import BaseColumnStore, BaseRef, FeatureRef, LabelRef, LabelStore
from .horizons import HorizonMap, TradingCalendar


@dataclass(frozen=True, slots=True)
class LabelNodeSpec:
    node_id: str
    operation_id: str
    current_ref: BaseRef
    target_ref: BaseRef
    horizon: int
    output: LabelRef
    benchmark_ref: BaseRef | None = None
    params: Mapping[str, Any] = field(default_factory=dict)
    missing_policy: str = "nan"
    entry_offset: int = 0
    target_offset: int | None = None
    benchmark_target_ref: BaseRef | None = None

    def __post_init__(self) -> None:
        if self.output.node_id != self.node_id:
            raise ContractError("LabelRef.node_id must match LabelNodeSpec")
        if isinstance(self.current_ref, FeatureRef) or isinstance(self.target_ref, FeatureRef):
            raise CausalityError("LabelNodeSpec can read raw inputs only")
        if int(self.horizon) <= 0:
            raise ContractError("label horizon must be positive")
        if self.missing_policy not in {"nan", "error"}:
            raise ContractError("label missing_policy must be nan or error")
        target_offset = self.horizon if self.target_offset is None else self.target_offset
        if self.entry_offset < 0 or target_offset < self.entry_offset:
            raise ContractError("label offsets must be non-negative and in execution order")
        object.__setattr__(self, "horizon", int(self.horizon))
        object.__setattr__(self, "params", MappingProxyType(dict(self.params)))


class LabelGraph:
    def __init__(self) -> None:
        self._nodes: list[LabelNodeSpec] = []
        self._output_names: set[str] = set()

    @property
    def nodes(self) -> tuple[LabelNodeSpec, ...]:
        return tuple(self._nodes)

    def add_node(self, node: LabelNodeSpec) -> LabelRef:
        if node.node_id in {item.node_id for item in self._nodes}:
            raise ContractError(f"duplicate label node_id: {node.node_id}")
        if node.output.name in self._output_names:
            raise ContractError(f"duplicate label output: {node.output.name}")
        self._nodes.append(node)
        self._output_names.add(node.output.name)
        return node.output

    def add_forward_return(
        self,
        current_ref: BaseRef,
        target_ref: BaseRef | None = None,
        *,
        horizon: int,
        output_name: str | None = None,
        node_id: str | None = None,
        benchmark_ref: BaseRef | None = None,
        missing_policy: str = "nan",
        entry_offset: int = 0,
        target_offset: int | None = None,
        benchmark_target_ref: BaseRef | None = None,
    ) -> LabelRef:
        resolved_id = str(node_id or output_name or f"forward_return_{int(horizon)}")
        output = LabelRef(output_name or resolved_id, node_id=resolved_id)
        return self.add_node(
            LabelNodeSpec(
                node_id=resolved_id,
                operation_id="forward_return" if benchmark_ref is None else "excess_return",
                current_ref=current_ref,
                target_ref=target_ref or current_ref,
                horizon=horizon,
                output=output,
                benchmark_ref=benchmark_ref,
                missing_policy=missing_policy,
                entry_offset=entry_offset,
                target_offset=target_offset,
                benchmark_target_ref=benchmark_target_ref,
            )
        )


@dataclass(frozen=True, slots=True)
class CompiledLabelPlan:
    nodes: tuple[LabelNodeSpec, ...]
    graph_hash: str

    def execute(self, base_store: BaseColumnStore, *, row_space: object, calendar: TradingCalendar) -> LabelStore:
        if not base_store.sealed:
            raise ContractError("BaseColumnStore must be sealed before label execution")
        output = LabelStore(row_space)
        rows_by_offset = {0: np.arange(row_space.n_rows, dtype=np.int64)}

        def rows(offset: int) -> np.ndarray:
            if offset not in rows_by_offset:
                rows_by_offset[offset] = HorizonMap.build(row_space, calendar, offset).target_row_by_row
            return rows_by_offset[offset]

        for node in self.nodes:
            entry_rows = rows(node.entry_offset)
            target_rows = rows(node.horizon if node.target_offset is None else node.target_offset)
            result = np.full(row_space.n_rows, np.nan, dtype=float)
            has_quotes = (entry_rows >= 0) & (target_rows >= 0)
            if node.missing_policy == "error" and not bool(np.all(has_quotes)):
                raise ContractError(f"label {node.node_id} has terminal or missing target or entry rows")
            entry_index = np.where(has_quotes, entry_rows, 0)
            target_index = np.where(has_quotes, target_rows, 0)
            current = np.asarray(base_store.get(node.current_ref), dtype=float)[entry_index]
            target = np.asarray(base_store.get(node.target_ref), dtype=float)[target_index]
            valid = has_quotes & np.isfinite(current) & np.isfinite(target) & (current > 0) & (target > 0)
            if node.operation_id == "excess_return":
                if node.benchmark_ref is None:
                    raise ContractError("excess_return requires benchmark_ref")
                benchmark_values = np.asarray(base_store.get(node.benchmark_ref), dtype=float)[entry_index]
                benchmark_target = np.asarray(
                    base_store.get(node.benchmark_target_ref or node.benchmark_ref), dtype=float
                )[target_index]
                valid &= (
                    np.isfinite(benchmark_target)
                    & np.isfinite(benchmark_values)
                    & (benchmark_target > 0)
                    & (benchmark_values > 0)
                )
                with np.errstate(divide="ignore", invalid="ignore"):
                    result[valid] = (target[valid] / current[valid]) - (
                        benchmark_target[valid] / benchmark_values[valid]
                    )
            elif node.operation_id == "forward_return":
                with np.errstate(divide="ignore", invalid="ignore"):
                    result[valid] = target[valid] / current[valid] - 1.0
            else:
                raise ContractError(f"unsupported label operation: {node.operation_id}")
            output.register(node.output, result)
        return output.seal()  # type: ignore[return-value]


class LabelCompiler:
    def compile(self, graph: LabelGraph) -> CompiledLabelPlan:
        if not isinstance(graph, LabelGraph):
            raise TypeError("LabelCompiler.compile expects LabelGraph")
        nodes = tuple(graph.nodes)
        payload = [
            {
                "node_id": node.node_id,
                "operation_id": node.operation_id,
                "current": node.current_ref.name,
                "target": node.target_ref.name,
                "horizon": node.horizon,
                "entry_offset": node.entry_offset,
                "target_offset": node.target_offset,
                "output": node.output.name,
                "benchmark": node.benchmark_ref.name if node.benchmark_ref else "",
                "benchmark_target": node.benchmark_target_ref.name if node.benchmark_target_ref else "",
                "params": node.params,
            }
            for node in nodes
        ]
        return CompiledLabelPlan(nodes=nodes, graph_hash=stable_hash(payload))


__all__ = ["CompiledLabelPlan", "LabelCompiler", "LabelGraph", "LabelNodeSpec"]
