"""Factor-only Web read models; no strategy payload union is allowed."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

FACTOR_CLASSIFICATIONS = frozenset({"Invalid", "Unmet", "Passed", "Diagnostic"})


@dataclass(frozen=True, slots=True)
class FactorDescription:
    name: str
    title: str
    family: str
    hypothesis: str
    universe_scope: str
    source_version: str
    source_sha256: str

    def to_dict(self) -> dict[str, str]:
        return {
            "name": self.name,
            "title": self.title,
            "family": self.family,
            "hypothesis": self.hypothesis,
            "universe_scope": self.universe_scope,
            "source_version": self.source_version,
            "source_sha256": self.source_sha256,
        }


@dataclass(frozen=True, slots=True)
class FactorCatalogItem:
    name: str
    title: str
    family: str
    hypothesis: str
    universe_scope: str
    source_version: str
    generation: str
    status: str
    classification: str
    evidence_tier: str
    static_universe_limitation: str
    objective_horizon: int | None
    mean_ic: float | None
    mean_rank_ic: float | None
    ic_ir: float | None
    rank_ic_ir: float | None
    mean_long_short: float | None
    valid_dates: int
    coverage: float | None
    neutralization_state: str
    evaluation_window: Mapping[str, str]
    last_run_time: str
    comparability_digest: str
    diagnostics: tuple[str, ...] = ()
    run_contract_hash: str = ""
    config_canonical_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "family": self.family,
            "hypothesis": self.hypothesis,
            "universe_scope": self.universe_scope,
            "source_version": self.source_version,
            "generation": self.generation,
            "status": self.status,
            "classification": self.classification,
            "evidence_tier": self.evidence_tier,
            "static_universe_limitation": self.static_universe_limitation,
            "objective_horizon": self.objective_horizon,
            "mean_ic": self.mean_ic,
            "mean_rank_ic": self.mean_rank_ic,
            "ic_ir": self.ic_ir,
            "rank_ic_ir": self.rank_ic_ir,
            "mean_long_short": self.mean_long_short,
            "valid_dates": self.valid_dates,
            "coverage": self.coverage,
            "neutralization_state": self.neutralization_state,
            "evaluation_window": dict(self.evaluation_window),
            "last_run_time": self.last_run_time,
            "comparability_digest": self.comparability_digest,
            "diagnostics": list(self.diagnostics),
            "run_contract_hash": self.run_contract_hash,
            "config_canonical_hash": self.config_canonical_hash,
        }


__all__ = ["FACTOR_CLASSIFICATIONS", "FactorCatalogItem", "FactorDescription"]
