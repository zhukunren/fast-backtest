"""Template-side models for Engine V3."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping


class InvalidTemplateSpecError(ValueError):
    """Raised when a template spec is invalid."""


def _require_text(field_name: str, value: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise InvalidTemplateSpecError(f"{field_name} must be non-empty.")
    return text


def _normalize_string_tuple(field_name: str, values: Iterable[str]) -> tuple[str, ...]:
    items: list[str] = []
    for index, raw in enumerate(values, start=1):
        text = str(raw or "").strip()
        if not text:
            raise InvalidTemplateSpecError(f"{field_name}[{index}] must be non-empty.")
        items.append(text)
    return tuple(items)


def _copy_mapping(field_name: str, value: Mapping[str, Any] | None) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise InvalidTemplateSpecError(f"{field_name} must be a mapping.")
    return dict(value)


@dataclass(frozen=True, slots=True)
class TemplateSpec:
    template_id: str
    template_version: str
    strategy_id: str
    universe_id: str
    feature_fields: tuple[str, ...]
    filter_expressions: tuple[str, ...] = ()
    score_expression: str = ""
    top_k: int = 10
    rebalance_calendar: str = "daily"
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "template_id", _require_text("TemplateSpec.template_id", self.template_id))
        object.__setattr__(
            self,
            "template_version",
            _require_text("TemplateSpec.template_version", self.template_version),
        )
        object.__setattr__(self, "strategy_id", _require_text("TemplateSpec.strategy_id", self.strategy_id))
        object.__setattr__(self, "universe_id", _require_text("TemplateSpec.universe_id", self.universe_id))
        object.__setattr__(
            self,
            "feature_fields",
            _normalize_string_tuple("TemplateSpec.feature_fields", self.feature_fields),
        )
        object.__setattr__(
            self,
            "filter_expressions",
            _normalize_string_tuple("TemplateSpec.filter_expressions", self.filter_expressions),
        )
        object.__setattr__(
            self,
            "score_expression",
            _require_text("TemplateSpec.score_expression", self.score_expression),
        )
        object.__setattr__(
            self,
            "rebalance_calendar",
            _require_text("TemplateSpec.rebalance_calendar", self.rebalance_calendar),
        )
        object.__setattr__(self, "metadata", _copy_mapping("TemplateSpec.metadata", self.metadata))
        if int(self.top_k) <= 0:
            raise InvalidTemplateSpecError("TemplateSpec.top_k must be positive.")

