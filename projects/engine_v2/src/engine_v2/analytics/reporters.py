"""Default analytics policy for the minimal V2 pipeline."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Mapping

from .diagnostics import build_diagnostics_payload

if TYPE_CHECKING:
    from engine_v2.api.models import RunResult


@dataclass(frozen=True, slots=True)
class DefaultAnalyticsPolicy:
    """Build a compact diagnostics payload from a completed run."""

    extra_metadata: Mapping[str, Any] | None = None

    def build_diagnostics(self, *, result: RunResult) -> Mapping[str, Any]:
        payload = dict(build_diagnostics_payload(result=result))
        if self.extra_metadata:
            payload.update(dict(self.extra_metadata))
        return payload


__all__ = ["DefaultAnalyticsPolicy"]
