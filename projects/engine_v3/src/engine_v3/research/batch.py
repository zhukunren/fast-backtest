"""Minimal batch research runner for Engine V3 fixture workflows."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from engine_v3.api import ResearchRequest
from engine_v3.compiler import TemplateCompilerPlaceholder
from engine_v3.data import DatasetCatalog

from .engine import FixtureResearchEngine


@dataclass(frozen=True, slots=True)
class BatchTemplateInput:
    template_ref: str
    payload: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class BatchResearchItem:
    template_ref: str
    request_id: str
    strategy_id: str
    template_id: str
    final_net_value: float
    max_drawdown: float
    selected_row_count: int
    num_days: int
    elapsed_sec: float
    status: str

    def as_dict(self, *, rank: int | None = None) -> dict[str, Any]:
        payload = asdict(self)
        if rank is not None:
            payload["rank"] = rank
        return payload


@dataclass(frozen=True, slots=True)
class BatchResearchFailure:
    template_ref: str
    error_type: str
    error_message: str
    strategy_id: str | None = None
    template_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class BatchResearchReport:
    benchmark_id: str
    dataset_id: str
    request_id_prefix: str
    total_templates: int
    completed_count: int
    failed_count: int
    ranked_results: tuple[BatchResearchItem, ...]
    failures: tuple[BatchResearchFailure, ...]

    def as_dict(self, *, top_n: int | None = None) -> dict[str, Any]:
        ranked = [item.as_dict(rank=index) for index, item in enumerate(self.ranked_results, start=1)]
        top_results = ranked if top_n is None else ranked[: max(int(top_n), 0)]
        return {
            "benchmark_id": self.benchmark_id,
            "dataset_id": self.dataset_id,
            "request_id_prefix": self.request_id_prefix,
            "ranking_metric": "final_net_value_desc",
            "total_templates": self.total_templates,
            "completed_count": self.completed_count,
            "failed_count": self.failed_count,
            "ranked_results": ranked,
            "top_results": top_results,
            "failures": [failure.as_dict() for failure in self.failures],
        }


def run_fixture_batch(
    template_inputs: Sequence[BatchTemplateInput],
    *,
    dataset_catalog: DatasetCatalog,
    dataset_id: str,
    start_date: str,
    end_date: str,
    benchmark_id: str,
    forward_return_field: str = "next_ret_1",
    request_id_prefix: str = "fixture_batch",
    project_root: Path | None = None,
) -> BatchResearchReport:
    compiler = TemplateCompilerPlaceholder()
    engine = FixtureResearchEngine()
    results: list[BatchResearchItem] = []
    failures: list[BatchResearchFailure] = []

    for index, template_input in enumerate(template_inputs, start=1):
        template_ref = str(template_input.template_ref or "").strip() or f"template_{index:03d}"
        payload = dict(template_input.payload)
        strategy_id = str(payload.get("strategy_id") or "").strip() or None
        template_id = str(payload.get("template_id") or "").strip() or None
        request_id = f"{request_id_prefix}_{index:03d}"
        try:
            strategy_ir = compiler.compile_mapping(payload)
            request = ResearchRequest(
                request_id=request_id,
                strategy_ir=strategy_ir,
                dataset_id=dataset_id,
                start_date=start_date,
                end_date=end_date,
                benchmark_id=benchmark_id,
                metadata={"forward_return_field": forward_return_field},
            )
            result = engine.run(request, dataset_catalog=dataset_catalog, project_root=project_root)
            results.append(
                BatchResearchItem(
                    template_ref=template_ref,
                    request_id=request_id,
                    strategy_id=strategy_ir.strategy_id,
                    template_id=strategy_ir.template_id,
                    final_net_value=float(result.metrics.get("final_net_value", 0.0)),
                    max_drawdown=float(result.metrics.get("max_drawdown", 0.0)),
                    selected_row_count=int(result.metrics.get("selected_row_count", 0)),
                    num_days=int(result.metrics.get("num_days", 0)),
                    elapsed_sec=float(result.elapsed_sec),
                    status=result.status,
                )
            )
        except Exception as exc:
            failures.append(
                BatchResearchFailure(
                    template_ref=template_ref,
                    error_type=type(exc).__name__,
                    error_message=str(exc),
                    strategy_id=strategy_id,
                    template_id=template_id,
                )
            )

    ranked_results = tuple(
        sorted(
            results,
            key=lambda item: (
                -float(item.final_net_value),
                float(item.max_drawdown),
                str(item.strategy_id),
                str(item.template_ref),
            ),
        )
    )
    return BatchResearchReport(
        benchmark_id=benchmark_id,
        dataset_id=dataset_id,
        request_id_prefix=request_id_prefix,
        total_templates=len(template_inputs),
        completed_count=len(ranked_results),
        failed_count=len(failures),
        ranked_results=ranked_results,
        failures=tuple(failures),
    )
