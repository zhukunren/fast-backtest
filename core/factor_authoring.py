"""Structural service contract for hosts consuming factor authoring."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol


class FactorAuthoring(Protocol):
    def list_templates(self, repo_root: Path) -> list[dict[str, Any]]: ...

    def scaffold_from_template(
        self,
        template_name: str,
        output_name: str,
        *,
        repo_root: Path,
        overrides: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...

    def compare_factor_definitions(
        self, modules: list[str], *, repo_root: Path,
    ) -> dict[str, Any]: ...
