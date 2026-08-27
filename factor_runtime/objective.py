"""Fixed qualification objective and Invalid/Unmet/Passed semantics."""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any

from .contracts import FactorMetrics


@dataclass(frozen=True, slots=True)
class QualificationObjective:
    horizon: int | None = None
    min_mean_rank_ic: float | None = None
    min_rank_ic_ir: float | None = None
    min_coverage: float | None = None
    min_mean_long_short: float | None = None
    strict: bool = True

    @property
    def is_diagnostic(self) -> bool:
        return all(
            value is None
            for value in (
                self.min_mean_rank_ic,
                self.min_rank_ic_ir,
                self.min_coverage,
                self.min_mean_long_short,
            )
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "horizon": self.horizon,
            "min_mean_rank_ic": self.min_mean_rank_ic,
            "min_rank_ic_ir": self.min_rank_ic_ir,
            "min_coverage": self.min_coverage,
            "min_mean_long_short": self.min_mean_long_short,
            "strict": self.strict,
        }

    def classify(self, metrics: tuple[FactorMetrics, ...]) -> tuple[str, tuple[str, ...]]:
        if self.is_diagnostic:
            return "Diagnostic", ()
        selected = [metric for metric in metrics if self.horizon is None or metric.horizon == self.horizon]
        if len(selected) != 1:
            return "Invalid", ("qualification horizon is absent from result",)
        metric = selected[0]
        checks: list[tuple[str, float | None, float | None]] = [
            ("mean_rank_ic", metric.mean_rank_ic, self.min_mean_rank_ic),
            ("rank_ic_ir", metric.rank_ic_ir, self.min_rank_ic_ir),
            ("coverage", metric.coverage, self.min_coverage),
            ("mean_long_short", metric.mean_long_short, self.min_mean_long_short),
        ]
        failures: list[str] = []
        for name, actual, threshold in checks:
            if threshold is None:
                continue
            if actual is None or not isfinite(float(actual)):
                failures.append(f"{name}=missing")
                continue
            passed = float(actual) > float(threshold) if self.strict else float(actual) >= float(threshold)
            if not passed:
                failures.append(f"{name}={actual} threshold={threshold}")
        return ("Passed", ()) if not failures else ("Unmet", tuple(failures))


__all__ = ["QualificationObjective"]
