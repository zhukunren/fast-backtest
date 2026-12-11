"""Discover current Web owners while retaining the frozen migration comparisons."""

from __future__ import annotations

import ast
import configparser
import json
import re
from dataclasses import dataclass
from pathlib import Path

from core.strategy_catalog import (
    STRATEGY_FAMILIES,
    research_strategy_sources,
    resolve_profile_source,
    strategy_module_from_path,
)

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class WebStrategyCase:
    name: str
    module: str
    source: Path
    engine: str


def discover_web_strategy_cases(
    root: Path = ROOT, *, include_target_weight: bool = False
) -> tuple[WebStrategyCase, ...]:
    cases: list[WebStrategyCase] = []
    config_paths = sorted(
        (root / "strategy_library" / "published").glob("*/config.ini"), key=lambda path: str(path).casefold()
    )
    for config_path in config_paths:
        parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
        with config_path.open(encoding="utf-8") as handle:
            parser.read_file(handle)
        configured_module = parser.get("strategy", "module", fallback="").strip()
        source = resolve_profile_source(config_path.parent, configured_module, library=root / "strategy_library")
        if source is None:
            raise ValueError(f"{config_path}: strategy.module must resolve to an owned Python source")
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        if not any(isinstance(node, ast.ClassDef) and node.name == "Strategy" for node in tree.body):
            raise ValueError(f"{source}: missing Strategy class")
        engine = parser.get("portfolio", "engine", fallback="slot_broker").strip().casefold()
        if include_target_weight or engine != "target_weight":
            cases.append(
                WebStrategyCase(
                    name=config_path.parent.name,
                    module=".".join(source.relative_to(root).with_suffix("").parts),
                    source=source,
                    engine=engine,
                )
            )
    return tuple(cases)


def legacy_web_strategy_pairs(root: Path = ROOT) -> tuple[tuple[str, str], ...]:
    """Use the reviewed historical roster; newly authored owners need no legacy copy."""
    baseline_path = root / "config" / "web_strategy_drift_baseline.json"
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    pairs = []
    for row in baseline["rows"]:
        web_module = ".".join(Path(row["web"]["path"]).with_suffix("").parts)
        legacy_module = ".".join(Path(row["canonical"]["path"]).with_suffix("").parts)
        # Preserve the original panel migration oracle, rather than the separate validated drift reference.
        if row["name"] == "codex_2021_now_star_chinext_3x2":
            legacy_module = "strategy_library.generated.codex_2021_now_star_chinext_3x2"
        pairs.append((web_module, legacy_module))
    if not pairs or len({web for web, _legacy in pairs}) != len(pairs):
        raise ValueError(f"{baseline_path}: historical Web owners must be nonempty and unique")
    return tuple(sorted(pairs, key=lambda pair: pair[0].casefold()))


def assert_web_strategy_inventory(
    cases: tuple[WebStrategyCase, ...], *, root: Path = ROOT, require_frozen_owners: bool = False
) -> None:
    modules = [case.module for case in cases]
    assert modules, "no configured Web strategies discovered"
    assert len({case.name.casefold() for case in cases}) == len(cases), "duplicate Web strategy owners"
    assert all(module.startswith("strategy_library.") for module in modules)
    if require_frozen_owners:
        missing = {web.split(".")[-2] for web, _legacy in legacy_web_strategy_pairs(root)} - {
            case.name for case in cases
        }
        assert not missing, f"historical Web owners missing from active configs: {sorted(missing, key=str.casefold)}"


def all_active_v1_strategy_modules(root: Path = ROOT, *, include_session_drafts: bool = False) -> tuple[str, ...]:
    modules = {case.module for case in discover_web_strategy_cases(root, include_target_weight=True)}
    paths = sorted(
        (p for family in STRATEGY_FAMILIES for p in (root / "strategy_library" / family).glob("*.py")),
        key=lambda path: str(path).casefold(),
    )
    paths.extend(research_strategy_sources(root / "strategy_library"))
    for source_path in sorted(paths, key=lambda path: path.as_posix().casefold()):
        # web.domains.codex.service._paths writes mutable session drafts here, including failed attempts.
        # Installed strategies are independently owned and always included by config discovery above.
        if (
            not include_session_drafts
            and source_path.parent in (root / "strategy_library" / "generated", root / "research" / "strategies")
            and re.fullmatch(r"web_[0-9a-f]{32}", source_path.stem)
        ):
            continue
        tree = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
        if any(isinstance(node, ast.ClassDef) and node.name == "Strategy" for node in tree.body):
            module = strategy_module_from_path(source_path, root)
            assert module is not None, source_path
            modules.add(module)
    return tuple(sorted(modules, key=str.casefold))
