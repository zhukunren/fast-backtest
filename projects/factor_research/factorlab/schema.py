from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class FactorEvaluationRequest:
    factor_ref: str
    start_time: str
    end_time: str
    horizons: tuple[int, ...] = (1, 5, 10, 20)
    quantiles: int = 5
    min_cross_section_size: int = 5
    max_stocks: int = 0
    output_dir: str = ""
    register: bool = False
    neutralize_size: bool = False
    neutralize_industry: bool = False
    train_end_time: str = ""
    validation_end_time: str = ""
    limit_stock_codes: tuple[str, ...] = ()
    n_jobs: int = 0
    preload_prices: bool = False
    progress: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class FactorRegistryEntry:
    created_at: str
    factor_ref: str
    factor_name: str
    source_path: str
    code_sha256: str
    summary: dict[str, Any]
    passed_quality_gates: bool
    failures: tuple[str, ...] = ()
    artifacts: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "created_at": self.created_at,
            "factor_ref": self.factor_ref,
            "factor_name": self.factor_name,
            "source_path": self.source_path,
            "code_sha256": self.code_sha256,
            "summary": self.summary,
            "passed_quality_gates": self.passed_quality_gates,
            "failures": list(self.failures),
            "artifacts": self.artifacts,
        }


@dataclass(frozen=True)
class FactorEvaluationResult:
    summary: dict[str, Any]
    run_dir: Path
    artifacts: dict[str, Path]
    registry_entry: FactorRegistryEntry | None = None

    def to_dict(self) -> dict[str, Any]:
        out = {
            "summary": self.summary,
            "run_dir": str(self.run_dir),
            "artifacts": {key: str(value) for key, value in self.artifacts.items()},
        }
        if self.registry_entry is not None:
            out["registry_entry"] = self.registry_entry.to_dict()
        return out
