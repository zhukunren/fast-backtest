from __future__ import annotations

import gc
import json
import math
import os
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import psutil

from backtest.panel_native import ColumnStore, PricePanel, select_topn_rows
from tools.benchmark_v1_financial_digest import (
    compare_financial_snapshots,
    write_financial_snapshot,
)

from .common import (
    ROOT,
    PaperExperimentError,
    environment_identity,
    git_identity,
    load_protocol,
    ratio_stats,
    select_case,
    sha256_bytes,
    write_json,
)
from .synthetic import build_synthetic_panel, generator_identity


PERFORMANCE_REPORT_SCHEMA_VERSION = 1


def _index_output(
    *,
    stock_codes: np.ndarray,
    trade_dates: np.ndarray,
    stock_ids: np.ndarray,
    stock_offsets: np.ndarray,
    date_ids: np.ndarray,
    rows_by_date: np.ndarray,
    date_offsets: np.ndarray,
    next_rows: np.ndarray,
) -> dict[str, pd.DataFrame]:
    return {
        "rows": pd.DataFrame(
            {
                "stock_code": np.asarray(stock_codes, dtype=object),
                "trade_date": np.asarray(trade_dates, dtype="datetime64[ns]"),
                "stock_id": np.asarray(stock_ids, dtype=np.int64),
                "date_id": np.asarray(date_ids, dtype=np.int64),
                "next_row": np.asarray(next_rows, dtype=np.int64),
            }
        ),
        "stock_offsets": pd.DataFrame(
            {"offset": np.asarray(stock_offsets, dtype=np.int64)}
        ),
        "date_order": pd.DataFrame(
            {"row": np.asarray(rows_by_date, dtype=np.int64)}
        ),
        "date_offsets": pd.DataFrame(
            {"offset": np.asarray(date_offsets, dtype=np.int64)}
        ),
    }


def _reference_index(frame: pd.DataFrame) -> dict[str, pd.DataFrame]:
    codes = frame["stock_code"].to_numpy(dtype=object, copy=False)
    dates = frame["trade_date"].to_numpy(dtype="datetime64[ns]", copy=False)
    grouped = frame.groupby("stock_code", sort=False, observed=True)
    stock_ids = grouped.ngroup().to_numpy(dtype=np.int64, copy=False)
    stock_sizes = grouped.size().to_numpy(dtype=np.int64, copy=False)
    stock_offsets = np.concatenate(
        (np.array([0], dtype=np.int64), np.cumsum(stock_sizes, dtype=np.int64))
    )
    row_series = pd.Series(np.arange(len(frame), dtype=np.int64), index=frame.index)
    next_rows = (
        row_series.groupby(frame["stock_code"], sort=False)
        .shift(-1)
        .fillna(-1)
        .to_numpy(dtype=np.int64, copy=False)
    )
    unique_dates = np.unique(dates)
    date_ids = np.searchsorted(unique_dates, dates).astype(np.int64, copy=False)
    rows_by_date = np.argsort(date_ids, kind="stable").astype(np.int64, copy=False)
    date_counts = np.bincount(date_ids, minlength=len(unique_dates))
    date_offsets = np.concatenate(
        (np.array([0], dtype=np.int64), np.cumsum(date_counts, dtype=np.int64))
    )
    return _index_output(
        stock_codes=codes,
        trade_dates=dates,
        stock_ids=stock_ids,
        stock_offsets=stock_offsets,
        date_ids=date_ids,
        rows_by_date=rows_by_date,
        date_offsets=date_offsets,
        next_rows=next_rows,
    )


def _panel_index(frame: pd.DataFrame) -> dict[str, pd.DataFrame]:
    panel = PricePanel.from_frame(frame)
    index = panel.index
    return _index_output(
        stock_codes=panel.stock_code_by_row,
        trade_dates=index.trade_dates,
        stock_ids=index.stock_id_by_row,
        stock_offsets=index.stock_offsets,
        date_ids=index.date_id_by_row,
        rows_by_date=index.rows_by_date,
        date_offsets=index.date_offsets,
        next_rows=index.next_row_by_row,
    )


def _selection_output(
    candidate_rows: np.ndarray,
    selected_rows: np.ndarray,
) -> dict[str, pd.DataFrame]:
    return {
        "candidate_rows": pd.DataFrame(
            {"row": np.asarray(candidate_rows, dtype=np.int64)}
        ),
        "selected_rows": pd.DataFrame(
            {"row": np.asarray(selected_rows, dtype=np.int64)}
        ),
    }


def _reference_selection(
    prepared: Mapping[str, object],
) -> dict[str, pd.DataFrame]:
    available = prepared["available"]
    if not isinstance(available, pd.DataFrame):
        raise TypeError("reference selection input is invalid")
    top_n = int(prepared["top_n"])
    candidate_n = int(prepared["candidate_n"])
    ordered = available.sort_values(
        ["trade_date", "score", "quality", "stock_code"],
        ascending=[True, False, True, True],
        kind="mergesort",
        na_position="last",
    )
    grouped = ordered.groupby("trade_date", sort=False, observed=True)
    candidate_rows = grouped.head(candidate_n)["_row"].to_numpy(
        dtype=np.int64,
        copy=False,
    )
    selected_rows = grouped.head(top_n)["_row"].to_numpy(
        dtype=np.int64,
        copy=False,
    )
    return _selection_output(candidate_rows, selected_rows)


def _reference_selection_end_to_end(
    prepared: Mapping[str, object],
) -> dict[str, pd.DataFrame]:
    frame = prepared["frame"]
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("reference end-to-end selection frame is invalid")
    mask = frame["eligible"].astype(bool).to_numpy(copy=False)
    available = frame.loc[mask, ["trade_date", "score", "quality", "stock_code"]].copy()
    available["_row"] = np.flatnonzero(mask).astype(np.int64, copy=False)
    return _reference_selection(
        {
            "available": available,
            "top_n": prepared["top_n"],
            "candidate_n": prepared["candidate_n"],
        }
    )


def _panel_selection(prepared: Mapping[str, object]) -> dict[str, pd.DataFrame]:
    panel = prepared["panel"]
    store = prepared["store"]
    rows = prepared["rows"]
    spec = prepared["spec"]
    cfg = prepared["cfg"]
    candidate_rows, selected_rows, _diagnostics = select_topn_rows(
        panel,
        store,
        rows,
        spec=spec,
        cfg=cfg,
    )
    return _selection_output(candidate_rows, selected_rows)


def _panel_selection_end_to_end(
    prepared: Mapping[str, object],
) -> dict[str, pd.DataFrame]:
    frame = prepared["frame"]
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("panel end-to-end selection frame is invalid")
    panel = PricePanel.from_frame(frame)
    return _panel_selection(
        {
            "panel": panel,
            "store": ColumnStore(panel),
            "rows": np.flatnonzero(
                panel.column("eligible")
                if hasattr(panel, "column")
                else panel.columns["eligible"]
            ).astype(np.int64),
            "spec": SimpleNamespace(
                top_n=int(prepared["top_n"]),
                sort_spec=(("score", False), ("quality", True)),
            ),
            "cfg": SimpleNamespace(
                run=SimpleNamespace(
                    topn_candidate_factor=float(prepared["candidate_factor"])
                )
            ),
        }
    )


def _quote_output(
    query_rows: np.ndarray,
    next_rows: np.ndarray,
    open_values: np.ndarray,
    close_values: np.ndarray,
) -> dict[str, pd.DataFrame]:
    return {
        "quotes": pd.DataFrame(
            {
                "query_row": np.asarray(query_rows, dtype=np.int64),
                "next_row": np.asarray(next_rows, dtype=np.int64),
                "next_open": np.asarray(open_values, dtype=np.float64),
                "next_close": np.asarray(close_values, dtype=np.float64),
            }
        )
    }


def _reference_quote(prepared: Mapping[str, object]) -> dict[str, pd.DataFrame]:
    frame = prepared["frame"]
    query_rows = np.asarray(prepared["query_rows"], dtype=np.int64)
    next_by_row = np.asarray(prepared["next_by_row"], dtype=np.int64)
    next_rows = next_by_row[query_rows]
    open_values = np.full(len(query_rows), np.nan, dtype=np.float64)
    close_values = np.full(len(query_rows), np.nan, dtype=np.float64)
    valid = next_rows >= 0
    if bool(valid.any()):
        open_values[valid] = frame["open"].to_numpy(dtype=np.float64, copy=False)[
            next_rows[valid]
        ]
        close_values[valid] = frame["close"].to_numpy(dtype=np.float64, copy=False)[
            next_rows[valid]
        ]
    return _quote_output(query_rows, next_rows, open_values, close_values)


def _panel_quote(prepared: Mapping[str, object]) -> dict[str, pd.DataFrame]:
    quotes = prepared["quotes"]
    query_rows = np.asarray(prepared["query_rows"], dtype=np.int64)
    next_rows = quotes.next_rows(query_rows)
    open_values = np.full(len(query_rows), np.nan, dtype=np.float64)
    close_values = np.full(len(query_rows), np.nan, dtype=np.float64)
    valid = next_rows >= 0
    if bool(valid.any()):
        open_values[valid] = quotes.column("open")[next_rows[valid]]
        close_values[valid] = quotes.column("close")[next_rows[valid]]
    return _quote_output(query_rows, next_rows, open_values, close_values)


def prepare_case(
    frame: pd.DataFrame,
    case: Mapping[str, object],
    *,
    mode: str,
) -> Mapping[str, object]:
    kind = str(case["kind"])
    if kind == "index":
        return {"frame": frame}
    if kind in {"selection", "selection_end_to_end"}:
        top_n = int(case["top_n"])
        candidate_n = int(math.ceil(top_n * float(case["candidate_factor"])))
        if kind == "selection_end_to_end":
            return {
                "frame": frame,
                "top_n": top_n,
                "candidate_n": candidate_n,
                "candidate_factor": float(case["candidate_factor"]),
            }
        if mode == "reference":
            mask = frame["eligible"].astype(bool).to_numpy(copy=False)
            available = frame.loc[
                mask, ["trade_date", "score", "quality", "stock_code"]
            ].copy()
            available["_row"] = np.flatnonzero(mask).astype(np.int64, copy=False)
            return {
                "available": available,
                "top_n": top_n,
                "candidate_n": candidate_n,
            }
        panel = PricePanel.from_frame(frame)
        return {
            "panel": panel,
            "store": ColumnStore(panel),
            "rows": np.flatnonzero(panel.column("eligible") if hasattr(panel, "column") else panel.columns["eligible"]).astype(np.int64),
            "spec": SimpleNamespace(
                top_n=top_n,
                sort_spec=(("score", False), ("quality", True)),
            ),
            "cfg": SimpleNamespace(
                run=SimpleNamespace(topn_candidate_factor=float(case["candidate_factor"]))
            ),
        }
    if kind == "quote":
        query_rows = np.arange(
            0,
            len(frame),
            int(case["query_stride"]),
            dtype=np.int64,
        )
        if mode == "reference":
            row_series = pd.Series(np.arange(len(frame), dtype=np.int64), index=frame.index)
            next_by_row = (
                row_series.groupby(frame["stock_code"], sort=False)
                .shift(-1)
                .fillna(-1)
                .to_numpy(dtype=np.int64, copy=False)
            )
            return {
                "frame": frame,
                "query_rows": query_rows,
                "next_by_row": next_by_row,
            }
        panel = PricePanel.from_frame(frame)
        return {
            "quotes": panel.quote_store(),
            "query_rows": query_rows,
        }
    raise PaperExperimentError(f"unsupported performance case kind: {kind}")


def execute_case(
    prepared: Mapping[str, object],
    case: Mapping[str, object],
    *,
    mode: str,
) -> dict[str, pd.DataFrame]:
    kind = str(case["kind"])
    if kind == "index":
        frame = prepared["frame"]
        if not isinstance(frame, pd.DataFrame):
            raise TypeError("index frame is invalid")
        return _reference_index(frame) if mode == "reference" else _panel_index(frame)
    if kind == "selection":
        return _reference_selection(prepared) if mode == "reference" else _panel_selection(prepared)
    if kind == "selection_end_to_end":
        return (
            _reference_selection_end_to_end(prepared)
            if mode == "reference"
            else _panel_selection_end_to_end(prepared)
        )
    if kind == "quote":
        return _reference_quote(prepared) if mode == "reference" else _panel_quote(prepared)
    raise PaperExperimentError(f"unsupported performance case kind: {kind}")


def _calibrate_measurement_calls(
    prepared: Mapping[str, object],
    case: Mapping[str, object],
    *,
    mode: str,
    calibration_calls: int,
    target_wall_sec: float,
    minimum_calls: int,
    maximum_calls: int,
) -> tuple[int, dict[str, pd.DataFrame]]:
    if calibration_calls <= 0:
        raise PaperExperimentError("calibration calls must be positive")
    if target_wall_sec <= 0:
        raise PaperExperimentError("measurement target must be positive")
    if minimum_calls <= 0 or maximum_calls < minimum_calls:
        raise PaperExperimentError("invalid measurement call bounds")

    output: dict[str, pd.DataFrame] | None = None
    started = time.perf_counter_ns()
    for _ in range(calibration_calls):
        output = execute_case(prepared, case, mode=mode)
    elapsed_sec = (time.perf_counter_ns() - started) / 1_000_000_000
    if output is None or elapsed_sec <= 0:
        raise PaperExperimentError("performance calibration produced no measurable output")
    seconds_per_call = elapsed_sec / calibration_calls
    estimated_calls = int(math.ceil(target_wall_sec / seconds_per_call))
    return max(minimum_calls, min(maximum_calls, estimated_calls)), output


def run_performance_worker(
    *,
    protocol_path: Path,
    case_id: str,
    mode: str,
    output_dir: Path,
    result_path: Path,
    marker_path: Path,
) -> dict[str, object]:
    if mode not in {"reference", "panel_native"}:
        raise PaperExperimentError(f"unsupported performance mode: {mode}")
    protocol, resolved_protocol, protocol_sha256 = load_protocol(protocol_path)
    case = select_case(protocol, case_id)
    panel_config = protocol["synthetic_panel"]
    frame = build_synthetic_panel(case, panel_config)
    prepared = prepare_case(frame, case, mode=mode)
    del frame
    warmup_calls = int(protocol["performance"]["warmup_calls_per_worker"])
    output: dict[str, pd.DataFrame] | None = None
    for _ in range(warmup_calls):
        output = execute_case(prepared, case, mode=mode)

    measurement_calls, output = _calibrate_measurement_calls(
        prepared,
        case,
        mode=mode,
        calibration_calls=int(protocol["performance"]["calibration_calls_per_worker"]),
        target_wall_sec=float(protocol["performance"]["measurement_target_wall_sec"]),
        minimum_calls=int(protocol["performance"]["measurement_min_calls"]),
        maximum_calls=int(protocol["performance"]["measurement_max_calls"]),
    )

    gc.collect()
    marker_path.parent.mkdir(parents=True, exist_ok=True)
    marker_path.write_text("running", encoding="ascii")
    time.sleep(0.02)
    gc_enabled = gc.isenabled()
    if gc_enabled:
        gc.disable()
    cpu_started = time.process_time_ns()
    wall_started = time.perf_counter_ns()
    try:
        for _ in range(measurement_calls):
            output = execute_case(prepared, case, mode=mode)
    finally:
        wall_sec_total = (time.perf_counter_ns() - wall_started) / 1_000_000_000
        cpu_sec_total = (time.process_time_ns() - cpu_started) / 1_000_000_000
        if gc_enabled:
            gc.enable()
        marker_path.write_text("done", encoding="ascii")
    if output is None:
        raise PaperExperimentError("performance worker produced no output")
    digest = write_financial_snapshot(output, output_dir / "financial_snapshot")
    result: dict[str, object] = {
        "schema_version": PERFORMANCE_REPORT_SCHEMA_VERSION,
        "experiment_id": protocol["experiment_id"],
        "protocol": str(resolved_protocol),
        "protocol_sha256": protocol_sha256,
        "case": case_id,
        "kind": case["kind"],
        "mode": mode,
        "input_rows": int(case["stocks"]) * int(case["dates"]),
        "generator_identity": generator_identity(case, panel_config),
        "warmup_calls": warmup_calls,
        "calibration_calls": int(
            protocol["performance"]["calibration_calls_per_worker"]
        ),
        "measurement": {
            "calls": measurement_calls,
            "wall_sec": float(wall_sec_total / measurement_calls),
            "process_cpu_sec": float(cpu_sec_total / measurement_calls),
            "wall_sec_total": float(wall_sec_total),
            "process_cpu_sec_total": float(cpu_sec_total),
        },
        "digest": digest["digest"],
        "digest_manifest": str(output_dir / "financial_snapshot" / "manifest.json"),
        "environment": environment_identity(),
    }
    write_json(result_path, result)
    return result


def _fixed_worker_env(seed: int) -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "PYTHONHASHSEED": str(seed),
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "NUMEXPR_NUM_THREADS": "1",
            "NUMBA_NUM_THREADS": "1",
        }
    )
    return env


def _process_tree_rss(process: psutil.Process) -> int:
    processes = [process]
    try:
        processes.extend(process.children(recursive=True))
    except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
        pass
    total = 0
    for item in processes:
        try:
            total += int(item.memory_info().rss)
        except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
            continue
    return total


def _run_worker_process(
    *,
    protocol_path: Path,
    case_id: str,
    mode: str,
    output_dir: Path,
    seed: int,
    poll_interval_sec: float,
) -> dict[str, object]:
    output_dir.mkdir(parents=True, exist_ok=True)
    result_path = output_dir / "worker_result.json"
    marker_path = output_dir / "measurement_state.txt"
    command = [
        sys.executable,
        str(ROOT / "tools" / "run_paper_experiments.py"),
        "performance-worker",
        "--protocol",
        str(protocol_path),
        "--case",
        case_id,
        "--mode",
        mode,
        "--output-dir",
        str(output_dir),
        "--result-json",
        str(result_path),
        "--marker",
        str(marker_path),
    ]
    process = subprocess.Popen(
        command,
        cwd=str(ROOT),
        env=_fixed_worker_env(seed),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    ps_process = psutil.Process(process.pid)
    peak_rss = 0
    measurement_seen = False
    while process.poll() is None:
        state = marker_path.read_text(encoding="ascii").strip() if marker_path.is_file() else ""
        if state == "running":
            measurement_seen = True
            peak_rss = max(peak_rss, _process_tree_rss(ps_process))
        time.sleep(poll_interval_sec)
    stdout, stderr = process.communicate()
    if process.returncode != 0:
        raise PaperExperimentError(
            f"performance worker failed case={case_id} mode={mode} "
            f"returncode={process.returncode}\nSTDOUT:\n{stdout}\nSTDERR:\n{stderr}"
        )
    if not measurement_seen:
        raise PaperExperimentError(
            f"performance worker measurement interval was not observed: {case_id}/{mode}"
        )
    result = json.loads(result_path.read_text(encoding="utf-8"))
    result["peak_rss_bytes"] = int(peak_rss)
    result["worker_stdout"] = stdout.splitlines()
    write_json(result_path, result)
    return result


def _metric_ratio(pair: Mapping[str, object], metric: str) -> float:
    reference = pair["reference"]
    panel = pair["panel_native"]
    if metric == "peak_rss_bytes":
        left = float(reference[metric])
        right = float(panel[metric])
    else:
        left = float(reference["measurement"][metric])
        right = float(panel["measurement"][metric])
    if left <= 0 or right <= 0:
        raise PaperExperimentError(f"non-positive performance metric: {metric}")
    return right / left


def _summary_by_case(
    pairs: Sequence[Mapping[str, object]],
    *,
    seed: int,
    bootstrap_samples: int,
) -> dict[str, object]:
    output: dict[str, object] = {}
    metrics = ("wall_sec", "process_cpu_sec", "peak_rss_bytes")
    for case_id in sorted({str(pair["case"]) for pair in pairs}, key=str.casefold):
        case_pairs = [pair for pair in pairs if str(pair["case"]) == case_id]
        case_summary: dict[str, object] = {}
        for metric_index, metric in enumerate(metrics):
            ratios = [_metric_ratio(pair, metric) for pair in case_pairs]
            stable_seed = int.from_bytes(
                bytes.fromhex(sha256_bytes(f"{case_id}:{metric}".encode("utf-8")))[:4],
                "little",
            )
            case_summary[metric] = {
                **ratio_stats(
                    ratios,
                    seed=seed + stable_seed + metric_index,
                    bootstrap_samples=bootstrap_samples,
                ),
                "ratios": ratios,
            }
        output[case_id] = case_summary
    return output


def run_performance_experiment(
    *,
    protocol_path: Path | None,
    output_dir: Path,
    case_ids: Sequence[str] | None = None,
    pairs_override: int | None = None,
) -> dict[str, object]:
    protocol, resolved_protocol, protocol_sha256 = load_protocol(protocol_path)
    performance = protocol["performance"]
    configured_cases = [dict(item) for item in performance["cases"]]
    requested = {str(item) for item in case_ids or ()}
    cases = [case for case in configured_cases if not requested or str(case["id"]) in requested]
    if not cases:
        raise PaperExperimentError("no performance cases selected")
    unknown = requested - {str(case["id"]) for case in configured_cases}
    if unknown:
        raise PaperExperimentError(f"unknown performance cases: {sorted(unknown)}")
    configured_pairs = int(performance["pairs_per_case"])
    pair_count = int(pairs_override or configured_pairs)
    if pair_count <= 0:
        raise PaperExperimentError("pairs must be positive")
    seed = int(performance["seed"])
    poll_interval = float(performance["rss_poll_interval_sec"])
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    pairs: list[dict[str, object]] = []
    digest_checks: list[dict[str, object]] = []
    failures: list[dict[str, object]] = []
    for case in cases:
        case_id = str(case["id"])
        for pair_index in range(1, pair_count + 1):
            order = (
                ("reference", "panel_native")
                if pair_index % 2 == 1
                else ("panel_native", "reference")
            )
            samples: dict[str, dict[str, object]] = {}
            try:
                for mode in order:
                    samples[mode] = _run_worker_process(
                        protocol_path=resolved_protocol,
                        case_id=case_id,
                        mode=mode,
                        output_dir=output_dir / case_id / f"pair_{pair_index:02d}_{mode}",
                        seed=seed,
                        poll_interval_sec=poll_interval,
                    )
                comparison = compare_financial_snapshots(
                    Path(str(samples["reference"]["digest_manifest"])),
                    Path(str(samples["panel_native"]["digest_manifest"])),
                )
                digest_checks.append(
                    {"case": case_id, "pair": pair_index, **comparison}
                )
                pairs.append(
                    {
                        "case": case_id,
                        "pair": pair_index,
                        "order": list(order),
                        "reference": samples["reference"],
                        "panel_native": samples["panel_native"],
                    }
                )
            except Exception as exc:
                failures.append(
                    {
                        "case": case_id,
                        "pair": pair_index,
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    }
                )
                break

    digest_equal = bool(digest_checks) and all(bool(item["equal"]) for item in digest_checks)
    complete = len(pairs) == len(cases) * pair_count and not failures
    valid = complete and digest_equal
    summary = (
        _summary_by_case(
            pairs,
            seed=seed,
            bootstrap_samples=int(performance["bootstrap_samples"]),
        )
        if valid
        else None
    )
    report: dict[str, object] = {
        "schema_version": PERFORMANCE_REPORT_SCHEMA_VERSION,
        "experiment_id": protocol["experiment_id"],
        "mode": "formal" if pair_count == configured_pairs and not requested else "pilot",
        "valid": valid,
        "complete": complete,
        "digest_equal": digest_equal,
        "protocol": str(resolved_protocol),
        "protocol_sha256": protocol_sha256,
        "code_identity": git_identity(ROOT),
        "environment": environment_identity(),
        "configured_pairs_per_case": configured_pairs,
        "observed_pairs_per_case": pair_count,
        "cases": [case["id"] for case in cases],
        "pairs": pairs,
        "digest_checks": digest_checks,
        "failures": failures,
        "summary": summary,
    }
    write_json(output_dir / "report.json", report)
    return report


__all__ = [
    "PERFORMANCE_REPORT_SCHEMA_VERSION",
    "execute_case",
    "prepare_case",
    "run_performance_experiment",
    "run_performance_worker",
]
