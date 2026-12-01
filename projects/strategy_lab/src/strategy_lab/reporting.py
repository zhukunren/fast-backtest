from __future__ import annotations

import csv
import json
import sqlite3
from collections import Counter
from pathlib import Path

from .behavior import Diversity
from .validity import validity_status


def report_run(directory: Path, *, export_csv: Path | None = None) -> dict:
    directory = Path(directory).resolve()
    uri = (directory / "run.sqlite").as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    stream = None
    diversity = Diversity()
    try:
        counts = dict(connection.execute("SELECT state,COUNT(*) FROM tasks GROUP BY state"))
        result = {"counts": counts, "total": sum(counts.values()), "best_final_net_value": None}
        timings = Counter()
        diagnostics = Counter()
        byte_peaks = Counter()
        node_counters = Counter()
        raw_counters = Counter()
        prefix_index_counters = Counter()
        workers = set()
        validity_counts = Counter()
        observation_rows = 0
        if export_csv is not None:
            target = Path(export_csv).resolve()
            if target.suffix.casefold() != ".csv":
                raise ValueError("summary export must use a .csv path")
            target.parent.mkdir(parents=True, exist_ok=True)
            stream = target.open("w", encoding="utf-8-sig", newline="")
            writer = csv.DictWriter(
                stream,
                fieldnames=[
                    "task_id",
                    "candidate_id",
                    "status",
                    "validity_status",
                    "duration_sec",
                    "final_net_value",
                    "max_drawdown",
                    "error",
                    "logic_id",
                    "signal_fingerprint",
                    "equity_fingerprint",
                    "fill_fingerprint",
                ],
            )
            writer.writeheader()
        for task_id, candidate_id, encoded in connection.execute(
            "SELECT task_id,candidate_id,result_json FROM tasks WHERE result_json IS NOT NULL ORDER BY seq"
        ):
            payload = json.loads(encoded)
            validity = validity_status(payload, candidate_id)
            validity_counts[validity] += 1
            observation_rows += bool(payload.get("observations"))
            diagnostics.update(payload.get("stage_counts", {}))
            for name, value in payload.get("stage_bytes", {}).items():
                byte_peaks[name] = max(byte_peaks[name], value)
            for name, value in payload.get("timings_sec", {}).items():
                if name == "panel_parallel_scratch_bytes":
                    byte_peaks[name] = max(byte_peaks[name], value)
                elif (
                    name in {"panel_parallel_cpu_tokens", "panel_parallel_workers", "panel_parallel_requested_workers"}
                    or name == "batch_shared_feature_node_count"
                    or (name.startswith("batch_shared_parallel_") and not name.endswith("_sec"))
                ):
                    diagnostics[name] += value
                else:
                    timings[name] += value
            if payload.get("worker_instance_id"):
                workers.add(payload["worker_instance_id"])
            node_delta = (payload.get("node_cache") or {}).get("task_delta", {})
            node_counters.update(
                {
                    key: value
                    for key, value in node_delta.items()
                    if key not in {"node_entries", "node_bytes", "memory_bytes", "node_inflight"}
                }
            )
            raw_counters.update(payload.get("market_inputs_task_delta", {}))
            prefix_index_counters.update(payload.get("prefix_index_task_delta", {}))
            metrics = payload.get("metrics") or {}
            evidence = payload.get("strategy_evidence") or {}
            if not isinstance(evidence, dict):
                evidence = {}
            if payload.get("status") in {"completed", "no_signal"}:
                diversity.add(evidence)
            value = metrics.get("final_net_value") if validity == "passed" else None
            if payload.get("status") == "completed" and value is not None:
                best = result["best_final_net_value"]
                if best is None or value > best["value"]:
                    result["best_final_net_value"] = {"candidate_id": candidate_id, "value": value}
            if stream is not None:
                writer.writerow(
                    {
                        "task_id": task_id,
                        "candidate_id": candidate_id,
                        "status": payload.get("status"),
                        "validity_status": validity,
                        "duration_sec": payload.get("duration_sec"),
                        "final_net_value": value,
                        "max_drawdown": metrics.get("max_drawdown") if validity == "passed" else None,
                        "error": payload.get("error"),
                        **{
                            key: evidence.get(key)
                            for key in ("logic_id", "signal_fingerprint", "equity_fingerprint", "fill_fingerprint")
                        },
                    }
                )
        if export_csv is not None:
            result["summary_csv"] = str(Path(export_csv).resolve())
        result["scope"] = "execution results; no profitability certification or promotion"
        result["validity_counts"] = dict(sorted(validity_counts.items()))
        result["diversity"] = diversity.report()
        result["timing_totals_sec"] = dict(sorted(timings.items()))
        result["diagnostic_totals"] = dict(sorted(diagnostics.items()))
        result["stage_bytes_max"] = dict(sorted(byte_peaks.items()))
        result["cache_task_delta_totals"] = {
            "pure_nodes": dict(sorted(node_counters.items())),
            "market_inputs": dict(sorted(raw_counters.items())),
            "prefix_indexes": dict(sorted(prefix_index_counters.items())),
            "observed_worker_instances": len(workers),
            "scope": "sum of per-task counter deltas; lifetime cache snapshots are never summed",
        }
        result["rows_with_account_observations"] = observation_rows
        result["timing_scope"] = (
            "sum of submitted per-task framework stages, possibly overlapping; not batch wall time or cumulative cache-counter sums"
        )
        return result
    finally:
        if stream:
            stream.close()
        connection.close()
        diversity.close()
