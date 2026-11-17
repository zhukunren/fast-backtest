"""Versioned request contract for the resident V1 runtime.

The request is deliberately data oriented.  It carries the identity that is
allowed to participate in resident caches, while the mutable strategy object
and account state remain owned by the request runner.  Keeping this contract
in the application layer also lets the CLI, Web service, and tests use the
same host without introducing an import cycle into ``core`` or
``quant_runtime``.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field, is_dataclass
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Callable, cast

from core.research_identity import stable_hash
from core.run_metadata import create_run_id

if TYPE_CHECKING:
    from backtest.artifacts import ArtifactPolicy
    from backtest.engines.contracts import ResolvedExecution
    from config import AppConfig
    from strategies.descriptor import LoadedStrategyDescriptor
    from strategies.protocol import StrategyLike

RUNTIME_REQUEST_SCHEMA_VERSION = 1


def _freeze(value: Any) -> Any:
    """Return an immutable, deterministic copy of a request payload."""

    if isinstance(value, Mapping):
        frozen: dict[str, Any] = {}
        for raw_key, item in sorted(value.items(), key=lambda pair: str(pair[0]).casefold()):
            key = str(raw_key)
            if key in frozen:
                raise ValueError(f"duplicate request mapping key: {key!r}")
            frozen[key] = _freeze(item)
        return MappingProxyType(frozen)
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return tuple(sorted((_freeze(item) for item in value), key=repr))
    if isinstance(value, Path):
        return value.resolve()
    if is_dataclass(value):
        if isinstance(value, type):
            raise TypeError("request payloads require dataclass instances")
        return _freeze(asdict(value))
    return value


def _portable_identity(value: Any, *, _seen: set[int] | None = None) -> Any:
    """Project an object to stable identity fields without retaining it.

    Descriptors often contain a strategy instance.  That instance is mutable
    run state and must never become a resident cache value.  Only explicit
    identity fields and immutable descriptor metadata are projected here.
    """

    seen = _seen if _seen is not None else set()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, Mapping):
        identity = id(value)
        if identity in seen:
            return "<cycle>"
        seen.add(identity)
        return {
            str(key): _portable_identity(item, _seen=seen)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]).casefold())
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        identity = id(value)
        if identity in seen:
            return "<cycle>"
        seen.add(identity)
        items = [_portable_identity(item, _seen=seen) for item in value]
        return sorted(items, key=repr) if isinstance(value, (set, frozenset)) else items
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        try:
            return _portable_identity(to_dict(), _seen=seen)
        except Exception:
            pass
    fields: dict[str, Any] = {}
    for name in (
        "module_path",
        "module",
        "contract_hash",
        "plan_hash",
        "source_hash",
        "schema_version",
        "execution_mode",
    ):
        if hasattr(value, name):
            item = getattr(value, name)
            if item is not value and item is not None:
                fields[name] = _portable_identity(item, _seen=seen)
    if fields:
        fields["type"] = f"{type(value).__module__}.{type(value).__qualname__}"
        return fields
    return f"{type(value).__module__}.{type(value).__qualname__}"


@dataclass(frozen=True, slots=True)
class ResourceRequest:
    """Resource units requested before a run allocates resident state.

    ``memory_bytes`` is the request's estimate for hot input, active output,
    and scratch.  ``cache_bytes`` is kept separate for diagnostics but is
    included in the single memory reservation.  A zero estimate is allowed
    for callers that cannot know the size in advance; the host still owns all
    allocations made through its cache and lease handles.
    """

    memory_bytes: int = 0
    scratch_bytes: int = 0
    cache_bytes: int = 0
    cpu_tokens: int = 1
    workers: int = 1
    queue: bool = False

    def __post_init__(self) -> None:
        for name in ("memory_bytes", "scratch_bytes", "cache_bytes"):
            value = int(getattr(self, name))
            if value < 0:
                raise ValueError(f"{name} must be >= 0")
            object.__setattr__(self, name, value)
        for name in ("cpu_tokens", "workers"):
            value = int(getattr(self, name))
            if value < 1:
                raise ValueError(f"{name} must be >= 1")
            object.__setattr__(self, name, value)
        object.__setattr__(self, "queue", bool(self.queue))

    @property
    def total_memory_bytes(self) -> int:
        return self.memory_bytes + self.scratch_bytes + self.cache_bytes

    @classmethod
    def coerce(cls, value: "ResourceRequest | Mapping[str, Any] | None") -> "ResourceRequest":
        if value is None:
            return cls()
        if isinstance(value, cls):
            return value
        if isinstance(value, Mapping):
            return cls(**dict(value))
        raise TypeError("resource_request must be ResourceRequest or a mapping")


# The longer name reads better at call sites that expose the runtime API.
RuntimeResourceRequest = ResourceRequest


@dataclass(frozen=True, slots=True)
class RuntimeRequest:
    """One isolated request submitted to :class:`app.runtime_host.RuntimeHost`."""

    run_id: str = field(default_factory=create_run_id)
    snapshot_lease_identity: Any = field(default_factory=lambda: {"kind": "request"})
    descriptor: Any = None
    source_closure: Any = field(default_factory=lambda: {"kind": "unspecified"})
    config: Any = None
    parameters: Mapping[str, Any] = field(default_factory=dict)
    output_policy: Any = None
    output_root: Path | str = field(default_factory=lambda: Path.cwd())
    resource_request: ResourceRequest | Mapping[str, Any] = field(default_factory=ResourceRequest)
    snapshot_lease: Any = None
    snapshot_lease_factory: Callable[..., Any] | None = None
    runner: Callable[..., Any] | None = None
    execute: Callable[..., Any] | None = None
    compiled_plan: Any = None
    plan_factory: Callable[..., Any] | None = None
    runtime_state_owner: Any = None
    schema_version: int = RUNTIME_REQUEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        run_id = str(self.run_id or "").strip()
        if not run_id:
            raise ValueError("run_id is required")
        object.__setattr__(self, "run_id", run_id)
        if self.snapshot_lease_identity is None:
            raise ValueError("snapshot_lease_identity is required")
        if isinstance(self.snapshot_lease_identity, Mapping) and not self.snapshot_lease_identity:
            raise ValueError("snapshot_lease_identity must not be empty")
        if isinstance(self.snapshot_lease_identity, str) and not self.snapshot_lease_identity.strip():
            raise ValueError("snapshot_lease_identity must not be blank")
        object.__setattr__(self, "snapshot_lease_identity", _freeze(self.snapshot_lease_identity))
        if self.source_closure is None:
            raise ValueError("source_closure is required")
        if isinstance(self.source_closure, Mapping) and not self.source_closure:
            raise ValueError("source_closure must not be empty")
        object.__setattr__(self, "source_closure", _freeze(self.source_closure))
        if not isinstance(self.parameters, Mapping):
            raise TypeError("parameters must be a mapping")
        object.__setattr__(self, "parameters", _freeze(self.parameters))
        if self.config is not None:
            try:
                object.__setattr__(self, "config", copy.deepcopy(self.config))
            except Exception:
                # Some embedding callers pass a non-copyable config facade.
                # The host never mutates it; keep the explicit object rather
                # than silently replacing it with a partial copy.
                pass
        object.__setattr__(self, "resource_request", ResourceRequest.coerce(self.resource_request))
        output_root = Path(self.output_root).expanduser().resolve()
        object.__setattr__(self, "output_root", output_root)
        schema_version = int(self.schema_version)
        if schema_version != RUNTIME_REQUEST_SCHEMA_VERSION:
            raise ValueError(
                "unsupported RuntimeRequest schema_version: "
                f"{schema_version} (expected {RUNTIME_REQUEST_SCHEMA_VERSION})"
            )
        object.__setattr__(self, "schema_version", schema_version)
        for name in ("snapshot_lease_factory", "runner", "execute", "plan_factory"):
            callback = getattr(self, name)
            if callback is not None and not callable(callback):
                raise TypeError(f"{name} must be callable when provided")

    @property
    def request_id(self) -> str:
        return self.run_id

    @property
    def snapshot_identity(self) -> Any:
        return self.snapshot_lease_identity

    @property
    def resources(self) -> ResourceRequest:
        return cast(ResourceRequest, self.resource_request)

    @property
    def cache_identity(self) -> str:
        """Identity for pure resident state; excludes run/account/output fields."""

        return stable_hash(
            {
                "schema_version": self.schema_version,
                "snapshot_lease_identity": _portable_identity(self.snapshot_lease_identity),
                "descriptor": _portable_identity(self.descriptor),
                "source_closure": _portable_identity(self.source_closure),
                "parameters": _portable_identity(self.parameters),
            }
        )

    @property
    def plan_identity(self) -> str:
        return stable_hash(
            {
                "schema_version": self.schema_version,
                "descriptor": _portable_identity(self.descriptor),
                "source_closure": _portable_identity(self.source_closure),
                "parameters": _portable_identity(self.parameters),
            }
        )

    def to_identity_dict(self) -> dict[str, Any]:
        resources = self.resources
        return {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "snapshot_lease_identity": _portable_identity(self.snapshot_lease_identity),
            "descriptor": _portable_identity(self.descriptor),
            "source_closure": _portable_identity(self.source_closure),
            "parameters": _portable_identity(self.parameters),
            "output_policy": _portable_identity(self.output_policy),
            "output_root": str(self.output_root),
            "resource_request": {
                "memory_bytes": resources.memory_bytes,
                "scratch_bytes": resources.scratch_bytes,
                "cache_bytes": resources.cache_bytes,
                "cpu_tokens": resources.cpu_tokens,
                "workers": resources.workers,
            },
        }

    @classmethod
    def for_session(
        cls,
        cfg: Any,
        *,
        run_id: str | None = None,
        output_policy: Any = None,
        output_root: Path | str | None = None,
        parameters: Mapping[str, Any] | None = None,
        descriptor: Any = None,
        source_closure: Any = None,
        resource_request: ResourceRequest | Mapping[str, Any] | None = None,
        runner: Callable[..., Any] | None = None,
    ) -> "RuntimeRequest":
        panel = getattr(cfg, "panel", None)
        strategy = getattr(cfg, "strategy", None)
        if output_root is None:
            paths = getattr(cfg, "paths", None)
            signal_data = getattr(paths, "signal_data", None)
            output_root = Path(signal_data).parent if signal_data else Path.cwd()
        if source_closure is None:
            source_closure = {"strategy_module": str(getattr(strategy, "module", "") or "")}
        snapshot_identity = {
            "panel_source": str(getattr(panel, "source", "parquet") or "parquet"),
            "panel_path": str(getattr(panel, "path", "") or ""),
            "pit_snapshot_root": str(getattr(panel, "pit_snapshot_root", "") or ""),
            "pit_snapshot_id": str(getattr(panel, "pit_snapshot_id", "") or ""),
            "pit_snapshot_version": str(getattr(panel, "pit_snapshot_version", "") or ""),
            "start_time": str(getattr(getattr(cfg, "backtest", None), "start_time", "") or ""),
            "end_time": str(getattr(getattr(cfg, "backtest", None), "end_time", "") or ""),
        }
        return cls(
            run_id=run_id or create_run_id(),
            snapshot_lease_identity=snapshot_identity,
            descriptor=descriptor,
            source_closure=source_closure,
            config=cfg,
            parameters=parameters or {},
            output_policy=output_policy,
            output_root=output_root,
            resource_request=resource_request or ResourceRequest(),
            runner=runner,
        )


@dataclass(frozen=True, slots=True)
class SessionRequest:
    """Resolved session inputs; the runtime request owns all overlapping fields."""

    runtime: RuntimeRequest
    stock_code_list: tuple[str, ...] | None = None
    execution: ResolvedExecution | None = None

    def __post_init__(self) -> None:
        from backtest.artifacts import ArtifactPolicy
        from backtest.engines.contracts import ResolvedExecution
        from core.enums import normalize_portfolio_engine

        if not isinstance(self.runtime, RuntimeRequest):
            raise TypeError("session request requires a RuntimeRequest")
        if self.runtime.config is None:
            raise ValueError("session request requires a config")
        if not isinstance(self.runtime.output_policy, ArtifactPolicy):
            raise TypeError("session request requires a resolved ArtifactPolicy")
        if self.execution is not None:
            if not isinstance(self.execution, ResolvedExecution):
                raise TypeError("session execution must be a resolved value contract")
            mode = str(getattr(getattr(self.config, "run", None), "run_mode", "curve") or "curve").strip().casefold()
            engine = normalize_portfolio_engine(getattr(getattr(self.config, "portfolio", None), "engine", "legacy"))
            if mode != self.execution.run_mode or mode != "single" and engine != self.execution.engine_id:
                raise ValueError("session config differs from the supplied execution contract")
        descriptor = self.runtime.descriptor
        if descriptor is not None and getattr(descriptor, "strategy", None) is None:
            raise ValueError("session descriptor must own a strategy")
        if self.stock_code_list is not None:
            if isinstance(self.stock_code_list, (str, bytes)):
                raise TypeError("stock_code_list must be a sequence of stock codes")
            codes = tuple(self.stock_code_list)
            if any(not isinstance(code, str) for code in codes):
                raise TypeError("stock_code_list must contain strings")
            object.__setattr__(self, "stock_code_list", codes)

    @property
    def config(self) -> AppConfig:
        return cast("AppConfig", self.runtime.config)

    @property
    def artifact_policy(self) -> ArtifactPolicy:
        return cast("ArtifactPolicy", self.runtime.output_policy)

    @property
    def descriptor(self) -> LoadedStrategyDescriptor | None:
        return cast("LoadedStrategyDescriptor | None", self.runtime.descriptor)

    @property
    def strategy(self) -> StrategyLike | None:
        descriptor = self.descriptor
        return descriptor.strategy if descriptor is not None else None

    @classmethod
    def from_config(
        cls,
        cfg: AppConfig,
        *,
        artifact_policy: ArtifactPolicy | str = "none",
        stock_code_list: Sequence[str] | None = None,
        descriptor: LoadedStrategyDescriptor | None = None,
        resource_request: ResourceRequest | None = None,
        execution: ResolvedExecution | None = None,
    ) -> SessionRequest:
        """Snapshot config once; explicit runtime requests use the constructor."""
        from backtest.artifacts import ArtifactPolicy

        request = RuntimeRequest.for_session(
            cfg,
            output_policy=ArtifactPolicy.coerce(artifact_policy),
            descriptor=descriptor,
            resource_request=resource_request,
        )
        if isinstance(stock_code_list, (str, bytes)):
            raise TypeError("stock_code_list must be a sequence of stock codes")
        codes = tuple(stock_code_list) if stock_code_list is not None else None
        return cls(runtime=request, stock_code_list=codes, execution=execution)


__all__ = [
    "RUNTIME_REQUEST_SCHEMA_VERSION",
    "ResourceRequest",
    "RuntimeResourceRequest",
    "RuntimeRequest",
    "SessionRequest",
]
