"""Project-level real backtest acceptance matrix.

This wraps the existing V2 real acceptance runner and adds project dimensions
that matter for day-to-day quality gates: strategy set and panel source mode.
"""
from __future__ import annotations

import argparse
import json
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Mapping

from tools.v2_acceptance_support import DEFAULT_ENGINES, DEFAULT_WINDOWS, iso_now, parse_engines, parse_windows, write_json
from tools.v2_real_acceptance_matrix import matrix_exit_code, run_matrix as run_engine_matrix


DEFAULT_STRATEGIES = (
    str(Path("strategies") / "generated" / "codex_2024_2026_qualified_reclaim_chase.py"),
)
DEFAULT_PANEL_SOURCES = ("off",)


@contextmanager
def _panel_env(source: str) -> Iterable[None]:
    old_value = os.environ.get("PRICE_PANEL_SOURCE")
    source = str(source or "").strip()
    if source:
        os.environ["PRICE_PANEL_SOURCE"] = source
    else:
        os.environ.pop("PRICE_PANEL_SOURCE", None)
    try:
        yield
    finally:
        if old_value is None:
            os.environ.pop("PRICE_PANEL_SOURCE", None)
        else:
            os.environ["PRICE_PANEL_SOURCE"] = old_value


def _parse_csv(raw: str, *, default: tuple[str, ...]) -> tuple[str, ...]:
    values = tuple(part.strip() for part in str(raw or "").split(",") if part.strip())
    return values or default


def _summarize(payloads: list[Mapping[str, Any]]) -> dict[str, Any]:
    summaries = [payload.get("summary") for payload in payloads if isinstance(payload.get("summary"), Mapping)]
    keys = (
        "case_count",
        "completed_pairs",
        "v2_only_completed",
        "within_tolerance",
        "semantic_gaps",
        "v2_blockers",
        "v1_control_blockers",
        "engine_failures",
        "incomplete_matrix",
    )
    out = {key: sum(int(summary.get(key, 0) or 0) for summary in summaries) for key in keys}
    out["matrix_count"] = len(payloads)
    return out


def project_matrix_exit_code(summary: Mapping[str, Any]) -> int:
    return matrix_exit_code(summary)


def run_project_matrix(
    *,
    strategies: tuple[str, ...],
    windows: tuple[tuple[str, str], ...],
    engines: tuple[str, ...],
    panel_sources: tuple[str, ...],
    output_dir: Path,
    verbose: bool = False,
    net_value_tolerance: float = 1e-6,
    max_drawdown_tolerance: float = 1e-6,
    trade_count_tolerance: float = 0.0,
    v2_rule_module: str = "",
) -> dict[str, Any]:
    output_dir = Path(output_dir).resolve()
    matrices: list[dict[str, Any]] = []
    for strategy in strategies:
        for panel_source in panel_sources:
            matrix_output_dir = output_dir / Path(strategy).stem / f"panel_{panel_source or 'default'}"
            with _panel_env(panel_source):
                matrix = run_engine_matrix(
                    strategy=strategy,
                    windows=windows,
                    engines=engines,
                    output_dir=matrix_output_dir,
                    verbose=verbose,
                    net_value_tolerance=net_value_tolerance,
                    max_drawdown_tolerance=max_drawdown_tolerance,
                    trade_count_tolerance=trade_count_tolerance,
                    v2_rule_module=v2_rule_module,
                )
            matrix["panel_source"] = panel_source
            matrices.append(matrix)
    return {
        "artifact_type": "real_backtest_acceptance_matrix",
        "schema_version": 1,
        "generated_at": iso_now(),
        "strategies": list(strategies),
        "windows": [{"start_time": start, "end_time": end} for start, end in windows],
        "engines": list(engines),
        "panel_sources": list(panel_sources),
        "summary": _summarize(matrices),
        "matrices": matrices,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run a project-level real backtest acceptance matrix.")
    parser.add_argument(
        "--strategy",
        action="append",
        default=[],
        help="Repeatable strategy module/path. Defaults to a fixed real generated strategy.",
    )
    parser.add_argument(
        "--window",
        action="append",
        default=[],
        help="Repeatable window in YYYYMMDD:YYYYMMDD form. Defaults to the documented acceptance windows.",
    )
    parser.add_argument("--engines", default=",".join(DEFAULT_ENGINES), help="Comma-separated engines, e.g. v2 or v2,v1.")
    parser.add_argument(
        "--panel-sources",
        default=",".join(DEFAULT_PANEL_SOURCES),
        help="Comma-separated PRICE_PANEL_SOURCE values to test, e.g. off,parquet.",
    )
    parser.add_argument("--output-dir", default="output/tools/real_backtest_acceptance", help="Case output root.")
    parser.add_argument("--json-out", default="", help="Optional report path.")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--net-value-tolerance", type=float, default=1e-6)
    parser.add_argument("--max-drawdown-tolerance", type=float, default=1e-6)
    parser.add_argument("--trade-count-tolerance", type=float, default=0.0)
    parser.add_argument("--v2-rule-module", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    strategies = tuple(str(path).strip() for path in args.strategy if str(path).strip()) or DEFAULT_STRATEGIES
    windows = parse_windows(args.window)
    engines = parse_engines(args.engines)
    panel_sources = _parse_csv(args.panel_sources, default=DEFAULT_PANEL_SOURCES)
    output_dir = Path(args.output_dir)
    payload = run_project_matrix(
        strategies=strategies,
        windows=windows,
        engines=engines,
        panel_sources=panel_sources,
        output_dir=output_dir,
        verbose=bool(args.verbose),
        net_value_tolerance=float(args.net_value_tolerance),
        max_drawdown_tolerance=float(args.max_drawdown_tolerance),
        trade_count_tolerance=float(args.trade_count_tolerance),
        v2_rule_module=str(args.v2_rule_module or ""),
    )
    json_out = Path(args.json_out) if str(args.json_out or "").strip() else output_dir / "real_backtest_acceptance_matrix.json"
    write_json(json_out, payload)
    print(f"[real-matrix] report={json_out}")
    print(json.dumps(payload["summary"], ensure_ascii=True, sort_keys=True))
    return project_matrix_exit_code(payload["summary"])


if __name__ == "__main__":
    raise SystemExit(main())
