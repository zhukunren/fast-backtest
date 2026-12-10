"""Append-only trajectory records for reproducible search analysis."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

MODIFICATION_TYPES = frozenset(
    {
        "PARAMETER",
        "FEATURE",
        "ENTRY_LOGIC",
        "EXIT_LOGIC",
        "RISK_CONTROL",
        "POSITION_SIZING",
        "SIMPLIFICATION",
        "OTHER",
        "INVALID",
        "NONE",
    }
)
STATUSES = frozenset({"generated", "evaluated", "invalid", "timeout", "failed"})


class TrajectoryError(ValueError):
    """Raised when a trajectory event is incomplete or malformed."""


def _text(value: Any, field: str) -> str:
    result = str(value or "").strip()
    if not result:
        raise TrajectoryError(f"{field} must not be blank")
    return result


@dataclass(frozen=True, slots=True)
class TrajectoryEvent:
    experiment_id: str
    objective_id: str
    run_id: str
    iteration: int
    condition: str
    budget: int
    strategy_version: str
    parent_strategy: str
    dataset_version: str
    universe_version: str
    llm_model: str
    llm_version: str
    prompt_version: str
    metrics: dict[str, Any]
    constraint_status: str
    modification_type: str
    execution_time_sec: float
    token_cost: float | None
    status: str
    seed: int
    api_request_id: str = ""
    strategy_hash: str = ""
    llm_api_date: str = ""
    sampling: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "TrajectoryEvent":
        if not isinstance(value, Mapping):
            raise TrajectoryError("trajectory event must be an object")
        required = (
            "experiment_id",
            "objective_id",
            "run_id",
            "condition",
            "strategy_version",
            "parent_strategy",
            "dataset_version",
            "universe_version",
            "llm_model",
            "llm_version",
            "prompt_version",
            "constraint_status",
            "modification_type",
            "status",
        )
        fields = {field: _text(value.get(field), field) for field in required}
        try:
            iteration = int(value.get("iteration"))
            budget = int(value.get("budget"))
            seed = int(value.get("seed"))
            execution_time = float(value.get("execution_time_sec"))
        except (TypeError, ValueError) as exc:
            raise TrajectoryError("iteration, budget, seed, and execution_time_sec are invalid") from exc
        if iteration < 0 or budget <= 0 or execution_time < 0.0:
            raise TrajectoryError("iteration/budget/execution_time_sec contain invalid values")
        modification_type = fields["modification_type"].upper()
        status = fields["status"].lower()
        if modification_type not in MODIFICATION_TYPES:
            raise TrajectoryError(f"unsupported modification_type: {modification_type}")
        if status not in STATUSES:
            raise TrajectoryError(f"unsupported trajectory status: {status}")
        fields["modification_type"] = modification_type
        fields["status"] = status
        strategy_hash = str(value.get("strategy_hash") or fields["strategy_version"]).strip()
        llm_api_date = str(value.get("llm_api_date") or "").strip()
        sampling = value.get("sampling")
        if sampling is None:
            sampling = {}
        if not isinstance(sampling, Mapping):
            raise TrajectoryError("sampling must be an object")
        metrics = value.get("metrics")
        if not isinstance(metrics, Mapping):
            raise TrajectoryError("metrics must be an object")
        token_cost = value.get("token_cost")
        if token_cost is not None:
            try:
                token_cost = float(token_cost)
            except (TypeError, ValueError) as exc:
                raise TrajectoryError("token_cost must be numeric or null") from exc
            if token_cost < 0.0:
                raise TrajectoryError("token_cost must be non-negative")
        return cls(
            **fields,
            iteration=iteration,
            budget=budget,
            metrics={str(key): item for key, item in metrics.items()},
            execution_time_sec=execution_time,
            token_cost=token_cost,
            seed=seed,
            api_request_id=str(value.get("api_request_id") or "").strip(),
            strategy_hash=strategy_hash,
            llm_api_date=llm_api_date,
            sampling={str(key): item for key, item in sampling.items()},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "experiment_id": self.experiment_id,
            "objective_id": self.objective_id,
            "run_id": self.run_id,
            "iteration": self.iteration,
            "condition": self.condition,
            "budget": self.budget,
            "strategy_version": self.strategy_version,
            "parent_strategy": self.parent_strategy,
            "dataset_version": self.dataset_version,
            "universe_version": self.universe_version,
            "llm_model": self.llm_model,
            "llm_version": self.llm_version,
            "prompt_version": self.prompt_version,
            "metrics": dict(self.metrics),
            "constraint_status": self.constraint_status,
            "modification_type": self.modification_type,
            "execution_time_sec": self.execution_time_sec,
            "token_cost": self.token_cost,
            "status": self.status,
            "seed": self.seed,
            "api_request_id": self.api_request_id,
            "strategy_hash": self.strategy_hash,
            "llm_api_date": self.llm_api_date,
            "sampling": dict(self.sampling),
        }


class TrajectoryWriter:
    """Write one normalized event per line without rewriting prior evidence."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, event: TrajectoryEvent | Mapping[str, Any]) -> TrajectoryEvent:
        resolved = event if isinstance(event, TrajectoryEvent) else TrajectoryEvent.from_mapping(event)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(resolved.to_dict(), ensure_ascii=True, sort_keys=True) + "\n")
        return resolved


__all__ = ["MODIFICATION_TYPES", "TrajectoryError", "TrajectoryEvent", "TrajectoryWriter"]
