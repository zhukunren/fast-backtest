"""Public contract models for Engine V3."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Iterable, Mapping

from .errors import InvalidResearchContractError


def _require_text(field_name: str, value: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise InvalidResearchContractError(f"{field_name} must be non-empty.")
    return text


def _normalize_string_tuple(field_name: str, values: Iterable[str]) -> tuple[str, ...]:
    items: list[str] = []
    for index, raw in enumerate(values, start=1):
        text = str(raw or "").strip()
        if not text:
            raise InvalidResearchContractError(f"{field_name}[{index}] must be non-empty.")
        items.append(text)
    return tuple(items)


def _copy_mapping(field_name: str, value: Mapping[str, Any] | None) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise InvalidResearchContractError(f"{field_name} must be a mapping.")
    return dict(value)


@dataclass(frozen=True, slots=True)
class StrategyIR:
    strategy_id: str
    template_id: str
    template_version: str
    universe_id: str
    feature_fields: tuple[str, ...]
    filter_expressions: tuple[str, ...] = ()
    score_expression: str = ""
    top_k: int = 10
    rebalance_calendar: str = "daily"
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "strategy_id", _require_text("StrategyIR.strategy_id", self.strategy_id))
        object.__setattr__(self, "template_id", _require_text("StrategyIR.template_id", self.template_id))
        object.__setattr__(
            self,
            "template_version",
            _require_text("StrategyIR.template_version", self.template_version),
        )
        object.__setattr__(self, "universe_id", _require_text("StrategyIR.universe_id", self.universe_id))
        object.__setattr__(
            self,
            "feature_fields",
            _normalize_string_tuple("StrategyIR.feature_fields", self.feature_fields),
        )
        object.__setattr__(
            self,
            "filter_expressions",
            _normalize_string_tuple("StrategyIR.filter_expressions", self.filter_expressions),
        )
        object.__setattr__(
            self,
            "score_expression",
            _require_text("StrategyIR.score_expression", self.score_expression),
        )
        object.__setattr__(
            self,
            "rebalance_calendar",
            _require_text("StrategyIR.rebalance_calendar", self.rebalance_calendar),
        )
        object.__setattr__(self, "metadata", _copy_mapping("StrategyIR.metadata", self.metadata))
        if int(self.top_k) <= 0:
            raise InvalidResearchContractError("StrategyIR.top_k must be positive.")

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ResearchRequest:
    request_id: str
    strategy_ir: StrategyIR
    dataset_id: str
    start_date: str
    end_date: str
    benchmark_id: str
    execution_timing: str = "next_open"
    cost_model: Mapping[str, Any] = field(default_factory=dict)
    constraints: tuple[str, ...] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "request_id", _require_text("ResearchRequest.request_id", self.request_id))
        if self.strategy_ir is None:
            raise InvalidResearchContractError("ResearchRequest.strategy_ir must be provided.")
        object.__setattr__(self, "dataset_id", _require_text("ResearchRequest.dataset_id", self.dataset_id))
        object.__setattr__(self, "start_date", _require_text("ResearchRequest.start_date", self.start_date))
        object.__setattr__(self, "end_date", _require_text("ResearchRequest.end_date", self.end_date))
        object.__setattr__(self, "benchmark_id", _require_text("ResearchRequest.benchmark_id", self.benchmark_id))
        object.__setattr__(
            self,
            "execution_timing",
            _require_text("ResearchRequest.execution_timing", self.execution_timing),
        )
        object.__setattr__(self, "cost_model", _copy_mapping("ResearchRequest.cost_model", self.cost_model))
        object.__setattr__(
            self,
            "constraints",
            _normalize_string_tuple("ResearchRequest.constraints", self.constraints),
        )
        object.__setattr__(self, "metadata", _copy_mapping("ResearchRequest.metadata", self.metadata))

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ResearchResult:
    run_id: str
    request: ResearchRequest
    status: str
    elapsed_sec: float
    metrics: Mapping[str, Any] = field(default_factory=dict)
    diagnostics: Mapping[str, Any] = field(default_factory=dict)
    artifact_paths: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", _require_text("ResearchResult.run_id", self.run_id))
        if self.request is None:
            raise InvalidResearchContractError("ResearchResult.request must be provided.")
        object.__setattr__(self, "status", _require_text("ResearchResult.status", self.status))
        if float(self.elapsed_sec) < 0:
            raise InvalidResearchContractError("ResearchResult.elapsed_sec must be non-negative.")
        object.__setattr__(self, "metrics", _copy_mapping("ResearchResult.metrics", self.metrics))
        object.__setattr__(
            self,
            "diagnostics",
            _copy_mapping("ResearchResult.diagnostics", self.diagnostics),
        )
        object.__setattr__(
            self,
            "artifact_paths",
            _copy_mapping("ResearchResult.artifact_paths", self.artifact_paths),
        )

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

