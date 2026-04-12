"""Minimal fixture-backed research engine for Engine V3."""
from __future__ import annotations

from dataclasses import asdict
from time import perf_counter
from typing import Any

from engine_v3.api import ResearchRequest, ResearchResult
from engine_v3.data import DatasetCatalog, build_tabular_panel, load_tabular_dataset

from .expression import evaluate_expression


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

        net_value = 1.0
        net_values: list[float] = []
        day_summaries: list[dict[str, Any]] = []
        total_selected = 0
        for trade_date, day_rows in panel.iter_days():
            candidates: list[dict[str, Any]] = []
            for row in day_rows:
                passed = True
                for expression in request.strategy_ir.filter_expressions:
                    if not bool(evaluate_expression(expression, row)):
                        passed = False
                        break
                if not passed:
                    continue
                score = float(evaluate_expression(request.strategy_ir.score_expression, row))
                enriched = dict(row)
                enriched["score"] = score
                candidates.append(enriched)
            candidates.sort(key=lambda row: (-float(row["score"]), str(row.get("stock_code") or "")))
            selected = candidates[: request.strategy_ir.top_k]
            total_selected += len(selected)
            if selected:
                day_return = sum(float(row[forward_return_field]) for row in selected) / len(selected)
            else:
                day_return = 0.0
            net_value *= 1.0 + day_return
            net_values.append(net_value)
            day_summaries.append(
                {
                    "trade_date": trade_date,
                    "selected_count": len(selected),
                    "day_return": day_return,
                    "top_stock_codes": [str(row.get("stock_code") or "") for row in selected],
                }
            )

        elapsed = perf_counter() - started
        max_drawdown = _compute_max_drawdown(net_values)
        metrics = {
            "dataset_id": request.dataset_id,
            "num_days": len(day_summaries),
            "selected_row_count": total_selected,
            "final_net_value": net_value,
            "cum_return": net_value - 1.0,
            "max_drawdown": max_drawdown,
        }
        diagnostics = {
            "dataset_fields": list(panel.fields),
            "trade_dates": list(panel.trade_dates),
            "forward_return_field": forward_return_field,
            "days": day_summaries,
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
