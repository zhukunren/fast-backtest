"""Typed Web strategy migration contracts kept outside the V1 engine API."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from core.exceptions import StrategyError
from core.panel_contracts import DecisionBatch, FeatureBatch, SignalBatch
from core.panel_native import PanelView


def _owner_text(owner: object) -> str:
    value = str(owner or "").replace("\\", "/").strip()
    if not value:
        raise StrategyError("migration contract owner is required")
    return value


def _require_panel(panel: object) -> PanelView:
    if not isinstance(panel, PanelView):
        raise StrategyError("migration contract requires a sealed PanelView")
    return panel


@dataclass(frozen=True, slots=True)
class FeaturePlan:
    """Web-owned causal feature producer for one sealed panel row space."""

    owner: str
    producer: Any

    def __post_init__(self) -> None:
        object.__setattr__(self, "owner", _owner_text(self.owner))
        if not callable(self.producer):
            raise StrategyError("FeaturePlan producer must be callable")

    def execute(self, panel: PanelView) -> FeatureBatch:
        result = self.producer(_require_panel(panel))
        if not isinstance(result, FeatureBatch):
            raise StrategyError(
                f"FeaturePlan owner={self.owner} must return FeatureBatch; "
                f"got {type(result).__name__}"
            )
        return result

    def to_dict(self) -> dict[str, str]:
        return {"owner": self.owner, "contract": "feature_plan_v1"}


@dataclass(frozen=True, slots=True)
class DecisionProgram:
    """Web-owned raw decision producer; execution and portfolio state stay external."""

    owner: str
    evaluator: Any

    def __post_init__(self) -> None:
        object.__setattr__(self, "owner", _owner_text(self.owner))
        if not callable(self.evaluator):
            raise StrategyError("DecisionProgram evaluator must be callable")

    def execute(self, panel: PanelView) -> DecisionBatch:
        result = self.evaluator(_require_panel(panel))
        if not isinstance(result, SignalBatch):
            raise StrategyError(
                f"DecisionProgram owner={self.owner} must consume the signal formula as SignalBatch; "
                f"got {type(result).__name__}"
            )
        return DecisionBatch(
            buy_raw=np.asarray(result.buy_raw, dtype=bool),
            sell_raw=np.asarray(result.sell_raw, dtype=bool),
            columns=result.columns,
        )

    def to_dict(self) -> dict[str, str]:
        return {"owner": self.owner, "contract": "decision_program_v1"}


def is_web_strategy_owner(source_path: str | None) -> bool:
    normalized = str(source_path or "").replace("\\", "/").casefold()
    return "/web/strategy_library/" in f"/{normalized}"


__all__ = ["DecisionProgram", "FeaturePlan", "is_web_strategy_owner"]
