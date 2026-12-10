"""Stable typing contracts for strategy authors and runtime consumers."""

from __future__ import annotations

import hashlib
import inspect
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib import import_module
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

import numpy as np
import pandas as pd

from core.exceptions import StrategyError
from core.numerics.array_ops import reuse_rolling_windows
from core.panel.contracts import FeatureBatch, SignalBatch
from core.panel_native import PanelView
from core.research_identity import stable_hash

from .plan_contracts import (
    PLAN_SCHEMA_VERSION,
    SHARED_PLAN_SCHEMA_VERSION,
    PlanOutputBoundaries,
    SharedStrategyPlan,
    _plan_callable_hash,
    _plan_owner,
    _serialize_contract,
)


def _shared_runtime_type(module_name: str, attribute: str) -> Any:
    """Load a quant-runtime type without creating a static owner edge."""

    return getattr(import_module(module_name), attribute)


ParamRef: Any
SharedArrayBatchKernel: Any
SharedArrayPanelView: Any
SharedBaseRef: Any
SharedFeatureCompiler: Any
SharedFeatureGraph: Any
SharedFeatureNodeSpec: Any
SharedFeatureRef: Any

if TYPE_CHECKING:
    from .portfolio import TargetWeightContext


SingleSignalFunction = Callable[[pd.DataFrame], pd.DataFrame]
PanelFeatureFunction = Callable[["PanelView"], "FeatureBatch"]
PanelSignalFunction = Callable[["PanelView"], "SignalBatch"]
TimingSignalFunction = Callable[[pd.DataFrame], pd.Series]
IndexTimingFunction = Callable[[str], pd.DataFrame]
BoardTimingFunction = Callable[[str], pd.DataFrame]
ResetFunction = Callable[[], None]
TargetWeightFunction = Callable[["TargetWeightContext"], Mapping[str, float] | None]


def _plan_kernel_hash(kernel: object | None) -> str:
    """Return an implementation identity for a custom feature kernel."""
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


def _plan_required_callable(strategy: object, name: str, *, mode: str) -> Any:
    function = getattr(strategy, name, None)
    if not callable(function):
        raise StrategyError(f"strategy plan mode={mode!r} requires callable hook {name!r}")
    return function


@runtime_checkable
class StockFeatureKernel(Protocol):
    """Explicit pure stock-local feature backend eligible for parallel execution."""

    kernel_id: str
    scope: str
    deterministic: bool
    parallel_safe: bool

    def execute(self, panel: PanelView) -> FeatureBatch: ...


@runtime_checkable
class SignalKernel(Protocol):
    """Explicit pure signal kernel that can run over a complete panel view."""

    kernel_id: str
    scope: str
    deterministic: bool
    parallel_safe: bool

    def execute(self, panel: PanelView) -> SignalBatch: ...


@dataclass(frozen=True, slots=True)
class StrategyPlan:
    """Immutable strategy-owned plan consumed by every V1 runtime stage."""

    owner: str
    execution_mode: str
    feature_stage: Any | None
    signal_stage: Any | None
    single_stage: Any | None
    target_weight_stage: Any | None
    feature_kernel: StockFeatureKernel | None
    hooks: tuple[str, ...]
    contract_hash: str
    plan_hash: str
    shared_plan: SharedStrategyPlan
    feature_scope: str = "stock"
    signal_kernel: SignalKernel | None = None

    @property
    def uses_target_weights(self) -> bool:
        return self.mode_contract.get("kind") == "target_weight_program"

    @property
    def parallel_feature_safe(self) -> bool:
        """Whether the plan contains an explicitly pure stock kernel."""
        kernel = self.feature_kernel
        return bool(
            kernel is not None
            and str(getattr(kernel, "scope", "")).strip().casefold() == "stock"
            and bool(getattr(kernel, "deterministic", False))
            and bool(getattr(kernel, "parallel_safe", False))
        )

    @property
    def stock_partition_safe(self) -> bool:
        """Whether the feature stage may be evaluated on complete stock ranges."""
        return bool(self.feature_plan is None and self.feature_scope == "stock" and self.parallel_feature_safe)

    def __post_init__(self) -> None:
        owner = _plan_owner(self.owner)
        mode = str(self.execution_mode or "").strip().casefold()
        if mode not in {"panel", "single", "fixed_rebalance"}:
            raise StrategyError(f"strategy plan has unsupported execution mode: {mode!r}")
        scope = str(self.feature_scope or "stock").strip().casefold()
        if scope not in {"stock", "cross_section"}:
            raise StrategyError(f"strategy plan has unsupported feature scope: {scope!r}")
        object.__setattr__(self, "owner", owner)
        object.__setattr__(self, "execution_mode", mode)
        object.__setattr__(self, "feature_scope", scope)
        object.__setattr__(self, "hooks", tuple(sorted(set(self.hooks), key=str.casefold)))
        object.__setattr__(self, "contract_hash", str(self.contract_hash or "").strip())
        object.__setattr__(self, "plan_hash", str(self.plan_hash or "").strip())
        if not self.plan_hash:
            raise StrategyError("strategy plan hash is required")
        if not isinstance(self.shared_plan, SharedStrategyPlan):
            raise StrategyError("strategy plan requires a compiled SharedStrategyPlan")
        if self.shared_plan.execution_mode != mode:
            raise StrategyError("shared strategy plan mode does not match StrategyPlan")

    @property
    def feature_plan(self) -> Any | None:
        return self.shared_plan.feature_plan

    @property
    def output_boundaries(self) -> PlanOutputBoundaries:
        return self.shared_plan.output_boundaries

    @property
    def parameter_dependencies(self) -> Mapping[str, tuple[str, ...]]:
        return self.shared_plan.parameter_dependencies

    @property
    def mode_contract(self) -> Mapping[str, Any]:
        """Typed execution contract for the named non-panel modes."""

        return self.shared_plan.mode_contract

    @property
    def outputs(self) -> PlanOutputBoundaries:
        return self.output_boundaries

    @classmethod
    def compile(
        cls,
        *,
        module_path: str,
        strategy: object,
        execution_mode: str,
        contract_hash: str = "",
        hooks: tuple[str, ...] = (),
        feature_kernel: StockFeatureKernel | None = None,
        feature_scope: str = "stock",
        feature_graph: Any | None = None,
        signal_kernel: SignalKernel | None = None,
        shared_plan: SharedStrategyPlan | None = None,
        parameters: Mapping[str, Any] | None = None,
    ) -> "StrategyPlan":
        mode = str(execution_mode or "").strip().casefold()
        normalized_scope = str(feature_scope or "stock").strip().casefold()
        if normalized_scope not in {"stock", "cross_section"}:
            raise StrategyError(f"unsupported strategy feature scope: {normalized_scope!r}")
        feature_stage = None
        signal_stage = None
        single_stage = None
        target_weight_stage = None
        from .target_weights import construction_for_strategy

        construction = construction_for_strategy(strategy)
        if mode == "panel":
            feature_stage = _plan_required_callable(strategy, "compute_features", mode=mode)
            if construction.mode == "target_weight":
                from .portfolio_allocation import resolve_target_weight_provider

                if (
                    any(callable(getattr(strategy, name, None)) for name in ("compute_signals", "build_single_signals"))
                    or signal_kernel is not None
                ):
                    raise StrategyError("target_weight cannot also declare signal hooks or SIGNAL_KERNEL")
                target_weight_stage = resolve_target_weight_provider(strategy, construction)
            else:
                signal_stage = _plan_required_callable(strategy, "compute_signals", mode=mode)
        elif mode == "single":
            single_stage = _plan_required_callable(strategy, "build_single_signals", mode=mode)
        elif mode == "fixed_rebalance":
            target_weight = getattr(strategy, "build_target_weights", None)
            if callable(target_weight):
                target_weight_stage = target_weight
        else:
            raise StrategyError(f"strategy plan has unsupported execution mode: {mode!r}")
        if construction.mode == "target_weight" and mode != "panel":
            raise StrategyError("target_weight requires execution_mode=panel")

        if feature_kernel is not None:
            if not isinstance(feature_kernel, StockFeatureKernel):
                raise StrategyError("strategy FEATURE_KERNEL must implement StockFeatureKernel")
            if not str(getattr(feature_kernel, "kernel_id", "") or "").strip():
                raise StrategyError("strategy FEATURE_KERNEL must declare a non-empty kernel_id")
            if str(getattr(feature_kernel, "scope", "")).strip().casefold() != "stock":
                raise StrategyError("strategy FEATURE_KERNEL must declare scope='stock'")
            if not bool(getattr(feature_kernel, "deterministic", False)):
                raise StrategyError("strategy FEATURE_KERNEL must declare deterministic=True")
            if not bool(getattr(feature_kernel, "parallel_safe", False)):
                raise StrategyError("strategy FEATURE_KERNEL must declare parallel_safe=True")
        if shared_plan is None:
            from .plan_lowering import lower_strategy_plan

            shared_plan = lower_strategy_plan(
                module_path=str(module_path),
                strategy=strategy,
                execution_mode=mode,
                feature_graph=feature_graph,
                parameters=parameters,
                compile_panel_hook=feature_kernel is None,
            )
        if shared_plan.execution_mode != mode:
            raise StrategyError("shared strategy plan mode does not match requested execution mode")
        if construction.mode == "target_weight" and (
            shared_plan.output_boundaries.raw_signal
            or shared_plan.output_boundaries.selection != ("target_weights",)
            or shared_plan.mode_contract.get("kind") != "target_weight_program"
        ):
            raise StrategyError("target_weight plan must own targets without raw signal outputs")
        if construction.mode == "target_weight":
            from .plan_lowering import _mode_contract

            expected_contract = _mode_contract(strategy, execution_mode=mode)
            if _serialize_contract(shared_plan.mode_contract) != expected_contract:
                raise StrategyError("target_weight shared plan mode_contract does not match strategy declaration")
        if signal_kernel is not None:
            if not isinstance(signal_kernel, SignalKernel):
                raise StrategyError("strategy SIGNAL_KERNEL must implement SignalKernel")
            if not str(getattr(signal_kernel, "kernel_id", "") or "").strip():
                raise StrategyError("strategy SIGNAL_KERNEL must declare a non-empty kernel_id")
            if str(getattr(signal_kernel, "scope", "")).strip().casefold() not in {"row", "date"}:
                raise StrategyError("strategy SIGNAL_KERNEL scope must be 'row' or 'date'")
            if not bool(getattr(signal_kernel, "deterministic", False)):
                raise StrategyError("strategy SIGNAL_KERNEL must declare deterministic=True")
            if not bool(getattr(signal_kernel, "parallel_safe", False)):
                raise StrategyError("strategy SIGNAL_KERNEL must declare parallel_safe=True")

        callable_hashes = {
            name: _plan_callable_hash(getattr(strategy, name, None))
            for name in ("compute_features", "compute_signals", "build_single_signals", "build_target_weights")
            if callable(getattr(strategy, name, None))
        }
        identity = {
            "identity_encoding": "canonical-json-v2",
            "schema_version": PLAN_SCHEMA_VERSION,
            "module_path": str(module_path),
            "execution_mode": mode,
            "feature_scope": normalized_scope,
            "shared_plan": shared_plan.to_dict(),
            "feature_graph": feature_graph.to_dict() if feature_graph is not None else None,
            "signal_kernel": {
                "kernel_id": str(getattr(signal_kernel, "kernel_id", "")),
                "scope": str(getattr(signal_kernel, "scope", "")),
                "deterministic": bool(getattr(signal_kernel, "deterministic", False)),
                "parallel_safe": bool(getattr(signal_kernel, "parallel_safe", False)),
                "implementation_hash": _plan_kernel_hash(signal_kernel),
            }
            if signal_kernel is not None
            else None,
            "contract_hash": str(contract_hash or ""),
            "hooks": list(sorted(set(hooks), key=str.casefold)),
            "callable_hashes": callable_hashes,
            "feature_kernel": {
                "kernel_id": str(getattr(feature_kernel, "kernel_id", "")),
                "scope": str(getattr(feature_kernel, "scope", "")),
                "deterministic": bool(getattr(feature_kernel, "deterministic", False)),
                "parallel_safe": bool(getattr(feature_kernel, "parallel_safe", False)),
                "implementation_hash": _plan_kernel_hash(feature_kernel),
            }
            if feature_kernel is not None
            else None,
        }
        plan_hash = stable_hash(identity)
        return cls(
            owner=str(module_path),
            execution_mode=mode,
            feature_stage=feature_stage,
            signal_stage=signal_stage,
            single_stage=single_stage,
            target_weight_stage=target_weight_stage,
            feature_kernel=feature_kernel,
            hooks=hooks,
            contract_hash=contract_hash,
            plan_hash=plan_hash,
            feature_scope=normalized_scope,
            signal_kernel=signal_kernel,
            shared_plan=shared_plan,
        )

    @reuse_rolling_windows()
    def execute_features(self, panel: PanelView) -> FeatureBatch:
        if self.execution_mode != "panel" or self.feature_stage is None:
            raise StrategyError(f"strategy plan owner={self.owner} does not provide panel features")
        if not isinstance(panel, PanelView):
            raise StrategyError("strategy plan feature stage requires PanelView")
        if self.feature_kernel is not None and panel.row_count:
            stock_ids = np.asarray(panel.stock_id_by_row)
            if np.unique(stock_ids).size != 1:
                raise StrategyError("stock feature kernel must receive exactly one complete stock history")
        result = self.feature_kernel.execute(panel) if self.feature_kernel is not None else self.feature_stage(panel)
        if not isinstance(result, FeatureBatch):
            raise StrategyError(
                f"strategy plan owner={self.owner} feature stage must return FeatureBatch; got {type(result).__name__}"
            )
        return result

    @reuse_rolling_windows()
    def execute_signals(self, panel: PanelView) -> SignalBatch:
        if self.execution_mode != "panel" or self.signal_stage is None:
            raise StrategyError(f"strategy plan owner={self.owner} does not provide panel signals")
        if not isinstance(panel, PanelView):
            raise StrategyError("strategy plan signal stage requires PanelView")
        result = self.signal_stage(panel)
        if not isinstance(result, SignalBatch):
            raise StrategyError(
                f"strategy plan owner={self.owner} signal stage must return SignalBatch; got {type(result).__name__}"
            )
        return result

    def execute_target_weights(self, context: TargetWeightContext) -> Mapping[str, float] | None:
        if not self.uses_target_weights or self.target_weight_stage is None:
            raise StrategyError(f"strategy plan owner={self.owner} does not provide dynamic target weights")
        from .portfolio import TargetWeightContext

        if not isinstance(context, TargetWeightContext):
            raise StrategyError("target weight stage requires TargetWeightContext")
        result = self.target_weight_stage(context)
        if result is not None and not isinstance(result, Mapping):
            raise StrategyError("build_target_weights must return a mapping or None")
        return result

    def execute_single(self, frame: Any) -> Any:
        if self.execution_mode != "single" or self.single_stage is None:
            raise StrategyError(f"strategy plan owner={self.owner} does not provide single signals")
        return self.single_stage(frame)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": PLAN_SCHEMA_VERSION,
            "owner": self.owner,
            "execution_mode": self.execution_mode,
            "hooks": list(self.hooks),
            "contract_hash": self.contract_hash,
            "plan_hash": self.plan_hash,
            "parallel_feature_safe": self.parallel_feature_safe,
            "stock_partition_safe": self.stock_partition_safe,
            "feature_scope": self.feature_scope,
            "shared_plan": self.shared_plan.to_dict(),
            "output_boundaries": self.output_boundaries.to_dict(),
            "parameter_dependencies": {node_id: list(names) for node_id, names in self.parameter_dependencies.items()},
            "mode_contract": _serialize_contract(self.mode_contract),
            "signal_kernel": (
                {
                    "kernel_id": str(getattr(self.signal_kernel, "kernel_id", "")),
                    "scope": str(getattr(self.signal_kernel, "scope", "")),
                    "deterministic": bool(getattr(self.signal_kernel, "deterministic", False)),
                    "parallel_safe": bool(getattr(self.signal_kernel, "parallel_safe", False)),
                    "implementation_hash": _plan_kernel_hash(self.signal_kernel),
                }
                if self.signal_kernel is not None
                else None
            ),
            "feature_kernel": (
                {
                    "kernel_id": str(getattr(self.feature_kernel, "kernel_id", "")),
                    "scope": str(getattr(self.feature_kernel, "scope", "")),
                    "deterministic": bool(getattr(self.feature_kernel, "deterministic", False)),
                    "parallel_safe": bool(getattr(self.feature_kernel, "parallel_safe", False)),
                    "implementation_hash": _plan_kernel_hash(self.feature_kernel),
                }
                if self.feature_kernel is not None
                else None
            ),
            "stages": {
                "panel_features": self.feature_stage is not None,
                "panel_signals": self.signal_stage is not None,
                "single_signals": self.single_stage is not None,
                "target_weights": self.target_weight_stage is not None,
            },
        }


@runtime_checkable
class StrategyLike(Protocol):
    """Minimum strategy contract required by the V1 runtime."""

    STRATEGY_META: Mapping[str, object]


@runtime_checkable
class PanelFeatureStrategyLike(StrategyLike, Protocol):
    def compute_features(self, panel: PanelView) -> FeatureBatch: ...


@runtime_checkable
class PanelSignalStrategyLike(StrategyLike, Protocol):
    def compute_signals(self, panel: PanelView) -> SignalBatch: ...


@runtime_checkable
class SingleSignalStrategyLike(StrategyLike, Protocol):
    def build_single_signals(self, frame: pd.DataFrame) -> pd.DataFrame: ...


@runtime_checkable
class IndexTimingStrategyLike(StrategyLike, Protocol):
    def build_time_ok(self, stock_code: str) -> pd.DataFrame: ...


@runtime_checkable
class BoardTimingStrategyLike(StrategyLike, Protocol):
    def build_board_time_ok(self, board_code: str) -> pd.DataFrame: ...


@runtime_checkable
class ResettableStrategyLike(Protocol):
    def reset_runtime_state(self) -> None: ...


@runtime_checkable
class TargetWeightStrategyLike(StrategyLike, Protocol):
    """Optional target-weight decision hook for compatible portfolio engines."""

    def build_target_weights(self, context: TargetWeightContext) -> Mapping[str, float] | None: ...


__all__ = [
    "BoardTimingFunction",
    "BoardTimingStrategyLike",
    "IndexTimingFunction",
    "IndexTimingStrategyLike",
    "PanelFeatureFunction",
    "PanelFeatureStrategyLike",
    "PanelSignalFunction",
    "PanelSignalStrategyLike",
    "ParamRef",
    "SharedArrayBatchKernel",
    "SharedArrayPanelView",
    "SharedBaseRef",
    "SharedFeatureCompiler",
    "SharedFeatureGraph",
    "SharedFeatureNodeSpec",
    "SharedFeatureRef",
    "PlanOutputBoundaries",
    "SignalKernel",
    "StockFeatureKernel",
    "ResetFunction",
    "ResettableStrategyLike",
    "SingleSignalFunction",
    "SingleSignalStrategyLike",
    "StrategyLike",
    "PLAN_SCHEMA_VERSION",
    "SHARED_PLAN_SCHEMA_VERSION",
    "SharedStrategyPlan",
    "StrategyPlan",
    "TargetWeightFunction",
    "TargetWeightStrategyLike",
    "TimingSignalFunction",
]


def __getattr__(name: str) -> Any:
    shared_types = {
        "ParamRef": ("quant_runtime.features.graph", "ParamRef"),
        "SharedArrayBatchKernel": ("quant_runtime.features.kernels", "ArrayBatchKernel"),
        "SharedArrayPanelView": ("quant_runtime.features.kernels", "ArrayPanelView"),
        "SharedBaseRef": ("quant_runtime.stores", "BaseRef"),
        "SharedFeatureCompiler": ("quant_runtime.planning", "FeatureCompiler"),
        "SharedFeatureGraph": ("quant_runtime.features.graph", "FeatureGraph"),
        "SharedFeatureNodeSpec": ("quant_runtime.features.graph", "FeatureNodeSpec"),
        "SharedFeatureRef": ("quant_runtime.features.graph", "FeatureRef"),
    }
    target = shared_types.get(name)
    if target is not None:
        value = _shared_runtime_type(*target)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
