"""One admitted Web execution plan owns sandbox roles and their reservation."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import TYPE_CHECKING

from core.exceptions import DataValidationError
from web.tasks.backtest_queue import WebWorkerSettings

if TYPE_CHECKING:
    from backtest.engines.contracts import ResolvedExecution


@dataclass(frozen=True, slots=True)
class StrategyExecutionPlan:
    execution: ResolvedExecution
    isolated: bool

    def __post_init__(self) -> None:
        if type(self.isolated) is not bool:
            raise ValueError("isolation selection must be a boolean")

    @property
    def session_roles(self) -> tuple[str, ...]:
        if not self.isolated or self.execution.decision_source != "strategy":
            return ()
        return ("features", "decision") if self.execution.uses_strategy_weights else ("strategy",)

    def sandbox_memory_bytes(self, per_session_bytes: int) -> int:
        return len(self.session_roles) * per_session_bytes

    def require_request(self, request: dict) -> None:
        mode = str(request.get("run_mode", "curve"))
        engine = request.get("portfolio_engine", "slot_broker")
        if mode != self.execution.run_mode or (mode != "single" and engine != self.execution.engine_id):
            raise DataValidationError("request differs from the admitted execution plan")

    def to_dict(self) -> dict:
        return {
            "execution": self.execution.to_dict(),
            "isolated": self.isolated,
            "session_roles": list(self.session_roles),
        }

    @classmethod
    def verify_transfer(cls, payload: object, *, execution: ResolvedExecution, isolated: bool) -> StrategyExecutionPlan:
        from backtest.engines.contracts import ResolvedExecution

        expected = cls(execution, isolated)
        if not isinstance(payload, dict) or set(payload) != {"execution", "isolated", "session_roles"}:
            raise DataValidationError("worker execution plan has an invalid field set")
        if type(payload["isolated"]) is not bool or not isinstance(payload["execution"], dict):
            raise DataValidationError("worker execution plan has invalid value types")
        if ResolvedExecution.from_dict(payload["execution"]) != execution or payload != expected.to_dict():
            raise DataValidationError("worker execution plan differs from the local policy declaration")
        return expected


@dataclass(frozen=True)
class CodexWorkerSettings(WebWorkerSettings):
    execution_plan: StrategyExecutionPlan = field(kw_only=True)

    @classmethod
    def bind(cls, settings: WebWorkerSettings, plan: StrategyExecutionPlan) -> CodexWorkerSettings:
        return cls(
            **{item.name: getattr(settings, item.name) for item in fields(WebWorkerSettings)}, execution_plan=plan
        )
