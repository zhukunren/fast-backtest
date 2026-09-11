"""Conservative, order-preserving feature execution blocks.

The first fusion pass deliberately handles only same-row arithmetic and
comparison chains.  Temporal kernels, cross-sectional work, extension
kernels, exported branch points, and multi-consumer nodes remain barriers.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from ..exceptions import ContractError
from ..features.graph import FeatureNodeSpec
from ..features.kernels import execute_standard_kernel
from ..stores import FeatureRef


FUSABLE_OPERATIONS = frozenset(
    {
        "identity",
        "add",
        "subtract",
        "multiply",
        "divide",
        "clip",
        "abs",
        "divide_safe",
        "add_scalar",
        "subtract_scalar",
        "subtract_from_scalar",
        "multiply_scalar",
        "divide_scalar",
        "greater_than_scalar",
        "cast_to_float",
    }
)


@dataclass(frozen=True, slots=True)
class FusionBlock:
    """A contiguous sequence evaluated by one feature execution block."""

    nodes: tuple[FeatureNodeSpec, ...]

    @property
    def fused(self) -> bool:
        return len(self.nodes) > 1

    @property
    def node_ids(self) -> tuple[str, ...]:
        return tuple(node.node_id for node in self.nodes)


def _has_alias(node: FeatureNodeSpec, aliases: Mapping[FeatureRef, FeatureRef]) -> bool:
    return any(
        alias == node.output or canonical == node.output
        for alias, canonical in aliases.items()
    )


def _eligible(node: FeatureNodeSpec) -> bool:
    return bool(
        node.custom_kernel is None
        and node.pure
        and node.deterministic
        and node.operation_id in FUSABLE_OPERATIONS
        and node.lookback == 0
        and node.warmup == 0
        and node.scope in {"stock", "row"}
        and node.row_space == "panel"
        and node.reduction == "none"
        and node.output_stage == "feature"
    )


def _can_append(
    previous: FeatureNodeSpec,
    current: FeatureNodeSpec,
    *,
    use_counts: Mapping[str, int],
    aliases: Mapping[FeatureRef, FeatureRef],
) -> bool:
    if not _eligible(current) or not _eligible(previous):
        return False
    if previous.export or int(use_counts.get(previous.output.name, 0)) != 1:
        return False
    if _has_alias(previous, aliases):
        return False
    if current.scope != previous.scope or current.row_space != previous.row_space:
        return False
    if current.output_stage != previous.output_stage:
        return False
    return current.inputs == (previous.output,)


def build_fusion_blocks(
    nodes: tuple[FeatureNodeSpec, ...],
    *,
    use_counts: Mapping[str, int],
    aliases: Mapping[FeatureRef, FeatureRef],
    enabled: bool = True,
) -> tuple[FusionBlock, ...]:
    """Partition nodes into conservative contiguous execution blocks."""

    if not enabled:
        return tuple(FusionBlock((node,)) for node in nodes)
    blocks: list[FusionBlock] = []
    index = 0
    while index < len(nodes):
        block = [nodes[index]]
        while index + len(block) < len(nodes):
            candidate = nodes[index + len(block)]
            if not _can_append(
                block[-1],
                candidate,
                use_counts=use_counts,
                aliases=aliases,
            ):
                break
            block.append(candidate)
        blocks.append(FusionBlock(tuple(block)))
        index += len(block)
    return tuple(blocks)


def execute_fused_block(
    block: FusionBlock,
    *,
    external_inputs: Mapping[object, np.ndarray],
    row_space: object,
) -> np.ndarray:
    """Evaluate one block in declaration order without storing intermediates.

    Each node still goes through the canonical standard kernel and its declared
    dtype cast.  This keeps NaN handling, divide behavior, and rounding at
    every node identical to the unfused executor while avoiding intermediate
    FeatureStore registration/copies.
    """

    previous_ref: FeatureRef | None = None
    previous_output: np.ndarray | None = None
    for node_index, node in enumerate(block.nodes):
        input_values: dict[str, np.ndarray] = {}
        for index, ref in enumerate(node.inputs):
            if node_index > 0 and ref == previous_ref:
                array = previous_output
            else:
                try:
                    array = external_inputs[ref]
                except KeyError as exc:
                    raise ContractError(
                        f"fused base input was not supplied: {ref}"
                    ) from exc
            input_values[
                ref.name if ref.name not in input_values else f"input_{index}"
            ] = array
        result = execute_standard_kernel(
            node.operation_id,
            input_values,
            params=node.params,
            row_space=row_space,
        )
        output = np.asarray(result, dtype=node.output_dtype)
        if output.ndim != 1 or len(output) != int(row_space.n_rows):
            raise ContractError(
                f"fused feature node {node.node_id} returned an unaligned array"
            )
        previous_ref = node.output
        previous_output = output
    if previous_output is None:
        raise ContractError("fused feature block must contain at least one node")
    return previous_output


__all__ = [
    "FUSABLE_OPERATIONS",
    "FusionBlock",
    "build_fusion_blocks",
    "execute_fused_block",
]
