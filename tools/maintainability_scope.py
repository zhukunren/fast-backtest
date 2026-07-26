from __future__ import annotations

import subprocess
from pathlib import Path, PurePosixPath
from typing import Iterable


STRATEGY_IMPLEMENTATION_EXEMPTION_PATTERNS = (
    "strategy_library/{builtin,custom,generated,validated}/**",
    "web/strategy_library/**/strategy.py",
)
STRATEGY_IMPLEMENTATION_EXEMPTION_REASON = (
    "Concrete strategy implementations are not constrained by file-size or cyclomatic-complexity budgets."
)
_STRATEGY_FAMILIES = frozenset({"builtin", "custom", "generated", "validated"})


def normalize_repo_path(path: str | Path) -> str:
    raw = str(path).replace("\\", "/")
    return PurePosixPath(raw).as_posix().removeprefix("./")


def is_strategy_implementation_path(path: str | Path) -> bool:
    parts = tuple(part.casefold() for part in PurePosixPath(normalize_repo_path(path)).parts)
    if len(parts) >= 3 and parts[0] == "strategy_library" and parts[1] in _STRATEGY_FAMILIES:
        return parts[-1].endswith(".py")
    return (
        len(parts) >= 4
        and parts[0] == "web"
        and parts[1] == "strategy_library"
        and parts[-1] == "strategy.py"
    )


def is_gated_python_path(path: str | Path, *, active_roots: Iterable[str]) -> bool:
    normalized = normalize_repo_path(path)
    parts = PurePosixPath(normalized).parts
    if not parts or parts[0].casefold() not in {root.casefold() for root in active_roots}:
        return False
    lowered = tuple(part.casefold() for part in parts)
    if "__pycache__" in lowered or "node_modules" in lowered or not normalized.casefold().endswith(".py"):
        return False
    return not is_strategy_implementation_path(normalized)


def collect_gated_python_files(root: Path, *, active_roots: Iterable[str]) -> list[Path]:
    active_roots = tuple(active_roots)
    try:
        raw_paths: set[str] = set()
        for command in (
            ["git", "ls-files", "*.py"],
            ["git", "ls-files", "--others", "--exclude-standard", "*.py"],
        ):
            completed = subprocess.run(
                command,
                cwd=str(root),
                capture_output=True,
                text=True,
                check=True,
            )
            raw_paths.update(line.strip() for line in completed.stdout.splitlines() if line.strip())
        paths = [root / raw_path for raw_path in raw_paths]
    except (OSError, subprocess.SubprocessError):
        paths = list(root.rglob("*.py"))

    return sorted(
        (
            path
            for path in paths
            if path.is_file()
            and is_gated_python_path(path.resolve().relative_to(root.resolve()), active_roots=active_roots)
        ),
        key=lambda path: path.resolve().relative_to(root.resolve()).as_posix().casefold(),
    )


def scope_policy() -> dict[str, object]:
    return {
        "strategy_implementation_exemptions": list(STRATEGY_IMPLEMENTATION_EXEMPTION_PATTERNS),
        "reason": STRATEGY_IMPLEMENTATION_EXEMPTION_REASON,
    }
