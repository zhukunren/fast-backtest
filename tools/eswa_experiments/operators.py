"""Search operators with explicit, comparable candidate semantics."""

from __future__ import annotations

import json
import random
import shlex
import subprocess
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .dsl import DEFAULT_GRAMMAR, StrategyDslSpec, mutate_strategy, sample_strategy, validate_candidate
from .trajectory import MODIFICATION_TYPES


class OperatorError(RuntimeError):
    """Raised when an operator cannot produce a valid DSL candidate."""


@dataclass(frozen=True, slots=True)
class CandidateProposal:
    spec: StrategyDslSpec
    modification_type: str
    parent_strategy: str
    token_cost: float | None = None
    api_request_id: str = ""


def modification_type(parent: StrategyDslSpec | None, child: StrategyDslSpec) -> str:
    if parent is None:
        return "NONE"
    if parent.portfolio_num_j != child.portfolio_num_j or parent.portfolio_num_i != child.portfolio_num_i:
        return "POSITION_SIZING"
    if parent.signal != child.signal or parent.volume_filter != child.volume_filter:
        return "FEATURE"
    if parent.entry_threshold != child.entry_threshold:
        return "ENTRY_LOGIC"
    if parent.exit_threshold != child.exit_threshold:
        return "EXIT_LOGIC"
    if parent.lookback != child.lookback:
        return "PARAMETER"
    return "OTHER"


class SearchOperator:
    """Base class for one candidate per budget unit."""

    def __init__(self, rng: random.Random, grammar: Mapping[str, Any] = DEFAULT_GRAMMAR) -> None:
        self.rng = rng
        self.grammar = grammar
        self.previous: StrategyDslSpec | None = None

    def next_candidate(self, *, iteration: int, feedback: Mapping[str, Any] | None = None) -> CandidateProposal:
        raise NotImplementedError


class RandomSearchOperator(SearchOperator):
    def next_candidate(self, *, iteration: int, feedback: Mapping[str, Any] | None = None) -> CandidateProposal:
        candidate = sample_strategy(self.rng, self.grammar)
        proposal = CandidateProposal(spec=candidate, modification_type="NONE", parent_strategy="ROOT")
        self.previous = candidate
        return proposal


class OneShotOperator(SearchOperator):
    """Independent samples; feedback is deliberately ignored."""

    def next_candidate(self, *, iteration: int, feedback: Mapping[str, Any] | None = None) -> CandidateProposal:
        candidate = sample_strategy(self.rng, self.grammar)
        proposal = CandidateProposal(spec=candidate, modification_type="NONE", parent_strategy="ROOT")
        self.previous = candidate
        return proposal


class IterativeOperator(SearchOperator):
    def next_candidate(self, *, iteration: int, feedback: Mapping[str, Any] | None = None) -> CandidateProposal:
        if self.previous is None:
            candidate = sample_strategy(self.rng, self.grammar)
            proposal = CandidateProposal(spec=candidate, modification_type="NONE", parent_strategy="ROOT")
        else:
            candidate = mutate_strategy(self.previous, self.rng, self.grammar, feedback=feedback)
            proposal = CandidateProposal(
                spec=candidate,
                modification_type=modification_type(self.previous, candidate),
                parent_strategy=self.previous.sha256,
            )
        self.previous = candidate
        return proposal


class EvolutionaryOperator(SearchOperator):
    """Small deterministic mutation-only evolutionary baseline."""

    def __init__(
        self, rng: random.Random, grammar: Mapping[str, Any] = DEFAULT_GRAMMAR, *, population_size: int = 4
    ) -> None:
        super().__init__(rng, grammar)
        if population_size < 2:
            raise OperatorError("population_size must be at least 2")
        self.population_size = population_size
        self.population: list[StrategyDslSpec] = []

    def next_candidate(self, *, iteration: int, feedback: Mapping[str, Any] | None = None) -> CandidateProposal:
        if len(self.population) < self.population_size:
            candidate = sample_strategy(self.rng, self.grammar)
            self.population.append(candidate)
            self.previous = candidate
            return CandidateProposal(spec=candidate, modification_type="NONE", parent_strategy="ROOT")
        ranked = sorted(
            self.population, key=lambda item: float((feedback or {}).get(item.sha256, float("-inf"))), reverse=True
        )
        parent = ranked[0]
        candidate = mutate_strategy(
            parent, self.rng, self.grammar, feedback=feedback if isinstance(feedback, Mapping) else None
        )
        self.population.append(candidate)
        self.population = self.population[-self.population_size :]
        self.previous = candidate
        return CandidateProposal(
            spec=candidate, modification_type=modification_type(parent, candidate), parent_strategy=parent.sha256
        )


class ExternalJsonOperator(SearchOperator):
    """Provider-neutral adapter for an external LLM process.

    The process receives a JSON request on stdin and must return an object with
    a ``strategy`` field containing the frozen DSL mapping. This keeps API
    credentials and provider SDK choices outside the repository.
    """

    def __init__(
        self,
        rng: random.Random,
        grammar: Mapping[str, Any],
        *,
        command: Sequence[str] | str,
        timeout_sec: float = 300.0,
        condition_id: str = "",
    ) -> None:
        super().__init__(rng, grammar)
        if isinstance(command, str):
            command = tuple(shlex.split(command))
        self.command = tuple(str(item) for item in command if str(item).strip())
        if not self.command:
            raise OperatorError("external operator command must not be empty")
        self.timeout_sec = float(timeout_sec)
        self.condition_id = str(condition_id or "").strip()
        if self.timeout_sec <= 0.0:
            raise OperatorError("external operator timeout must be positive")

    def next_candidate(self, *, iteration: int, feedback: Mapping[str, Any] | None = None) -> CandidateProposal:
        request = {
            "iteration": int(iteration),
            "condition": self.condition_id,
            "feedback": dict(feedback or {}),
            "parent_strategy": self.previous.to_dict() if self.previous is not None else None,
            "grammar": dict(self.grammar),
        }
        try:
            completed = subprocess.run(
                list(self.command),
                input=json.dumps(request, ensure_ascii=True, sort_keys=True),
                text=True,
                capture_output=True,
                timeout=self.timeout_sec,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise OperatorError(f"external operator failed to start: {exc}") from exc
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "operator returned non-zero").strip()
            raise OperatorError(f"external operator failed: {detail[:500]}")
        try:
            payload = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise OperatorError("external operator returned invalid JSON") from exc
        if not isinstance(payload, Mapping):
            raise OperatorError("external operator response must be an object")
        candidate = StrategyDslSpec.from_mapping(payload.get("strategy"))
        validate_candidate(candidate, self.grammar)
        declared_modification = str(
            payload.get("modification_type") or modification_type(self.previous, candidate)
        ).upper()
        if declared_modification not in MODIFICATION_TYPES:
            raise OperatorError(f"unsupported modification_type: {declared_modification}")
        token_cost = payload.get("token_cost")
        if token_cost is not None:
            try:
                token_cost = float(token_cost)
            except (TypeError, ValueError) as exc:
                raise OperatorError("token_cost must be numeric or null") from exc
            if token_cost < 0.0:
                raise OperatorError("token_cost must be non-negative")
        request_id = str(payload.get("api_request_id") or "").strip()
        if not request_id:
            raise OperatorError("external operator response must include api_request_id")
        parent = self.previous
        self.previous = candidate
        return CandidateProposal(
            spec=candidate,
            modification_type=declared_modification,
            parent_strategy="ROOT" if parent is None else parent.sha256,
            token_cost=token_cost,
            api_request_id=request_id,
        )


def build_operator(
    operator: str,
    rng: random.Random,
    grammar: Mapping[str, Any] = DEFAULT_GRAMMAR,
    *,
    external_command: Sequence[str] | str | None = None,
    condition_id: str = "",
) -> SearchOperator:
    normalized = str(operator or "").strip().casefold()
    if normalized == "random":
        return RandomSearchOperator(rng, grammar)
    if normalized == "one_shot":
        return OneShotOperator(rng, grammar)
    if normalized == "iterative":
        return IterativeOperator(rng, grammar)
    if normalized == "evolutionary":
        return EvolutionaryOperator(rng, grammar)
    if normalized == "external_llm":
        if external_command is None:
            raise OperatorError("external_llm requires an operator command")
        return ExternalJsonOperator(rng, grammar, command=external_command, condition_id=condition_id)
    raise OperatorError(f"unsupported operator: {operator}")


__all__ = [
    "CandidateProposal",
    "EvolutionaryOperator",
    "ExternalJsonOperator",
    "IterativeOperator",
    "OneShotOperator",
    "OperatorError",
    "RandomSearchOperator",
    "SearchOperator",
    "build_operator",
    "modification_type",
]
