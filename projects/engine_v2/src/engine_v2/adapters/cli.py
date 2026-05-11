"""Repo-local CLI adapter for Engine V2 shadow runs."""
from __future__ import annotations

import argparse
from typing import Sequence

from engine_v2.adapters.shadow_case_registry import (
    build_shadow_case_registry,
    get_cached_shadow_case_registry,
    list_shadow_case_ids,
)
from engine_v2.adapters.shadow_contracts import (
    DIFF_CATEGORIES,
    ShadowCase,
    ShadowEvidenceExpectation,
    ShadowExpectation,
    ShadowRunArtifacts,
    ShadowSuiteArtifacts,
    _resolve_shadow_case_selector,
)
from engine_v2.adapters.shadow_runner import (
    DEFAULT_OUTPUT_ROOT,
    ENGINE_MODES,
    _build_shadow_diff,
    _build_shadow_suite_manifest,
    run_shadow_case,
    run_shadow_suite,
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run repo-local Engine V2 shadow cases.")
    parser.add_argument(
        "--case",
        default="all",
        help=(
            "Shadow case id, or selector: 'all', 'cash_runtime_contract', "
            "'portfolio_runtime_contract', 'ledger_runtime_contract', 'execution_runtime_contract', "
            "'control_runtime_contract', 'runtime_contract', 'replace_gate_contract', "
            "'exact_order_cash_runtime_contract', "
            "'exact_order_portfolio_runtime_contract', 'exact_order_execution_runtime_contract', "
            "'exact_order_bridge_contract', "
            "'exact_order_multi_order_contract'."
        ),
    )
    parser.add_argument(
        "--engine",
        choices=ENGINE_MODES,
        default="v2_shadow",
        help="Run V1 only, V2 only, or V1 formal + V2 shadow.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_OUTPUT_ROOT),
        help="Directory used to write per-case JSON artifacts.",
    )
    parser.add_argument(
        "--list-cases",
        action="store_true",
        help="List available fixed shadow case ids and exit.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    registry = get_cached_shadow_case_registry()
    if args.list_cases:
        for case_id in sorted(registry, key=str.casefold):
            print(case_id)
        return 0

    suite = run_shadow_suite(
        case_ids=_resolve_shadow_case_selector(selector=args.case, registry=registry),
        engine_mode=args.engine,
        output_root=args.output_dir,
    )

    exit_code = 0
    for artifacts in suite.runs:
        unexpected_diffs = (
            int(artifacts.shadow_diff["unexpected_diff_count"])
            if artifacts.shadow_diff is not None
            else 0
        )
        print(
            f"[v2_shadow] case={artifacts.case.case_id} mode={artifacts.engine_mode} "
            f"output={artifacts.output_dir} unexpected_diffs={unexpected_diffs}"
        )
        if unexpected_diffs > 0:
            exit_code = 1
    return exit_code


__all__ = [
    "DEFAULT_OUTPUT_ROOT",
    "DIFF_CATEGORIES",
    "ENGINE_MODES",
    "ShadowCase",
    "ShadowEvidenceExpectation",
    "ShadowExpectation",
    "ShadowRunArtifacts",
    "ShadowSuiteArtifacts",
    "build_shadow_case_registry",
    "list_shadow_case_ids",
    "main",
    "run_shadow_case",
    "run_shadow_suite",
]


if __name__ == "__main__":
    raise SystemExit(main())
