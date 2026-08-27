"""Factor definitions and structured evaluation read models."""
from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping

from core.research_identity import stable_hash

from quant_runtime.contracts import RunContract, UniverseEvidence
from quant_runtime.stores import FeatureRef


def _freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({
            str(key): _freeze(item)
            for key, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())
        })
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    return value


@dataclass(frozen=True, slots=True)
class FactorEvaluationSpec:
    horizons: tuple[int, ...] = (1,)
    quantiles: int = 5
    minimum_breadth: int = 2
    tie_policy: str = "average_rank_stable_bucket"
    availability_fields: tuple[str, ...] = ()
    metric_schema_version: str = "factor-metrics-v1"

    def __post_init__(self) -> None:
        horizons = tuple(sorted({int(item) for item in self.horizons}))
        if not horizons or any(item <= 0 for item in horizons):
            raise ValueError("factor evaluation horizons must be positive")
        if int(self.quantiles) < 2:
            raise ValueError("factor evaluation quantiles must be at least 2")
        if int(self.minimum_breadth) < 2:
            raise ValueError("factor evaluation minimum_breadth must be at least 2")
        object.__setattr__(self, "horizons", horizons)
        object.__setattr__(self, "quantiles", int(self.quantiles))
        object.__setattr__(self, "minimum_breadth", int(self.minimum_breadth))
        object.__setattr__(self, "availability_fields", tuple(sorted(set(self.availability_fields), key=str.casefold)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "horizons": list(self.horizons),
            "quantiles": self.quantiles,
            "minimum_breadth": self.minimum_breadth,
            "tie_policy": self.tie_policy,
            "availability_fields": list(self.availability_fields),
            "metric_schema_version": self.metric_schema_version,
        }


@dataclass(frozen=True, slots=True)
class FactorDefinition:
    name: str
    primary: FeatureRef
    exposure_refs: tuple[FeatureRef, ...] = ()
    direction: int = 1
    universe_prefixes: tuple[str, ...] = ()
    preprocessing: tuple[str, ...] = ()
    neutralization: Mapping[str, Any] = field(default_factory=dict)
    evaluation: FactorEvaluationSpec = field(default_factory=FactorEvaluationSpec)
    family: str = "custom"
    title: str = ""
    hypothesis: str = ""
    source_version: str = ""
    # Optional repeated declarations make source/config drift observable.
    # The authoritative values used for a run still come from FactorConfig.
    feature: str | None = None
    universe_mode: str | None = None
    universe_label: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    read_lookback: int | None = None
    label_tail: int | None = None
    observation_time: str | None = None
    decision_time: str | None = None
    label_price: str | None = None
    objective_horizon: int | None = None
    qualification_thresholds: Mapping[str, Any] | None = None
    qualification_comparison: str | None = None

    def __post_init__(self) -> None:
        if not str(self.name).strip():
            raise ValueError("factor name is required")
        if not isinstance(self.primary, FeatureRef):
            raise TypeError("FactorDefinition.primary must be FeatureRef")
        if int(self.direction) not in {-1, 1}:
            raise ValueError("factor direction must be -1 or 1")
        if not isinstance(self.evaluation, FactorEvaluationSpec):
            raise TypeError("evaluation must be FactorEvaluationSpec")
        object.__setattr__(self, "direction", int(self.direction))
        object.__setattr__(self, "universe_prefixes", tuple(sorted({str(item).strip() for item in self.universe_prefixes if str(item).strip()}, key=str.casefold)))
        object.__setattr__(self, "preprocessing", tuple(str(item).casefold() for item in self.preprocessing))
        object.__setattr__(self, "exposure_refs", tuple(self.exposure_refs))
        object.__setattr__(self, "neutralization", _freeze(self.neutralization))
        for name in (
            "feature",
            "universe_mode",
            "universe_label",
            "start_date",
            "end_date",
            "observation_time",
            "decision_time",
            "label_price",
            "qualification_comparison",
        ):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, str(value).strip())
        for name in ("read_lookback", "label_tail", "objective_horizon"):
            value = getattr(self, name)
            if value is not None:
                normalized = int(value)
                if normalized < 0:
                    raise ValueError(f"{name} must be non-negative")
                object.__setattr__(self, name, normalized)
        if self.qualification_thresholds is not None:
            object.__setattr__(self, "qualification_thresholds", _freeze(self.qualification_thresholds))

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "primary": {
                "name": self.primary.name,
                "node_id": self.primary.node_id,
                "dtype": self.primary.dtype,
            },
            "exposure_refs": [
                {"name": ref.name, "node_id": ref.node_id, "dtype": ref.dtype}
                for ref in self.exposure_refs
            ],
            "direction": self.direction,
            "universe_prefixes": list(self.universe_prefixes),
            "preprocessing": list(self.preprocessing),
            "neutralization": self.neutralization,
            "evaluation": self.evaluation.to_dict(),
            "family": self.family,
            "title": self.title,
            "hypothesis": self.hypothesis,
            "source_version": self.source_version,
            "feature": self.feature,
            "universe_mode": self.universe_mode,
            "universe_label": self.universe_label,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "read_lookback": self.read_lookback,
            "label_tail": self.label_tail,
            "observation_time": self.observation_time,
            "decision_time": self.decision_time,
            "label_price": self.label_price,
            "objective_horizon": self.objective_horizon,
            "qualification_thresholds": self.qualification_thresholds,
            "qualification_comparison": self.qualification_comparison,
        }

    def identity_hash(self) -> str:
        return stable_hash(self.to_dict())


@dataclass(frozen=True, slots=True)
class FactorMetrics:
    horizon: int
    mean_ic: float | None
    mean_rank_ic: float | None
    ic_ir: float | None
    rank_ic_ir: float | None
    mean_long_short: float | None
    valid_dates: int
    total_dates: int
    coverage: float
    positive_ic_ratio: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "horizon": self.horizon,
            "mean_ic": self.mean_ic,
            "mean_rank_ic": self.mean_rank_ic,
            "ic_ir": self.ic_ir,
            "rank_ic_ir": self.rank_ic_ir,
            "mean_long_short": self.mean_long_short,
            "valid_dates": self.valid_dates,
            "total_dates": self.total_dates,
            "coverage": self.coverage,
            "positive_ic_ratio": self.positive_ic_ratio,
        }


@dataclass(frozen=True, slots=True)
class FactorRunResult:
    run_contract: RunContract
    factor_definition: FactorDefinition
    metrics: tuple[FactorMetrics, ...]
    daily_records: tuple[Mapping[str, Any], ...]
    layer_records: tuple[Mapping[str, Any], ...]
    causality: Mapping[str, Any]
    exposure_report: Mapping[str, Any]
    classification: str = "Diagnostic"
    invalid_reasons: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.classification not in {"Invalid", "Unmet", "Passed", "Diagnostic"}:
            raise ValueError("unknown factor result classification")
        object.__setattr__(self, "metrics", tuple(self.metrics))
        object.__setattr__(self, "daily_records", tuple(dict(item) for item in self.daily_records))
        object.__setattr__(self, "layer_records", tuple(dict(item) for item in self.layer_records))
        object.__setattr__(self, "causality", _freeze(self.causality))
        object.__setattr__(self, "exposure_report", _freeze(self.exposure_report))
        object.__setattr__(self, "invalid_reasons", tuple(str(item) for item in self.invalid_reasons))

    @property
    def run_contract_hash(self) -> str:
        return self.run_contract.identity_hash()

    @property
    def factor_definition_hash(self) -> str:
        return self.factor_definition.identity_hash()

    @property
    def evidence(self) -> UniverseEvidence:
        return self.run_contract.universe

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "factor-run-result-v1",
            "classification": self.classification,
            "run_contract_hash": self.run_contract_hash,
            "factor_definition_hash": self.factor_definition_hash,
            "run_contract": self.run_contract.to_dict(),
            "factor_definition": self.factor_definition.to_dict(),
            "metrics": [metric.to_dict() for metric in self.metrics],
            "daily_records": list(self.daily_records),
            "layer_records": list(self.layer_records),
            "causality": self.causality,
            "exposure_report": self.exposure_report,
            "invalid_reasons": list(self.invalid_reasons),
        }


__all__ = [
    "FactorDefinition",
    "FactorEvaluationSpec",
    "FactorMetrics",
    "FactorRunResult",
]
