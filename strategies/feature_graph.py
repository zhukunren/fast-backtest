"""Node-level feature graph contracts for composite panel strategies."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import hashlib
import inspect

from core.exceptions import StrategyError


def kernel_implementation_hash(kernel: object | None) -> str:
    """Return a stable source identity for a declared graph/kernel object."""
    if kernel is None:
        return ""
    declared = str(getattr(kernel, "source_hash", "") or "").strip()
    if declared:
        return declared
    execute = getattr(kernel, "execute", None)
    target = execute if callable(execute) else kernel
    if not callable(target):
        return ""
    try:
        source = inspect.getsource(target)
    except (OSError, TypeError):
        code = getattr(target, "__code__", None)
        source = repr(code) if code is not None else repr(target)
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class FeatureNodeSpec:
    """One causal feature node in a strategy-owned execution graph."""

    node_id: str
    output_names: tuple[str, ...]
    kernel: object
    input_names: tuple[str, ...] = ()
    scope: str = "stock"
    lookback: int = 0
    warmup: int = 0
    halo: int = 0
    output_dtype: str = "float64"
    deterministic: bool = True
    parallel_safe: bool = False
    backend: str = "python"
    scratch_bytes_per_row: int = 0
    source_hash: str = ""

    def __post_init__(self) -> None:
        node_id = str(self.node_id or "").strip()
        outputs = tuple(str(name).strip() for name in self.output_names if str(name).strip())
        inputs = tuple(str(name).strip() for name in self.input_names if str(name).strip())
        scope = str(self.scope or "").strip().casefold()
        if not node_id or not outputs:
            raise StrategyError("feature node_id and output_names are required")
        if scope not in {"stock", "date", "date_group", "row"}:
            raise StrategyError(f"unsupported feature node scope: {scope!r}")
        if len(set(outputs)) != len(outputs):
            raise StrategyError(f"feature node {node_id} has duplicate output names")
        execute = getattr(self.kernel, "execute", None)
        if not callable(self.kernel) and not callable(execute):
            raise StrategyError(f"feature node {node_id} kernel must be callable")
        backend = str(self.backend or "python").strip().casefold()
        if backend not in {"python", "vectorized", "numpy", "numba", "native"}:
            raise StrategyError(f"feature node {node_id} has unsupported backend: {backend!r}")
        if bool(self.parallel_safe) and backend == "python":
            raise StrategyError(
                f"feature node {node_id} parallel_safe requires a non-Python backend"
            )
        for name, value in (
            ("lookback", self.lookback),
            ("warmup", self.warmup),
            ("halo", self.halo),
            ("scratch_bytes_per_row", self.scratch_bytes_per_row),
        ):
            if int(value) < 0:
                raise StrategyError(f"feature node {node_id} {name} must be non-negative")
        object.__setattr__(self, "node_id", node_id)
        object.__setattr__(self, "output_names", outputs)
        object.__setattr__(self, "input_names", inputs)
        object.__setattr__(self, "scope", scope)
        object.__setattr__(self, "lookback", int(self.lookback))
        object.__setattr__(self, "warmup", int(self.warmup))
        object.__setattr__(self, "halo", int(self.halo))
        object.__setattr__(self, "output_dtype", str(self.output_dtype or "float64"))
        object.__setattr__(self, "backend", backend)
        object.__setattr__(self, "scratch_bytes_per_row", int(self.scratch_bytes_per_row))
        object.__setattr__(
            self,
            "source_hash",
            str(self.source_hash or "").strip() or kernel_implementation_hash(self.kernel),
        )

    @property
    def implementation_hash(self) -> str:
        return self.source_hash or kernel_implementation_hash(self.kernel)

    def to_dict(self) -> dict[str, object]:
        return {
            "node_id": self.node_id,
            "inputs": list(self.input_names),
            "outputs": list(self.output_names),
            "scope": self.scope,
            "lookback": self.lookback,
            "warmup": self.warmup,
            "halo": self.halo,
            "output_dtype": self.output_dtype,
            "deterministic": bool(self.deterministic),
            "parallel_safe": bool(self.parallel_safe),
            "backend": self.backend,
            "scratch_bytes_per_row": self.scratch_bytes_per_row,
            "implementation_hash": self.implementation_hash,
        }


class FeatureGraph:
    """Mutable authoring graph that becomes immutable inside StrategyPlan."""

    def __init__(self, nodes: Iterable[FeatureNodeSpec] = ()) -> None:
        self._nodes: list[FeatureNodeSpec] = []
        self._outputs: set[str] = set()
        self._sealed = False
        for node in nodes:
            self.add_node(node)

    @property
    def nodes(self) -> tuple[FeatureNodeSpec, ...]:
        return tuple(self._nodes)

    def add_node(self, node: FeatureNodeSpec) -> FeatureNodeSpec:
        if self._sealed:
            raise StrategyError("feature graph is sealed")
        if not isinstance(node, FeatureNodeSpec):
            raise StrategyError("FeatureGraph accepts FeatureNodeSpec nodes")
        if node.node_id in {item.node_id for item in self._nodes}:
            raise StrategyError(f"duplicate feature node_id: {node.node_id}")
        overlap = self._outputs.intersection(node.output_names)
        if overlap:
            raise StrategyError(f"duplicate feature outputs: {sorted(overlap, key=str.casefold)}")
        self._nodes.append(node)
        self._outputs.update(node.output_names)
        return node

    def freeze(self) -> "FeatureGraph":
        self.topological_nodes()
        self._sealed = True
        return self

    def add(
        self,
        *,
        node_id: str,
        outputs: Iterable[str],
        kernel: object,
        inputs: Iterable[str] = (),
        scope: str = "stock",
        lookback: int = 0,
        warmup: int = 0,
        halo: int = 0,
        output_dtype: str = "float64",
        deterministic: bool = True,
        parallel_safe: bool = False,
        backend: str = "python",
        scratch_bytes_per_row: int = 0,
        source_hash: str = "",
    ) -> FeatureNodeSpec:
        node = FeatureNodeSpec(
            node_id=node_id,
            output_names=tuple(outputs),
            kernel=kernel,
            input_names=tuple(inputs),
            scope=scope,
            lookback=lookback,
            warmup=warmup,
            halo=halo,
            output_dtype=output_dtype,
            deterministic=deterministic,
            parallel_safe=parallel_safe,
            backend=backend,
            scratch_bytes_per_row=scratch_bytes_per_row,
            source_hash=source_hash,
        )
        return self.add_node(node)

    def topological_nodes(self) -> tuple[FeatureNodeSpec, ...]:
        by_output = {
            output: node
            for node in self._nodes
            for output in node.output_names
        }
        dependencies = {
            node.node_id: {
                by_output[name].node_id
                for name in node.input_names
                if name in by_output
            }
            for node in self._nodes
        }
        dependents = {node.node_id: set() for node in self._nodes}
        for node_id, node_dependencies in dependencies.items():
            for dependency in node_dependencies:
                dependents[dependency].add(node_id)
        ready = sorted(
            (node_id for node_id, node_dependencies in dependencies.items() if not node_dependencies),
            key=str.casefold,
        )
        by_id = {node.node_id: node for node in self._nodes}
        ordered: list[FeatureNodeSpec] = []
        while ready:
            node_id = ready.pop(0)
            ordered.append(by_id[node_id])
            for dependent in sorted(dependents[node_id], key=str.casefold):
                dependencies[dependent].discard(node_id)
                if not dependencies[dependent] and dependent not in ready:
                    ready.append(dependent)
                    ready.sort(key=str.casefold)
        if len(ordered) != len(self._nodes):
            raise StrategyError("feature graph contains a dependency cycle")
        return tuple(ordered)

    @property
    def graph_hash(self) -> str:
        payload = tuple(node.to_dict() for node in self.topological_nodes())
        return hashlib.sha256(repr(payload).encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, object]:
        return {
            "graph_hash": self.graph_hash,
            "nodes": [node.to_dict() for node in self.topological_nodes()],
        }


__all__ = ["FeatureGraph", "FeatureNodeSpec", "kernel_implementation_hash"]
