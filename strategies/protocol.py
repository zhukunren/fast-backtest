"""Stable typing contracts for strategy authors and runtime consumers."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import hashlib
import inspect
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

import numpy as np
import pandas as pd

from core.exceptions import StrategyError
from core.panel_contracts import FeatureBatch, SignalBatch
from core.panel_native import PanelView

if TYPE_CHECKING:
    from .portfolio import TargetWeightContext


SingleSignalFunction = Callable[[pd.DataFrame], pd.DataFrame]
PanelFeatureFunction = Callable[["PanelView"], "FeatureBatch"]
PanelSignalFunction = Callable[["PanelView"], "SignalBatch"]
TimingSignalFunction = Callable[[pd.DataFrame], pd.Series]
IndexTimingFunction = Callable[[str], pd.DataFrame]
BoardTimingFunction = Callable[[str], pd.DataFrame]
ResetFunction = Callable[[], None]
TargetWeightFunction = Callable[["TargetWeightContext"], Mapping[str, float]]


PLAN_SCHEMA_VERSION = "strategy-plan-v1"


def _plan_owner(value: object) -> str:
    owner = str(value or "").replace("\\", "/").strip()
    if not owner:
        raise StrategyError("strategy plan owner is required")
    return owner


def _plan_callable_hash(function: object | None) -> str:
    if not callable(function):
        return ""
    try:
        source = inspect.getsource(function)
    except (OSError, TypeError):
        code = getattr(function, "__code__", None)
        source = repr(code) if code is not None else repr(function)
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def _plan_required_callable(strategy: object, name: str, *, mode: str) -> Any:
    function = getattr(strategy, name, None)
    if not callable(function):
        raise StrategyError(
            f"strategy plan mode={mode!r} requires callable hook {name!r}"
        )
    return function


@runtime_checkable
class StockFeatureKernel(Protocol):
    """Explicit pure stock-local feature backend eligible for parallel execution."""

    kernel_id: str
    scope: str
    deterministic: bool
    parallel_safe: bool

    def execute(self, panel: PanelView) -> FeatureBatch:
        ...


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

    def __post_init__(self) -> None:
        owner = _plan_owner(self.owner)
        mode = str(self.execution_mode or "").strip().casefold()
        if mode not in {"panel", "single", "fixed_rebalance"}:
            raise StrategyError(f"strategy plan has unsupported execution mode: {mode!r}")
        object.__setattr__(self, "owner", owner)
        object.__setattr__(self, "execution_mode", mode)
        object.__setattr__(self, "hooks", tuple(sorted(set(self.hooks), key=str.casefold)))
        object.__setattr__(self, "contract_hash", str(self.contract_hash or "").strip())
        object.__setattr__(self, "plan_hash", str(self.plan_hash or "").strip())
        if not self.plan_hash:
            raise StrategyError("strategy plan hash is required")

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
    ) -> "StrategyPlan":
        mode = str(execution_mode or "").strip().casefold()
        feature_stage = None
        signal_stage = None
        single_stage = None
        target_weight_stage = None
        if mode == "panel":
            feature_stage = _plan_required_callable(strategy, "compute_features", mode=mode)
            signal_stage = _plan_required_callable(strategy, "compute_signals", mode=mode)
        elif mode == "single":
            single_stage = _plan_required_callable(strategy, "build_single_signals", mode=mode)
        elif mode == "fixed_rebalance":
            target_weight = getattr(strategy, "build_target_weights", None)
            if callable(target_weight):
                target_weight_stage = target_weight
        else:
            raise StrategyError(f"strategy plan has unsupported execution mode: {mode!r}")

        if feature_kernel is not None:
            if not isinstance(feature_kernel, StockFeatureKernel):
                raise StrategyError("strategy FEATURE_KERNEL must implement StockFeatureKernel")
            if str(getattr(feature_kernel, "scope", "")).strip().casefold() != "stock":
                raise StrategyError("strategy FEATURE_KERNEL must declare scope='stock'")
            if not bool(getattr(feature_kernel, "deterministic", False)):
                raise StrategyError("strategy FEATURE_KERNEL must declare deterministic=True")
            if not bool(getattr(feature_kernel, "parallel_safe", False)):
                raise StrategyError("strategy FEATURE_KERNEL must declare parallel_safe=True")

        callable_hashes = {
            name: _plan_callable_hash(getattr(strategy, name, None))
            for name in (
                "compute_features",
                "compute_signals",
                "build_single_signals",
                "build_target_weights",
            )
            if callable(getattr(strategy, name, None))
        }
        identity = {
            "schema_version": PLAN_SCHEMA_VERSION,
            "module_path": str(module_path),
            "execution_mode": mode,
            "contract_hash": str(contract_hash or ""),
            "hooks": list(sorted(set(hooks), key=str.casefold)),
            "callable_hashes": callable_hashes,
            "feature_kernel": {
                "kernel_id": str(getattr(feature_kernel, "kernel_id", "")),
                "scope": str(getattr(feature_kernel, "scope", "")),
                "deterministic": bool(getattr(feature_kernel, "deterministic", False)),
                "parallel_safe": bool(getattr(feature_kernel, "parallel_safe", False)),
            }
            if feature_kernel is not None
            else None,
        }
        plan_hash = hashlib.sha256(
            repr(sorted(identity.items(), key=lambda item: str(item[0]).casefold())).encode("utf-8")
        ).hexdigest()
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
        )

    def execute_features(self, panel: PanelView) -> FeatureBatch:
        if self.execution_mode != "panel" or self.feature_stage is None:
            raise StrategyError(f"strategy plan owner={self.owner} does not provide panel features")
        if not isinstance(panel, PanelView):
            raise StrategyError("strategy plan feature stage requires PanelView")
        if self.feature_kernel is not None and panel.row_count:
            stock_ids = np.asarray(panel.stock_id_by_row)
            if np.unique(stock_ids).size != 1:
                raise StrategyError(
                    "stock feature kernel must receive exactly one complete stock history"
                )
        result = (
            self.feature_kernel.execute(panel)
            if self.feature_kernel is not None
            else self.feature_stage(panel)
        )
        if not isinstance(result, FeatureBatch):
            raise StrategyError(
                f"strategy plan owner={self.owner} feature stage must return FeatureBatch; "
                f"got {type(result).__name__}"
            )
        return result

    def execute_signals(self, panel: PanelView) -> SignalBatch:
        if self.execution_mode != "panel" or self.signal_stage is None:
            raise StrategyError(f"strategy plan owner={self.owner} does not provide panel signals")
        if not isinstance(panel, PanelView):
            raise StrategyError("strategy plan signal stage requires PanelView")
        result = self.signal_stage(panel)
        if not isinstance(result, SignalBatch):
            raise StrategyError(
                f"strategy plan owner={self.owner} signal stage must return SignalBatch; "
                f"got {type(result).__name__}"
            )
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
            "feature_kernel": (
                {
                    "kernel_id": str(getattr(self.feature_kernel, "kernel_id", "")),
                    "scope": str(getattr(self.feature_kernel, "scope", "")),
                    "deterministic": bool(getattr(self.feature_kernel, "deterministic", False)),
                    "parallel_safe": bool(getattr(self.feature_kernel, "parallel_safe", False)),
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
    def compute_features(self, panel: PanelView) -> FeatureBatch:
        ...


@runtime_checkable
class PanelSignalStrategyLike(StrategyLike, Protocol):
    def compute_signals(self, panel: PanelView) -> SignalBatch:
        ...


@runtime_checkable
class SingleSignalStrategyLike(StrategyLike, Protocol):
    def build_single_signals(self, frame: pd.DataFrame) -> pd.DataFrame:
        ...


@runtime_checkable
class IndexTimingStrategyLike(StrategyLike, Protocol):
    def build_time_ok(self, stock_code: str) -> pd.DataFrame:
        ...


@runtime_checkable
class BoardTimingStrategyLike(StrategyLike, Protocol):
    def build_board_time_ok(self, board_code: str) -> pd.DataFrame:
        ...


@runtime_checkable
class ResettableStrategyLike(Protocol):
    def reset_runtime_state(self) -> None:
        ...


@runtime_checkable
class TargetWeightStrategyLike(StrategyLike, Protocol):
    """Optional target-weight decision hook for compatible portfolio engines."""

    def build_target_weights(self, context: TargetWeightContext) -> Mapping[str, float]:
        ...


__all__ = [
    "BoardTimingFunction",
    "BoardTimingStrategyLike",
    "IndexTimingFunction",
    "IndexTimingStrategyLike",
    "PanelFeatureFunction",
    "PanelFeatureStrategyLike",
    "PanelSignalFunction",
    "PanelSignalStrategyLike",
    "StockFeatureKernel",
    "ResetFunction",
    "ResettableStrategyLike",
    "SingleSignalFunction",
    "SingleSignalStrategyLike",
    "StrategyLike",
    "PLAN_SCHEMA_VERSION",
    "StrategyPlan",
    "TargetWeightFunction",
    "TargetWeightStrategyLike",
    "TimingSignalFunction",
]
