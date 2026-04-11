"""Placeholder bridge payloads from Engine V3 to Engine V2."""
from __future__ import annotations

from dataclasses import asdict
from typing import Any

from engine_v3.api import ResearchRequest, ResearchResult


class V2BridgePayloadBuilder:
    """Build structured placeholder payloads for future V2 validation calls."""

    def build_request_payload(self, request: ResearchRequest) -> dict[str, Any]:
        return {
            "bridge": "engine_v3_to_v2_placeholder",
            "status": "not_executed",
            "request": asdict(request),
            "strategy_ir": asdict(request.strategy_ir),
            "notes": [
                "This payload is a placeholder planning artifact; it does not execute Engine V2.",
                "Use it to freeze the request shape before implementing a real V2 adapter.",
            ],
        }

    def build_validation_payload(
        self,
        request: ResearchRequest,
        *,
        research_result: ResearchResult | None = None,
    ) -> dict[str, Any]:
        payload = self.build_request_payload(request)
        if research_result is None:
            payload["research_result_summary"] = None
            return payload
        payload["research_result_summary"] = {
            "run_id": research_result.run_id,
            "status": research_result.status,
            "elapsed_sec": research_result.elapsed_sec,
            "metrics": dict(research_result.metrics),
        }
        return payload
