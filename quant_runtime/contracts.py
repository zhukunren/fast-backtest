"""Stable identities shared by factor and strategy research runs."""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from types import MappingProxyType
from typing import Any, Literal, Mapping

from core.research_identity import stable_hash

EvidenceTier = Literal["static_universe", "unsupported_evidence_tier"]


def _freeze_mapping(value: Mapping[str, Any] | None) -> Mapping[str, Any]:
    if value is None:
        return MappingProxyType({})
    if not isinstance(value, Mapping):
        raise TypeError("contract mapping fields must be mappings")
    return MappingProxyType({
        str(key): _freeze_value(item)
        for key, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())
    })


def _freeze_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return _freeze_mapping(value)
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_value(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return tuple(sorted((_freeze_value(item) for item in value), key=repr))
    return value


def _text(value: Any, *, field_name: str, required: bool = False) -> str:
    result = str(value or "").strip()
    if required and not result:
        raise ValueError(f"{field_name} is required")
    return result


_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True, slots=True)
class UniverseEvidence:
    """Evidence level attached to every factor result."""

    universe_mode: str = "static_snapshot"
    point_in_time_universe: bool = False
    survivorship_bias_controlled: bool = False
    evidence_tier: EvidenceTier = "static_universe"
    stock_snapshot_sha256: str = ""
    stock_code_list_sha256: str = ""
    listing_window_filtered: bool = False
    listing_fields_source: str = ""

    def __post_init__(self) -> None:
        if self.universe_mode != "static_snapshot":
            raise ValueError("the candidate runtime only supports static_snapshot universe")
        if self.point_in_time_universe or self.survivorship_bias_controlled:
            raise ValueError("static_snapshot cannot claim point-in-time or survivorship control")
        if self.evidence_tier != "static_universe":
            raise ValueError("static_snapshot evidence tier must be static_universe")

    def to_dict(self) -> dict[str, Any]:
        return {
            "universe_mode": self.universe_mode,
            "point_in_time_universe": self.point_in_time_universe,
            "survivorship_bias_controlled": self.survivorship_bias_controlled,
            "evidence_tier": self.evidence_tier,
            "stock_snapshot_sha256": self.stock_snapshot_sha256,
            "stock_code_list_sha256": self.stock_code_list_sha256,
            "listing_window_filtered": self.listing_window_filtered,
            "listing_fields_source": self.listing_fields_source,
        }


@dataclass(frozen=True, slots=True)
class RunContract:
    """Complete identity of one deterministic research run.

    The fields are deliberately explicit.  Adding a result-changing option
    requires a new contract hash instead of silently reusing an old result.
    """

    dataset_id: str
    dataset_content_hash: str = ""
    dataset_semantic_fingerprint: str = ""
    manifest_hash: str = ""
    config_canonical_hash: str = ""
    stock_snapshot_hash: str = ""
    stock_code_list_hash: str = ""
    start_date: str = ""
    end_date: str = ""
    read_lookback: int = 0
    label_tail: int = 0
    trading_calendar_identity: str = ""
    observation_time: str = "close"
    decision_time: str = "next_open"
    price_adjustment: str = "unadjusted"
    feature_graph_hash: str = ""
    custom_kernel_source_hash: str = ""
    factor_direction: int = 1
    universe_prefixes: tuple[str, ...] = ()
    preprocessing: Mapping[str, Any] = field(default_factory=dict)
    neutralization: Mapping[str, Any] = field(default_factory=dict)
    grouping: Mapping[str, Any] = field(default_factory=dict)
    missing_value_policy: str = "drop"
    label_price: str = "close"
    horizons: tuple[int, ...] = (1,)
    benchmark: str = ""
    exact_horizon_policy: str = "calendar_exact"
    missing_horizon_policy: str = "nan"
    quantiles: int = 5
    tie_policy: str = "average_rank_stable_bucket"
    minimum_breadth: int = 2
    metric_definitions: Mapping[str, Any] = field(default_factory=dict)
    qualification_horizon: int | None = None
    thresholds: Mapping[str, Any] = field(default_factory=dict)
    comparison: str = "strict"
    runtime_schema_version: str = "quant-runtime-v1"
    compiler_schema_version: str = "feature-compiler-v1"
    kernel_schema_version: str = "kernel-v1"
    universe: UniverseEvidence = field(default_factory=UniverseEvidence)

    def __post_init__(self) -> None:
        object.__setattr__(self, "dataset_id", _text(self.dataset_id, field_name="dataset_id", required=True))
        for name in (
            "dataset_content_hash",
            "dataset_semantic_fingerprint",
            "manifest_hash",
            "config_canonical_hash",
            "stock_snapshot_hash",
            "stock_code_list_hash",
            "trading_calendar_identity",
            "feature_graph_hash",
            "custom_kernel_source_hash",
        ):
            object.__setattr__(self, name, _text(getattr(self, name), field_name=name))
        if self.config_canonical_hash and not _SHA256_RE.fullmatch(self.config_canonical_hash.casefold()):
            raise ValueError("config_canonical_hash must be a 64-character SHA-256 hash")
        if int(self.read_lookback) < 0 or int(self.label_tail) < 0:
            raise ValueError("read_lookback and label_tail must be non-negative")
        object.__setattr__(self, "read_lookback", int(self.read_lookback))
        object.__setattr__(self, "label_tail", int(self.label_tail))
        direction = int(self.factor_direction)
        if direction not in {-1, 1}:
            raise ValueError("factor_direction must be -1 or 1")
        object.__setattr__(self, "factor_direction", direction)
        prefixes = tuple(sorted({str(item).strip() for item in self.universe_prefixes if str(item).strip()}, key=str.casefold))
        object.__setattr__(self, "universe_prefixes", prefixes)
        horizons = tuple(sorted({int(item) for item in self.horizons}))
        if not horizons or any(item <= 0 for item in horizons):
            raise ValueError("horizons must contain positive integers")
        object.__setattr__(self, "horizons", horizons)
        if int(self.quantiles) < 2:
            raise ValueError("quantiles must be at least 2")
        if int(self.minimum_breadth) < 2:
            raise ValueError("minimum_breadth must be at least 2")
        object.__setattr__(self, "quantiles", int(self.quantiles))
        object.__setattr__(self, "minimum_breadth", int(self.minimum_breadth))
        for name in (
            "preprocessing",
            "neutralization",
            "grouping",
            "metric_definitions",
            "thresholds",
        ):
            object.__setattr__(self, name, _freeze_mapping(getattr(self, name)))
        if self.qualification_horizon is not None:
            horizon = int(self.qualification_horizon)
            if horizon not in horizons:
                raise ValueError("qualification_horizon must be one of horizons")
            object.__setattr__(self, "qualification_horizon", horizon)
        if not isinstance(self.universe, UniverseEvidence):
            raise TypeError("universe must be UniverseEvidence")

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "dataset_id": self.dataset_id,
            "dataset_content_hash": self.dataset_content_hash,
            "dataset_semantic_fingerprint": self.dataset_semantic_fingerprint,
            "manifest_hash": self.manifest_hash,
            "config_canonical_hash": self.config_canonical_hash,
            "stock_snapshot_hash": self.stock_snapshot_hash,
            "stock_code_list_hash": self.stock_code_list_hash,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "read_lookback": self.read_lookback,
            "label_tail": self.label_tail,
            "trading_calendar_identity": self.trading_calendar_identity,
            "observation_time": self.observation_time,
            "decision_time": self.decision_time,
            "price_adjustment": self.price_adjustment,
            "feature_graph_hash": self.feature_graph_hash,
            "custom_kernel_source_hash": self.custom_kernel_source_hash,
            "factor_direction": self.factor_direction,
            "universe_prefixes": list(self.universe_prefixes),
            "preprocessing": self.preprocessing,
            "neutralization": self.neutralization,
            "grouping": self.grouping,
            "missing_value_policy": self.missing_value_policy,
            "label_price": self.label_price,
            "horizons": list(self.horizons),
            "benchmark": self.benchmark,
            "exact_horizon_policy": self.exact_horizon_policy,
            "missing_horizon_policy": self.missing_horizon_policy,
            "quantiles": self.quantiles,
            "tie_policy": self.tie_policy,
            "minimum_breadth": self.minimum_breadth,
            "metric_definitions": self.metric_definitions,
            "qualification_horizon": self.qualification_horizon,
            "thresholds": self.thresholds,
            "comparison": self.comparison,
            "runtime_schema_version": self.runtime_schema_version,
            "compiler_schema_version": self.compiler_schema_version,
            "kernel_schema_version": self.kernel_schema_version,
            "universe": self.universe.to_dict(),
        }
        return payload

    def identity_hash(self) -> str:
        return stable_hash(self.to_dict())

    @property
    def factor_config_hash(self) -> str:
        """Compatibility spelling for consumers that call it a factor hash."""
        return self.config_canonical_hash

    @property
    def config_hash(self) -> str:
        return self.config_canonical_hash

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> "RunContract":
        if not isinstance(payload, Mapping):
            raise TypeError("RunContract payload must be a mapping")
        values = dict(payload)
        universe = values.get("universe")
        if isinstance(universe, Mapping):
            values["universe"] = UniverseEvidence(**dict(universe))
        return cls(**values)


__all__ = ["EvidenceTier", "RunContract", "UniverseEvidence"]
