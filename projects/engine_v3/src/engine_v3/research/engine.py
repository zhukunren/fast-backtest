"""Minimal fixture-backed research engine for Engine V3."""
from __future__ import annotations

from dataclasses import asdict
from time import perf_counter
from typing import Any

from engine_v3.api import ResearchRequest, ResearchResult
from engine_v3.data import DatasetCatalog, build_tabular_panel, load_tabular_dataset

from .ranking import run_fixture_ranking


def _compute_max_drawdown(net_values: list[float]) -> float:
    peak = 1.0
    max_drawdown = 0.0
    for value in net_values:
        peak = max(peak, value)
        if peak <= 0:
            continue
        drawdown = 1.0 - (value / peak)
        max_drawdown = max(max_drawdown, drawdown)
    return max_drawdown


class FixtureResearchEngine:
    """Run the minimal TopK research flow on a CSV fixture dataset."""

    def run(
        self,
        request: ResearchRequest,
        *,
        dataset_catalog: DatasetCatalog,
        project_root=None,
    ) -> ResearchResult:
        started = perf_counter()
        dataset_entry = dataset_catalog.require(request.dataset_id)
        dataset = load_tabular_dataset(dataset_entry, project_root=project_root)
        panel = build_tabular_panel(dataset)
        forward_return_field = str(request.metadata.get("forward_return_field") or "next_ret_1").strip()
        ranking_trace = run_fixture_ranking(
            panel,
            request.strategy_ir,
            start_date=request.start_date,
            end_date=request.end_date,
            forward_return_field=forward_return_field,
        )

        net_value = 1.0
        net_values: list[float] = []
        for day in ranking_trace.days:
            net_value *= 1.0 + day.day_return
            net_values.append(net_value)

        elapsed = perf_counter() - started
        max_drawdown = _compute_max_drawdown(net_values)
        metrics = {
            "dataset_id": request.dataset_id,
            "num_days": len(ranking_trace.days),
            "candidate_row_count": ranking_trace.total_candidate_count,
            "passed_row_count": ranking_trace.total_passed_count,
            "selected_row_count": ranking_trace.total_selected_count,
            "final_net_value": net_value,
            "cum_return": net_value - 1.0,
            "max_drawdown": max_drawdown,
        }
        diagnostics = {
            "dataset_fields": list(panel.fields),
            "trade_dates": list(ranking_trace.trade_dates),
            "forward_return_field": forward_return_field,
            "days": [day.as_dict() for day in ranking_trace.days],
        }
        return ResearchResult(
            run_id=f"fixture_{request.request_id}",
            request=request,
            status="completed",
            elapsed_sec=elapsed,
            metrics=metrics,
            diagnostics=diagnostics,
            artifact_paths={},
        )

    def dry_run(self, request: ResearchRequest) -> dict[str, Any]:
        return {
            "engine": "FixtureResearchEngine",
            "request": asdict(request),
        }
