"""Audit the blinded cohort and run every frozen outcome with retained process costs."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import content_hash, read_json, sha256_file, utc_now, write_json_new


def _audit_locked_judgments(
    path: Path, *, protocol: dict, identity: str, manifest_path: Path, assembled: set[str], now: datetime
) -> dict:
    """Validate a complete blinded score cohort against its retained raw responses."""
    locked = read_json(path)
    if locked["protocol_sha256"] != identity or locked["candidate_manifest_sha256"] != sha256_file(manifest_path):
        raise ValueError("judgment lock identity mismatch")
    locked_at = datetime.fromisoformat(locked["locked_at_utc"])
    if locked_at >= now or locked["outcomes_observed"]:
        raise ValueError("invalid blinding chronology")
    windows = {window["id"] for window in protocol["execution"]["windows"]}
    seen = {model["id"]: [] for model in protocol["models"]}
    for job in locked["jobs"]:
        directory = Path(job["directory"])
        packet = read_json(directory / "packet.json")
        attempts = sorted(directory.glob("attempt_*/result.json"), key=lambda item: str(item).casefold())
        if not attempts or len(attempts) > 2:
            raise ValueError("missing or excessive model attempts")
        for result_path in attempts:
            result = read_json(result_path)
            if result["protocol_sha256"] != identity or result["tool_events"]:
                raise ValueError("invalid model isolation evidence")
            if result["prompt_sha256"] != hashlib.sha256(packet["prompt"].encode()).hexdigest():
                raise ValueError("scoring prompt mismatch")
            if datetime.fromisoformat(result["ended_at_utc"]) >= locked_at:
                raise ValueError("model response follows score lock")
        final = read_json(attempts[-1])
        if not job["valid"] or job["scores"] != final["answer"]["scores"]:
            raise ValueError("score collection differs from raw response")
        job_ids = [row["id"] for row in job["scores"]]
        if len(set(job_ids)) != len(job_ids) or set(job_ids) != set(packet["candidate_ids"]):
            raise ValueError("score membership mismatch")
        for row in job["scores"]:
            if not 0 <= row["financial_plausibility"] <= 100:
                raise ValueError("invalid plausibility")
            predictions = row["predictions"]
            if len(predictions) != len(windows) or {p["window_id"] for p in predictions} != windows:
                raise ValueError("prediction scenario mismatch")
            for prediction in predictions:
                if not all(
                    0 <= prediction[key] <= 1 for key in ("probability_positive_net_return", "probability_joint_target")
                ):
                    raise ValueError("invalid probability")
        seen[job["model_id"]].extend(job_ids)
    if any(len(values) != len(set(values)) or set(values) != assembled for values in seen.values()):
        raise ValueError("incomplete judgment coverage")
    return {
        "sha256": sha256_file(path),
        "jobs": len(locked["jobs"]),
        "scores": {key: len(value) for key, value in seen.items()},
    }


def audit_inputs(root: Path) -> dict:
    protocol = read_json(root / "formal/protocol.json")
    identity = content_hash(protocol)
    if identity != (root / "formal/protocol.sha256").read_text().strip():
        raise ValueError("changed protocol")
    manifest_path = root / "formal/candidate_manifest.json"
    manifest = read_json(manifest_path)
    if manifest["protocol_sha256"] != identity:
        raise ValueError("changed candidate manifest protocol")
    ids = [row["id"] for row in manifest["candidates"]]
    if len(ids) != len(set(ids)) or set(ids) != {row["id"] for row in protocol["candidates"]}:
        raise ValueError("candidate funnel mismatch")
    for row in manifest["candidates"]:
        if row["assembly_status"] == "completed" and sha256_file(Path(row["source_path"])) != row["source_sha256"]:
            raise ValueError("changed candidate source")
    now = datetime.now(timezone.utc)
    assembled = {row["id"] for row in manifest["candidates"] if row["assembly_status"] == "completed"}
    audits = {
        name: _audit_locked_judgments(
            root / f"formal/{name}.json",
            protocol=protocol,
            identity=identity,
            manifest_path=manifest_path,
            assembled=assembled,
            now=now,
        )
        for name in ("judgments_locked", "judgments_clarified_locked")
    }
    amendment = read_json(root / "formal/amendments/warmup_coverage_01.json")
    if amendment["base_protocol_sha256"] != identity:
        raise ValueError("warmup amendment mismatch")
    for entry in amendment["inputs"].values():
        data = Path(entry["directory"])
        if sha256_file(data / "stock_daily.parquet") != entry["price_sha256"]:
            raise ValueError("changed prices")
        if sha256_file(data / "stock_daily.manifest.json") != entry["manifest_sha256"]:
            raise ValueError("changed input manifest")
        for sidecar in read_json(data / "stock_daily.manifest.json")["sidecars"].values():
            if sha256_file(data / sidecar["file"]) != sidecar["file_sha256"]:
                raise ValueError("changed input sidecar")
    core = Path(protocol["source"]["source_root"])
    archive = core.with_suffix(".zip")
    if sha256_file(archive) != protocol["source"]["archive_sha256"]:
        raise ValueError("changed core archive")
    checked = 0
    with zipfile.ZipFile(archive) as saved:
        for name in sorted(saved.namelist(), key=str.casefold):
            if name.endswith("/"):
                continue
            actual = core / name
            if not actual.is_file() or hashlib.sha256(saved.read(name)).hexdigest() != sha256_file(actual):
                raise ValueError(f"frozen core changed: {name}")
            checked += 1
    return {
        "protocol_sha256": identity,
        "candidate_manifest_sha256": sha256_file(manifest_path),
        "judgments": audits,
        "core_files_verified": checked,
        "candidates": len(ids),
        "assembled": len(assembled),
    }


def measured_process(command: list[str], directory: Path, timeout: float) -> dict:
    directory.mkdir(parents=True, exist_ok=False)
    start, started_at = time.perf_counter(), utc_now()
    peak, timed_out = 0, False
    with (
        (directory / "stdout.log").open("w", encoding="utf-8") as stdout,
        (directory / "stderr.log").open("w", encoding="utf-8") as stderr,
    ):
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            stdout=stdout,
            stderr=stderr,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        while process.poll() is None:
            try:
                parent = psutil.Process(process.pid)
                owned = [parent, *parent.children(recursive=True)]
                peak = max(peak, sum(item.memory_info().rss for item in owned if item.is_running()))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
            if time.perf_counter() - start > timeout:
                timed_out = True
                try:
                    for child in reversed(psutil.Process(process.pid).children(recursive=True)):
                        child.terminate()
                except psutil.NoSuchProcess:
                    pass
                process.kill()
                process.wait(timeout=15)
                break
            time.sleep(0.1)
    result = {
        "command": command,
        "started_at_utc": started_at,
        "finished_at_utc": utc_now(),
        "wall_sec": time.perf_counter() - start,
        "exit_code": process.returncode,
        "timed_out": timed_out,
        "peak_process_tree_rss_bytes": peak,
        "sampling_interval_sec": 0.1,
        "stdout_sha256": sha256_file(directory / "stdout.log"),
        "stderr_sha256": sha256_file(directory / "stderr.log"),
    }
    write_json_new(directory / "attempt.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", nargs="+", choices=("primary", "raw"), default=["primary", "raw"])
    parser.add_argument("--limit", type=int)
    parser.add_argument("--audit-only", action="store_true")
    args = parser.parse_args()
    root = ROOT / "output/paper_q2_20261028"
    audit = audit_inputs(root)
    print(json.dumps({"phase": "preflight", **audit}), flush=True)
    if args.audit_only:
        return 0
    protocol = read_json(root / "formal/protocol.json")
    manifest = read_json(root / "formal/candidate_manifest.json")
    specs = [
        {"input": source, "window": window["id"], "candidate": row["id"]}
        for source in ("primary", "raw")
        for window in protocol["execution"]["windows"]
        for row in manifest["candidates"]
        if row["assembly_status"] == "completed"
    ]
    specs.sort(key=lambda row: (row["input"] != "primary", hashlib.sha256(content_hash(row).encode()).hexdigest()))
    plan = {
        "protocol_sha256": audit["protocol_sha256"],
        "preflight": audit,
        "jobs": specs,
        "order": "primary series first, then raw sensitivity; within series SHA256 of input/scenario/candidate, independent of returns",
        "maximum_infrastructure_retries": 1,
        "worker_sha256": sha256_file(ROOT / "research/paper_q2_study/evaluate_formal.py"),
        "launcher_sha256": sha256_file(Path(__file__)),
    }
    write_json_new(root / "formal/outcome_plan.json", plan)
    executed = 0
    for spec in specs:
        if spec["input"] not in args.inputs:
            continue
        parent = root / "formal/launcher" / spec["input"] / spec["window"] / spec["candidate"]
        for attempt in (1, 2):
            run_name = f"run_{attempt:02}"
            job = parent / run_name
            measurement = (
                root
                / "formal/outcomes"
                / spec["input"]
                / spec["window"]
                / spec["candidate"]
                / run_name
                / "measurement.json"
            )
            if (job / "attempt.json").exists():
                process_result = read_json(job / "attempt.json")
                result = read_json(measurement) if measurement.exists() else {"status": "infrastructure_failed"}
            else:
                available = psutil.virtual_memory().available
                if available < protocol["measurement"]["minimum_available_memory_bytes"]:
                    print(
                        json.dumps({"status": "deferred_resource", "available_memory_bytes": available, "next": spec}),
                        flush=True,
                    )
                    return 2
                command = [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(ROOT / "research/paper_q2_study/evaluate_formal.py"),
                    "--study-root",
                    str(root),
                    "--candidate",
                    spec["candidate"],
                    "--window",
                    spec["window"],
                    "--input",
                    spec["input"],
                    "--run-name",
                    run_name,
                ]
                process_result = measured_process(command, job, protocol["measurement"]["outcome_timeout_sec"])
                result = read_json(measurement) if measurement.exists() else {"status": "infrastructure_failed"}
                executed += 1
                print(
                    json.dumps(
                        {
                            **spec,
                            "attempt": attempt,
                            "status": result["status"],
                            "wall_sec": process_result["wall_sec"],
                            "error": result.get("error"),
                        }
                    ),
                    flush=True,
                )
            if (
                result["status"] not in ("infrastructure_failed", "deferred_resource")
                and not process_result["timed_out"]
            ):
                break
        if args.limit is not None and executed >= args.limit:
            break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
