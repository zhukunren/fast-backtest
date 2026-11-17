"""Compile and execute the single cross-section stage through FeatureGraph."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from core.exceptions import DataValidationError
from core.panel_native import ColumnStore, PricePanel
from core.research_identity import stable_hash
from quant_runtime.features.graph import FeatureGraph, FeatureNodeSpec
from quant_runtime.planning.compiler import FeatureCompiler
from quant_runtime.row_space import RowSpace
from quant_runtime.stores import BaseColumnStore, BaseRef, FeatureRef

from .cross_section_contract import CrossSectionSpec, parse_cross_section_specs
from .cross_section_ops import calculate_cross_section

_KERNEL_SOURCE = hashlib.sha256(
    b"".join(
        Path(__file__).with_name(name).read_bytes()
        for name in ("cross_section_ops.py", "cross_section_policy.py", "cross_section_contract.py")
    )
).hexdigest()


@dataclass(frozen=True, slots=True)
class CrossSectionKernel:
    kernel_id: str
    inputs: tuple
    output_names: tuple[str, ...]
    spec: CrossSectionSpec
    source_hash: str = _KERNEL_SOURCE
    scope: str = "date"
    deterministic: bool = True
    parallel_safe: bool = True
    partition_output_dtype: str = "float64"
    halo: int = 0

    def execute_batch(self, values: Mapping[str, np.ndarray], row_space: object) -> Mapping[str, np.ndarray]:
        return calculate_cross_section(self.spec, values, row_space)


def build_cross_section_plan(specs: Sequence[CrossSectionSpec | Mapping]):
    parsed = parse_cross_section_specs(specs)
    if not parsed:
        return None
    return _compile_cross_section_plan(_KERNEL_SOURCE, parsed)


@lru_cache(maxsize=128)
def _compile_cross_section_plan(source_hash: str, parsed: tuple[CrossSectionSpec, ...]):
    # Only immutable IR is shared. Every execution creates its own stores,
    # diagnostics and arrays; no feature or account result is cached here.
    graph = FeatureGraph()
    refs = {
        name: FeatureRef(name, node_id=f"cross_section:{index}:{name}", dtype="float64")
        for index, spec in enumerate(parsed)
        for name in spec.output_names
    }
    for index, spec in enumerate(parsed):
        inputs = tuple(refs.get(name, BaseRef(name)) for name in spec.input_names)
        kernel = CrossSectionKernel(f"cross_section:{index}", inputs, spec.output_names, spec, source_hash=source_hash)
        for name in spec.output_names:
            graph.add_node(
                FeatureNodeSpec(
                    node_id=refs[name].node_id,
                    operation_id=f"extension:cross_section:{spec.method}",
                    inputs=inputs,
                    output=refs[name],
                    params={"spec": spec.to_dict()},
                    scope="date",
                    output_dtype="float64",
                    custom_kernel=kernel,
                    row_space="panel",
                    deterministic=True,
                    pure=True,
                    output_stage="market",
                    scratch_bytes_per_row=8 * (len(inputs) + len(spec.output_names) + 6),
                )
            )
    return FeatureCompiler().compile(graph.freeze())


def apply_cross_section(
    panel: PricePanel,
    store: ColumnStore,
    specs: Sequence[CrossSectionSpec | Mapping],
    *,
    plan=None,
    parallel_executor=None,
    parallel_workers: int = 1,
    node_cache=None,
    node_cache_identity=None,
) -> dict:
    parsed = parse_cross_section_specs(specs)
    if not parsed:
        return {"enabled": False, "operations": []}
    compiled = build_cross_section_plan(parsed) if plan is None else plan
    raw = {ref.name: ref for node in compiled.nodes for ref in node.inputs if isinstance(ref, BaseRef)}
    available = {**panel.columns, **store.columns}
    missing = sorted(set(raw) - set(available), key=str.casefold)
    if missing:
        raise DataValidationError(f"cross-section inputs are missing: {missing}")
    outputs = tuple(name for spec in parsed for name in spec.output_names)
    conflicts = sorted(set(outputs) & set(available), key=str.casefold)
    if conflicts:
        raise DataValidationError(f"cross-section outputs overwrite existing columns: {conflicts}")
    base = BaseColumnStore.borrowed(RowSpace.from_panel(panel), ((ref, available[name]) for name, ref in raw.items()))
    result = compiled.execute(
        base,
        requested_outputs=outputs,
        parallel_executor=parallel_executor,
        parallel_workers=parallel_workers,
        node_cache=node_cache,
        node_cache_identity=node_cache_identity,
    )
    refs = {node.output.name: node.output for node in compiled.nodes}
    refs.update({ref.name: ref for ref in compiled.aliases})
    for name in outputs:
        store._register_runtime_output(name, result.get(refs[name]), owner="cross_section")
    return {
        "enabled": True,
        "output_columns": outputs,
        "operations": [spec.to_dict() for spec in parsed],
        "contract_hash": stable_hash([spec.to_dict() for spec in parsed]),
        "execution": dict(result.execution_diagnostics),
    }


__all__ = ["apply_cross_section", "build_cross_section_plan"]
