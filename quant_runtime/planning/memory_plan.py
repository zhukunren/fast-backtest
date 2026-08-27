"""Static lifetime information for compiled feature outputs."""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from ..features.graph import FeatureNodeSpec


@dataclass(frozen=True, slots=True)
class MemoryPlan:
    """Reference counts and last consumer positions for one feature graph."""

    use_counts: Mapping[str, int]
    release_after_node: Mapping[str, int]

    @classmethod
    def from_nodes(cls, nodes: tuple[FeatureNodeSpec, ...]) -> "MemoryPlan":
        positions = {node.node_id: index for index, node in enumerate(nodes)}
        use_counts: dict[str, int] = {node.output.name: 0 for node in nodes}
        last_use: dict[str, int] = {node.output.name: -1 for node in nodes}
        for index, node in enumerate(nodes):
            for ref in node.inputs:
                node_id = getattr(ref, "node_id", None)
                if node_id in positions:
                    use_counts[ref.name] = use_counts.get(ref.name, 0) + 1
                    last_use[ref.name] = max(last_use.get(ref.name, -1), index)
        release = {
            name: last_use[name]
            for name in sorted(last_use, key=str.casefold)
            if use_counts.get(name, 0) > 0
        }
        return cls(MappingProxyType(use_counts), MappingProxyType(release))


__all__ = ["MemoryPlan"]
