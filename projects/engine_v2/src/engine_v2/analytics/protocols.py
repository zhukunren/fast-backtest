"""Analytics policy protocol for Engine V2."""
from __future__ import annotations

from typing import Any, Mapping, Protocol, TYPE_CHECKING

if TYPE_CHECKING:
    from engine_v2.api.models import RunResult


class AnalyticsPolicy(Protocol):
    """Build diagnostics or secondary views from a run result."""

    def build_diagnostics(self, *, result: "RunResult") -> Mapping[str, Any]: ...
