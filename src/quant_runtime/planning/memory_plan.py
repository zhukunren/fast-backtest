"""Static lifetime information for compiled feature outputs."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Iterable, Mapping

import numpy as np

from ..features.graph import FeatureNodeSpec
from ..stores import FeatureRef


@dataclass(frozen=True, slots=True)
class MemoryPlan:
    """Reference counts and last consumer positions for one feature graph.

    ``release_after_node`` contains only buffers that are safe to remove from
    the execution store.  Exported values and values needed to materialize an
    alias remain live until the plan completes.  ``live_buffer_counts`` is a
    deterministic diagnostic projection of the same schedule; execution
    records the measured values on the returned :class:`FeatureStore`.
    """

    use_counts: Mapping[str, int]
    release_after_node: Mapping[str, int]
    retained_outputs: tuple[str, ...] = ()
    live_buffer_counts: tuple[int, ...] = ()

    def peak_workspace_bytes_per_row(self, nodes: tuple[FeatureNodeSpec, ...]) -> int | None:
        """Estimate live fixed-width output and scratch bytes for serial graph waves."""
        widths: list[int] = []
        releases = [0] * len(nodes)
        for node in nodes:
            if node.custom_kernel is not None:
                return None
            try:
                dtype = np.dtype(node.output_dtype)
            except TypeError:
                return None
            if dtype.hasobject or dtype.itemsize == 0:
                return None
            widths.append(dtype.itemsize)
            release = self.release_after_node.get(node.output.name)
            if release is not None and 0 <= release < len(nodes):
                releases[release] += dtype.itemsize

        live = peak = 0
        for node, width, released in zip(nodes, widths, releases, strict=True):
            live += width
            peak = max(peak, live + max(0, int(node.scratch_bytes_per_row)))
            live -= released
        return peak

    @classmethod
    def from_nodes(
        cls,
        nodes: tuple[FeatureNodeSpec, ...],
        *,
        aliases: Mapping[FeatureRef, FeatureRef] | None = None,
        retained_outputs: Iterable[str] = (),
        external_consumers: Mapping[str, int] | None = None,
    ) -> "MemoryPlan":
        positions = {node.node_id: index for index, node in enumerate(nodes)}
        output_positions = {node.output.name: index for index, node in enumerate(nodes)}
        output_names = {node.output.name for node in nodes}
        use_counts: dict[str, int] = {name: 0 for name in sorted(output_names, key=str.casefold)}
        last_use: dict[str, int] = {node.output.name: index for index, node in enumerate(nodes)}

        alias_by_name: dict[str, str] = {}
        for alias, canonical in (aliases or {}).items():
            alias_by_name[str(alias.name)] = str(canonical.name)

        def canonical_name(name: str) -> str:
            current = str(name)
            seen: set[str] = set()
            while current in alias_by_name and current not in seen:
                seen.add(current)
                current = alias_by_name[current]
            return current

        retained = {canonical_name(str(name).strip()) for name in retained_outputs if str(name).strip()}
        # An alias is a public graph output in the current authoring contract.
        # Keep its canonical array until aliases are registered on the result
        # store, even when the first CSE occurrence was marked internal.
        retained.update(canonical_name(name) for name in alias_by_name)
        retained.update(node.output.name for node in nodes if bool(node.export))

        for index, node in enumerate(nodes):
            for ref in node.inputs:
                node_id = getattr(ref, "node_id", None)
                if node_id in positions:
                    name = canonical_name(ref.name)
                    use_counts[name] = use_counts.get(name, 0) + 1
                    last_use[name] = max(last_use.get(name, -1), index)

        # These consumers are supplied by a later stage when a plan has a
        # declared market/signal/selection or validation boundary.  A
        # consumer at or beyond the end of the feature plan makes the value a
        # retained output for this execution.
        for raw_name, raw_position in (external_consumers or {}).items():
            name = canonical_name(str(raw_name))
            if name not in output_names:
                continue
            position = int(raw_position)
            use_counts[name] = use_counts.get(name, 0) + 1
            last_use[name] = max(last_use.get(name, -1), position)
            if position >= len(nodes):
                retained.add(name)

        # Alias materialization happens after the node loop.  Count each
        # declared alias as a consumer so the static plan reflects that
        # ownership even though the retained set prevents early release.
        for alias_name, canonical in alias_by_name.items():
            name = canonical_name(canonical)
            if name in output_names:
                use_counts[name] = use_counts.get(name, 0) + 1
                last_use[name] = max(last_use.get(name, -1), len(nodes))

        release = {
            name: max(last_use[name], output_positions.get(name, -1))
            for name in sorted(output_names, key=str.casefold)
            if name not in retained
        }
        retained_tuple = tuple(sorted(retained & output_names, key=str.casefold))

        live: set[str] = set()
        live_counts: list[int] = []
        releases_by_position: dict[int, set[str]] = {}
        for name, position in release.items():
            releases_by_position.setdefault(int(position), set()).add(name)
        for index, node in enumerate(nodes):
            live.add(node.output.name)
            live.difference_update(releases_by_position.get(index, set()))
            live_counts.append(len(live))

        return cls(
            MappingProxyType(use_counts),
            MappingProxyType(release),
            retained_outputs=retained_tuple,
            live_buffer_counts=tuple(live_counts),
        )


__all__ = ["MemoryPlan"]
