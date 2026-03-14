"""LLM client protocol abstraction."""

from __future__ import annotations

from typing import Any, Dict, List, Protocol


class LLMClient(Protocol):
    def chat(
        self,
        messages: List[Dict[str, Any]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 2500,
    ) -> str:
        """Send chat messages and return plain text response."""
        ...
