"""Capability-led authoring briefs and evidence-based batch coverage."""

from __future__ import annotations

import json
import math
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from .behavior import Diversity
from .engine import authoring_catalog

_OBSERVED_STAGES = {
    "panel_features": "batch_panel_build_features",
    "panel_signals": "batch_panel_build_signals",
    "cross_section": "batch_panel_cross_section",
}


def coverage(runs=()) -> dict:
    """Stream committed outcomes; declarations never count as observed execution."""
    with closing(Diversity()) as diversity:
        return _coverage(runs, diversity)


def _coverage(runs, diversity):
    totals = Counter()
    configured = Counter()
    observed = Counter()
    methods = Counter()
    owners = set()
    shapes = set()
    run_records = []
    seen = set()
    missing_evidence = 0
    for root in sorted({Path(path).resolve() for path in runs}, key=lambda p: p.as_posix().casefold()):
        connection = sqlite3.connect((root / "run.sqlite").as_uri() + "?mode=ro", uri=True)
        try:
            counts = dict(connection.execute("SELECT state,COUNT(*) FROM tasks GROUP BY state"))
            totals.update(counts)
            manifest = json.loads((root / "run_manifest.json").read_text(encoding="utf-8"))
            identity = manifest["identity"]
            if identity in seen:
                raise ValueError("duplicate run identity; do not count copied result directories twice")
            seen.add(identity)
            run_records.append({"run": str(root), "identity": identity, "counts": counts})
            for (encoded,) in connection.execute(
                "SELECT result_json FROM tasks WHERE result_json IS NOT NULL ORDER BY seq"
            ):
                payload = json.loads(encoded)
                if payload.get("status") not in {"completed", "no_signal"}:
                    continue
                evidence = payload.get("strategy_evidence")
                diversity.add(evidence)
                if not isinstance(evidence, dict):
                    missing_evidence += 1
                    continue
                if evidence.get("source_owner"):
                    owners.add(evidence["source_owner"])
                if evidence.get("formula_shape_id"):
                    shapes.add(evidence["formula_shape_id"])
                configured.update(set(evidence.get("configured_capabilities", [])))
                timings = payload.get("timings_sec", {})
                stages = {
                    name
                    for name, key in _OBSERVED_STAGES.items()
                    if type(timings.get(key)) in {int, float} and math.isfinite(timings[key]) and timings[key] >= 0
                }
                observed.update(stages)
                if "cross_section" in stages:
                    methods.update(set(evidence.get("cross_section_methods", [])))
        finally:
            connection.close()
    diversity_report = diversity.report()
    return {
        "runs": run_records,
        "counts": dict(sorted(totals.items())),
        "source_owner_count": len(owners),
        "formula_shape_count": len(shapes),
        "configured_capability_counts": dict(sorted(configured.items())),
        "observed_stage_counts": dict(sorted(observed.items())),
        "observed_cross_section_method_counts": dict(sorted(methods.items())),
        "completed_rows_without_evidence": missing_evidence,
        "diversity": diversity_report,
        "scope": "committed execution evidence; syntax groups are not economic independence or performance quality",
    }


def authoring_brief(*, profile: Path | None = None, selected=(), runs=()) -> dict:
    catalog = authoring_catalog(profile, selected)
    evidence = coverage(runs)
    configured = set(evidence["configured_capability_counts"])
    available = {item["id"] for item in catalog["capabilities"] if item["availability"] == "available"}
    return {
        "schema_version": 1,
        "catalog": catalog,
        "coverage": evidence,
        "not_yet_configured": sorted(available - configured, key=str.casefold),
        "selection_policy": {
            "method_priority": None,
            "indicator_priority": None,
            "ranking_direction_priority": None,
            "capability_order": "identifier order for lookup only, never a search order",
            "coverage_policy": "review gaps without requiring every strategy to use every capability",
            "limits": "no claim of a uniform distribution over all possible formulas or economic independence",
        },
        "authoring_task": [
            "Read projects/strategy_lab/AUTHORING.md and the full framework capability catalog.",
            "Fix actual data, date window, universe, engine, costs, execution timing and portfolio constraints.",
            "Use neutral scaffold; freely author causal features, entry, exit and ranking from the task and inputs.",
            "Use capabilities in eligibility, priority, exits or market state as justified; no fixed indicator family or direction.",
            "Keep short hypothesis and information-role descriptions; distinguish new formulas from parameter variants.",
            "Check source/compiled requirements, then verify representative real framework execution before expansion.",
            "Generate parameters only after choosing formula structure; group by feature parameters for bounded reuse.",
            "For structural search use BATCH_SPEC schema 2: typed expression rules plus a frozen custom operator library.",
            "Composition count measures unique normalized logic; parameter instances and observed output diversity are separate.",
            "Report candidate counts, source/formula groups, observed stages, cache statistics and full-batch wall time separately.",
        ],
        "ready_for_market_batch": False,
        "readiness_reason": "profile and actual input verification plus authored formulas and representative execution are required",
    }
