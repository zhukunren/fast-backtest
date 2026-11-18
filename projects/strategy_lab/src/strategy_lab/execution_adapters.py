"""Author-specific construction and cache ownership, behind explicit ports."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, NotRequired, Protocol, TypedDict

from .identity import canonical

if TYPE_CHECKING:
    from core.caching.source_node_cache import SourceNodeCache
    from strategies.api import LoadedStrategyDescriptor

    from .feature_cache import FeatureBank


class TaskCandidate(TypedDict):
    candidate_id: str
    parameters: dict[str, Any]
    task_id: NotRequired[str]


@dataclass(frozen=True)
class ExecutionCaches:
    features: FeatureBank | None = None
    nodes: SourceNodeCache | None = None


@dataclass(frozen=True)
class CompilationProbe:
    parameters: dict
    logic_id: str
    descriptor: LoadedStrategyDescriptor


class ProbeBudgetExceeded(ValueError):
    pass


class ExecutionAdapter(Protocol):
    kind: str
    metadata: dict
    spec: dict
    source_sha256: str
    path: Path
    module: ModuleType
    feature_reuse: bool
    count_unit: str
    formula_shape_id: Any
    scheduling_policy: str
    formula_shape_scope: str

    def build(
        self, candidate: TaskCandidate, *, features: FeatureBank | None, context_identity: str
    ) -> LoadedStrategyDescriptor: ...
    def create_caches(self, max_bytes: int) -> ExecutionCaches: ...
    def probe(self, index: int, seed: int = 0) -> CompilationProbe | None: ...
    def evidence(self, payload: dict) -> dict: ...


class BatchExecutionAdapter:
    kind = "batch"
    feature_reuse = True
    scheduling_policy = "stored-feature-groups-v1"
    formula_shape_scope = "syntax grouping only; not proof of economic or behavioral independence"

    def __init__(self, program):
        self.program = program
        self.path, self.source_sha256, self.module = program.path, program.source_sha256, program.module
        self.metadata, self.spec = program.metadata, program.spec
        self.count_unit, self.formula_shape_id = program.count_unit, program.formula_shape_id

    def create_caches(self, max_bytes):
        from .feature_cache import FeatureBank

        return ExecutionCaches(features=FeatureBank(max_bytes))

    def probe(self, index, seed=0):
        from strategies.api import LoadedStrategyDescriptor

        parameters = self.program.proposal(index, seed)
        if not self.program.accepts(parameters):
            return None
        descriptor = LoadedStrategyDescriptor.build(
            module_path=str(self.path), strategy=self.program.make_strategy(parameters), module=self.module
        )
        return CompilationProbe(parameters, self.program.logic_id(parameters), descriptor)

    def build(self, candidate, *, features, context_identity):
        from strategies.api import LoadedStrategyDescriptor

        payload = candidate["parameters"]
        if self.program.candidate_id(payload) != candidate["candidate_id"]:
            raise ValueError("candidate identity does not match its parameter payload")
        if not self.program.accepts(payload):
            raise ValueError("frozen candidate no longer satisfies parameter constraints")
        strategy = self.program.make_strategy(payload)
        strategy.bind_feature_bank(features, context_identity=context_identity)
        return LoadedStrategyDescriptor.build(module_path=str(self.path), strategy=strategy, module=self.module)

    def evidence(self, payload):
        return {
            "source_owner": self.source_sha256,
            "formula_shape_id": self.program.formula_shape_id,
            "logic_id": self.program.logic_id(payload),
            "count_unit": self.program.count_unit,
        }


class NativeExecutionAdapter:
    kind = "native"
    # Compilation reuse is deliberately separate from market feature reuse.
    feature_reuse = False
    scheduling_policy = "native-source-effective-parameters-v1"
    formula_shape_scope = (
        "frozen native source/program identity; sampled assembly identity is separate; not economic independence"
    )

    def __init__(self, program):
        self.program = program
        self.path, self.source_sha256, self.module = program.path, program.source_sha256, program.module
        self.metadata, self.spec = program.metadata, program.spec
        from .native_module import COUNT_UNIT

        self.count_unit, self.formula_shape_id = COUNT_UNIT, program.identity

    def create_caches(self, max_bytes):
        from core.caching.source_node_cache import SourceNodeCache

        return ExecutionCaches(
            nodes=SourceNodeCache(max_bytes, owner=self.program.owner, source_sha256=self.source_sha256)
            if max_bytes
            else None
        )

    def probe(self, index, seed=0):
        from .native_module import SelectionRejected

        selection = self.program.selection(index, seed)
        for trial, parameters in enumerate(self.program.parameter_options(selection, seed)):
            if trial >= 256:
                raise ProbeBudgetExceeded(
                    "native sample parameter budget exhausted; use generation/audit for complete validation"
                )
            try:
                result = self.program.compile(selection, parameters)
            except SelectionRejected:
                continue
            return CompilationProbe(
                {"selection": selection, "values": result["parameters"]}, result["assembly_id"], result["descriptor"]
            )
        return None

    def build(self, candidate, *, features, context_identity):
        payload = candidate["parameters"]
        if not isinstance(payload, dict) or set(payload) != {
            "selection",
            "values",
            "assembly_id",
            "contract_hash",
            "plan_hash",
        }:
            raise ValueError("native candidate requires selection, values and full compiled identity")
        compiled = self.program.compile(payload["selection"], payload["values"])
        for name in ("assembly_id", "contract_hash", "plan_hash"):
            if compiled[name] != payload[name]:
                raise ValueError(f"native candidate {name} differs on reconstruction")
        if compiled["candidate_id"] != candidate["candidate_id"] or canonical(compiled["parameters"]) != canonical(
            payload["values"]
        ):
            raise ValueError("native candidate identity/parameters differ on reconstruction")
        return compiled["descriptor"]

    def evidence(self, payload):
        from .native_module import COUNT_UNIT

        return {
            "source_owner": self.source_sha256,
            "formula_shape_id": self.program.identity,
            "logic_id": payload["assembly_id"],
            "assembly_id": payload["assembly_id"],
            "count_unit": COUNT_UNIT,
        }


def execution_adapter(program) -> ExecutionAdapter:
    from .native_module import NativeModuleProgram
    from .program import BatchProgram

    if isinstance(program, (BatchExecutionAdapter, NativeExecutionAdapter)):
        return program
    if isinstance(program, BatchProgram):
        return BatchExecutionAdapter(program)
    if isinstance(program, NativeModuleProgram):
        return NativeExecutionAdapter(program)
    raise TypeError("no candidate execution adapter for this authoring protocol")
