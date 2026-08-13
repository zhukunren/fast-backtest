from __future__ import annotations

import argparse
import copy
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import psutil

from .common import (
    canonical_json_bytes,
    environment_identity,
    sha256_bytes,
    sha256_file,
)
from .final_strategy_replay import normalized_summary
from .longitudinal_search import ROOT, _command, _json_read, _json_write


DEFAULT_PROTOCOL = (
    ROOT
    / "tools"
    / "paper_experiments"
    / "protocol_real_workflow_scaling_20260812.json"
)
DEFAULT_OUTPUT_DIR = (
    ROOT
    / "output"
    / "paper_experiments"
    / "codex_system_validation_20260812"
    / "real_workflow_scaling"
)
REPORT_SCHEMA_VERSION = 1
_REQUIRED_OHLCV = ("open", "high", "low", "close", "volume")


def _replace_option(arguments: Iterable[str], name: str, value: str) -> list[str]:
    items = [str(item) for item in arguments]
    matches = [index for index, item in enumerate(items) if item == name]
    if len(matches) != 1:
        raise ValueError(f"expected exactly one {name} option, found {len(matches)}")
    index = matches[0]
    if index + 1 >= len(items) or items[index + 1].startswith("--"):
        raise ValueError(f"option {name} has no value")
    items[index + 1] = str(value)
    return items


def _window_search_protocol(
    search_protocol: dict[str, Any],
    window: dict[str, Any],
) -> dict[str, Any]:
    result = copy.deepcopy(search_protocol)
    command = result.get("command")
    if not isinstance(command, dict):
        raise ValueError("search protocol has no command object")
    arguments = command.get("arguments_before_overrides")
    if not isinstance(arguments, list):
        raise ValueError("search protocol command has no argument list")
    arguments = _replace_option(arguments, "--start-time", str(window["start_time"]))
    arguments = _replace_option(arguments, "--end-time", str(window["end_time"]))
    command["arguments_before_overrides"] = arguments
    return result


def _process_tree_rss(process: psutil.Process) -> int:
    candidates = [process]
    try:
        candidates.extend(process.children(recursive=True))
    except (psutil.AccessDenied, psutil.NoSuchProcess):
        pass
    total = 0
    for candidate in candidates:
        try:
            total += int(candidate.memory_info().rss)
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            continue
    return total


def _summary_identity_ok(
    summary: dict[str, Any],
    *,
    expected_source_sha256: str,
    expected_universe_count: int,
    expected_universe_hash: str,
) -> bool:
    identity = summary.get("identity") or {}
    universe = summary.get("universe") or {}
    metadata = universe.get("metadata") or {}
    contract = summary.get("contract_check") or {}
    static_check = summary.get("static_check") or {}
    return bool(
        summary.get("ok")
        and str(summary.get("status")) == "completed"
        and identity.get("strategy_source_sha256") == expected_source_sha256
        and int(metadata.get("resolved_count") or 0) == expected_universe_count
        and universe.get("stock_code_hash") == expected_universe_hash
        and contract.get("ok")
        and static_check.get("ok")
    )


def _diagnostic_trade_days(summary: dict[str, Any]) -> int:
    artifacts = summary.get("artifacts") or {}
    raw_path = artifacts.get("diagnostics_path")
    if not raw_path:
        raise ValueError("summary has no diagnostics_path")
    diagnostic = _json_read(Path(str(raw_path)))
    window = diagnostic.get("window")
    if not isinstance(window, dict):
        raise ValueError("diagnostics has no window object")
    value = int(window.get("num_days") or 0)
    if value <= 0:
        raise ValueError("diagnostics has no positive window.num_days")
    return value


def _run_once(
    *,
    search_protocol: dict[str, Any],
    window: dict[str, Any],
    round_number: int,
    run_dir: Path,
    fixed_environment: dict[str, str],
    expected_source_sha256: str,
    expected_universe_count: int,
    expected_universe_hash: str,
) -> dict[str, Any]:
    run_dir.mkdir(parents=True, exist_ok=False)
    output_dir = run_dir / "run_output"
    command = _command(_window_search_protocol(search_protocol, window), output_dir)
    stdout_path = run_dir / "stdout.txt"
    stderr_path = run_dir / "stderr.txt"
    process_environment = dict(os.environ)
    process_environment.update({str(key): str(value) for key, value in fixed_environment.items()})
    peak_rss = 0
    started = time.perf_counter()
    with stdout_path.open("w", encoding="utf-8", newline="") as stdout_handle, stderr_path.open(
        "w", encoding="utf-8", newline=""
    ) as stderr_handle:
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            env=process_environment,
            stdout=stdout_handle,
            stderr=stderr_handle,
            text=True,
            creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0)),
        )
        measured = psutil.Process(process.pid)
        while process.poll() is None:
            peak_rss = max(peak_rss, _process_tree_rss(measured))
            time.sleep(0.05)
        return_code = int(process.wait())
    wall_sec = time.perf_counter() - started
    summary_path = output_dir / "summary.json"
    if return_code != 0 or not summary_path.is_file():
        raise RuntimeError(
            f"scaling run failed return_code={return_code}; see {stderr_path}"
        )
    summary = _json_read(summary_path)
    identity_ok = _summary_identity_ok(
        summary,
        expected_source_sha256=expected_source_sha256,
        expected_universe_count=expected_universe_count,
        expected_universe_hash=expected_universe_hash,
    )
    if not identity_ok:
        raise RuntimeError(f"scaling run identity or contract check failed: {summary_path}")
    normalized = normalized_summary(summary)
    digest = sha256_bytes(canonical_json_bytes(normalized))
    metrics = summary.get("metrics") or {}
    stage_timings = metrics.get("stage_timings_sec") or {}
    result = {
        "window_id": str(window["id"]),
        "round": int(round_number),
        "return_code": return_code,
        "wall_sec": wall_sec,
        "process_tree_peak_rss_bytes": peak_rss,
        "summary_duration_sec": float(metrics.get("duration_sec") or 0.0),
        "target_trade_days": _diagnostic_trade_days(summary),
        "stage_timings_sec": {
            str(key): float(value)
            for key, value in sorted(stage_timings.items(), key=lambda item: str(item[0]).casefold())
        },
        "normalized_digest": digest,
        "normalized_summary": normalized,
        "summary_sha256": sha256_file(summary_path),
        "identity_ok": identity_ok,
        "command": command,
    }
    _json_write(run_dir / "normalized_summary.json", normalized)
    _json_write(run_dir / "result.json", result)
    return result


def _arrow_timestamp(value: str):
    import pyarrow as pa

    parsed = datetime.strptime(str(value), "%Y%m%d")
    return pa.scalar(parsed, type=pa.timestamp("ns"))


def count_valid_quote_rows(
    panel_path: Path,
    *,
    stock_codes: Iterable[str],
    start_time: str,
    end_time: str,
) -> int:
    import pyarrow.dataset as ds

    codes = sorted({str(code) for code in stock_codes}, key=str.casefold)
    if not codes:
        raise ValueError("stock_codes must not be empty")
    dataset = ds.dataset(str(panel_path), format="parquet")
    expression = (
        ds.field("stock_code").isin(codes)
        & (ds.field("trade_date") >= _arrow_timestamp(start_time))
        & (ds.field("trade_date") <= _arrow_timestamp(end_time))
    )
    for column in _REQUIRED_OHLCV:
        field = ds.field(column)
        expression = expression & field.is_valid() & ~field.is_nan()
    return int(dataset.count_rows(filter=expression))


def _describe(values: Iterable[float]) -> dict[str, float | int | None]:
    clean = [float(value) for value in values]
    if not clean:
        return {"count": 0, "median": None, "minimum": None, "maximum": None}
    return {
        "count": len(clean),
        "median": float(statistics.median(clean)),
        "minimum": float(min(clean)),
        "maximum": float(max(clean)),
    }


def summarize_window_runs(
    runs: list[dict[str, Any]],
    *,
    target_quote_rows: int,
    context_quote_rows: int,
) -> dict[str, Any]:
    stage_names = sorted(
        {
            str(name)
            for run in runs
            for name in (run.get("stage_timings_sec") or {})
        },
        key=str.casefold,
    )
    digests = sorted({str(run["normalized_digest"]) for run in runs}, key=str.casefold)
    wall_values = [float(run["wall_sec"]) for run in runs]
    rss_values = [float(run["process_tree_peak_rss_bytes"]) for run in runs]
    return {
        "repeat_count": len(runs),
        "exact_digest_count": len(digests),
        "normalized_digests": digests,
        "target_quote_rows": int(target_quote_rows),
        "context_quote_rows": int(context_quote_rows),
        "target_trade_days": sorted(
            {int(run["target_trade_days"]) for run in runs}
        ),
        "wall_sec": _describe(wall_values),
        "process_tree_peak_rss_bytes": _describe(rss_values),
        "summary_duration_sec": _describe(
            float(run["summary_duration_sec"]) for run in runs
        ),
        "target_quote_rows_per_wall_sec": _describe(
            target_quote_rows / value for value in wall_values
        ),
        "context_quote_rows_per_wall_sec": _describe(
            context_quote_rows / value for value in wall_values
        ),
        "stage_timings_sec": {
            name: _describe(
                float((run.get("stage_timings_sec") or {}).get(name, 0.0))
                for run in runs
            )
            for name in stage_names
        },
    }


def _load_and_validate_inputs(protocol_path: Path) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    protocol = _json_read(protocol_path)
    parents = protocol["parent_evidence"]
    search_path = ROOT / str(parents["search_protocol"])
    validation_path = ROOT / str(parents["validation_protocol"])
    first_passage_path = ROOT / str(parents["first_passage_record"])
    for path, expected in (
        (search_path, parents["search_protocol_sha256"]),
        (validation_path, parents["validation_protocol_sha256"]),
        (first_passage_path, parents["first_passage_record_sha256"]),
    ):
        if sha256_file(path) != str(expected):
            raise ValueError(f"frozen parent hash differs: {path}")
    frozen_strategy = protocol["frozen_strategy"]
    strategy_path = ROOT / str(frozen_strategy["path"])
    if sha256_file(strategy_path) != str(frozen_strategy["source_sha256"]):
        raise ValueError("frozen strategy source hash differs")
    data = protocol["data_and_universe"]
    panel_path = ROOT / str(data["panel_path"])
    if sha256_file(panel_path) != str(data["panel_sha256"]):
        raise ValueError("frozen panel hash differs")
    first_passage = _json_read(first_passage_path)
    summary = first_passage.get("summary") or {}
    universe = summary.get("universe") or {}
    stock_codes = [str(code) for code in universe.get("stock_code_list") or []]
    if len(stock_codes) != int(data["universe_count"]):
        raise ValueError("first-passage universe count differs")
    if universe.get("stock_code_hash") != data["universe_stock_code_hash"]:
        raise ValueError("first-passage universe hash differs")
    return protocol, _json_read(search_path), stock_codes


def run_real_workflow_scaling(
    *,
    protocol_path: Path,
    output_dir: Path,
) -> dict[str, Any]:
    protocol_path = protocol_path.resolve()
    protocol, search_protocol, stock_codes = _load_and_validate_inputs(protocol_path)
    measurement = protocol["measurement"]
    windows = {
        str(window["id"]): window for window in measurement["windows"]
    }
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=False)
    frozen_strategy = protocol["frozen_strategy"]
    data = protocol["data_and_universe"]
    runs: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    for round_number, order in enumerate(measurement["round_orders"], start=1):
        for sequence, window_id in enumerate(order, start=1):
            window = windows[str(window_id)]
            run_dir = output_dir / f"round_{round_number:02d}" / str(window_id)
            try:
                result = _run_once(
                    search_protocol=search_protocol,
                    window=window,
                    round_number=round_number,
                    run_dir=run_dir,
                    fixed_environment=measurement["thread_environment"],
                    expected_source_sha256=str(frozen_strategy["source_sha256"]),
                    expected_universe_count=int(data["universe_count"]),
                    expected_universe_hash=str(data["universe_stock_code_hash"]),
                )
                result["sequence_in_round"] = sequence
                runs.append(result)
            except Exception as exc:
                failures.append(
                    {
                        "round": round_number,
                        "window_id": str(window_id),
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    }
                )
                break
        if failures:
            break

    row_counts: dict[str, dict[str, int]] = {}
    if not failures:
        panel_path = ROOT / str(data["panel_path"])
        for window_id, window in windows.items():
            row_counts[window_id] = {
                "target_quote_rows": count_valid_quote_rows(
                    panel_path,
                    stock_codes=stock_codes,
                    start_time=str(window["start_time"]),
                    end_time=str(window["end_time"]),
                ),
                "context_quote_rows": count_valid_quote_rows(
                    panel_path,
                    stock_codes=stock_codes,
                    start_time=str(window["context_start_time"]),
                    end_time=str(window["context_end_time"]),
                ),
            }

    grouped = {
        window_id: [run for run in runs if run["window_id"] == window_id]
        for window_id in windows
    }
    summaries = {
        window_id: summarize_window_runs(
            grouped[window_id],
            target_quote_rows=row_counts[window_id]["target_quote_rows"],
            context_quote_rows=row_counts[window_id]["context_quote_rows"],
        )
        for window_id in windows
        if window_id in row_counts
    }
    expected_repeats = int(measurement["repeats_per_window"])
    full_window_id = "W5_2021_2025"
    first_passage = _json_read(
        ROOT / str(protocol["parent_evidence"]["first_passage_record"])
    )
    baseline_digest = sha256_bytes(
        canonical_json_bytes(normalized_summary(first_passage["summary"]))
    )
    full_digests = {
        str(run["normalized_digest"]) for run in grouped.get(full_window_id, [])
    }
    valid = bool(
        not failures
        and len(runs) == expected_repeats * len(windows)
        and all(len(grouped[window_id]) == expected_repeats for window_id in windows)
        and all(summary["exact_digest_count"] == 1 for summary in summaries.values())
        and full_digests == {baseline_digest}
        and all(
            counts["target_quote_rows"] > 0
            and counts["context_quote_rows"] >= counts["target_quote_rows"]
            for counts in row_counts.values()
        )
    )
    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "experiment_id": protocol["experiment_id"],
        "valid": valid,
        "protocol": str(protocol_path),
        "protocol_sha256": sha256_file(protocol_path),
        "strategy_source_sha256": frozen_strategy["source_sha256"],
        "panel_sha256": data["panel_sha256"],
        "expected_run_count": expected_repeats * len(windows),
        "completed_run_count": len(runs),
        "full_window_first_passage_digest": baseline_digest,
        "full_window_matches_first_passage": full_digests == {baseline_digest},
        "row_counts": row_counts,
        "window_summaries": summaries,
        "runs": runs,
        "failures": failures,
        "environment": environment_identity(),
    }
    _json_write(output_dir / "report.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    report = run_real_workflow_scaling(
        protocol_path=args.protocol,
        output_dir=args.output_dir,
    )
    print(
        json.dumps(
            {
                "valid": report["valid"],
                "completed_run_count": report["completed_run_count"],
                "report": str(args.output_dir.resolve() / "report.json"),
            },
            ensure_ascii=True,
            sort_keys=True,
        )
    )
    return 0 if bool(report["valid"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
