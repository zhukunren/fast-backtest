"""Minimal template-to-IR compiler placeholder for Engine V3."""
from __future__ import annotations

from dataclasses import asdict
from typing import Any, Mapping

from engine_v3.api import StrategyIR
from engine_v3.template import TemplateSpec


class TemplateCompilerPlaceholder:
    """Compile the minimal TemplateSpec surface into StrategyIR."""

    def compile(self, spec: TemplateSpec) -> StrategyIR:
        if spec is None:
            raise ValueError("spec must be provided.")
        metadata = dict(spec.metadata)
        metadata.setdefault("template_id", spec.template_id)
        metadata.setdefault("template_version", spec.template_version)
        metadata.setdefault("compiler", "TemplateCompilerPlaceholder")
        return StrategyIR(
            strategy_id=spec.strategy_id,
            template_id=spec.template_id,
            template_version=spec.template_version,
            universe_id=spec.universe_id,
            feature_fields=spec.feature_fields,
            filter_expressions=spec.filter_expressions,
            score_expression=spec.score_expression,
            top_k=spec.top_k,
            rebalance_calendar=spec.rebalance_calendar,
            metadata=metadata,
        )

    def compile_mapping(self, mapping: Mapping[str, Any]) -> StrategyIR:
        payload = dict(mapping)
        spec = TemplateSpec(
            template_id=payload.get("template_id", ""),
            template_version=payload.get("template_version", ""),
            strategy_id=payload.get("strategy_id", ""),
            universe_id=payload.get("universe_id", ""),
            feature_fields=tuple(payload.get("feature_fields", ()) or ()),
            filter_expressions=tuple(payload.get("filter_expressions", ()) or ()),
            score_expression=payload.get("score_expression", ""),
            top_k=int(payload.get("top_k", 0) or 0),
            rebalance_calendar=payload.get("rebalance_calendar", "daily"),
            metadata=payload.get("metadata", {}),
        )
        return self.compile(spec)

    def dry_run(self, mapping: Mapping[str, Any]) -> dict[str, Any]:
        ir = self.compile_mapping(mapping)
        return {
            "compiler": "TemplateCompilerPlaceholder",
            "strategy_ir": asdict(ir),
        }

