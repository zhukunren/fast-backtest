"""Audit immutable replication records and retain failures in the full funnel."""

from __future__ import annotations

import ast
import hashlib
import math
from datetime import datetime
from pathlib import Path

import pandas as pd

from tools.paper_q2_study.common import content_hash, read_json, sha256_file

TERMINAL_STATUSES = {"completed", "invalid_static", "invalid_behavior", "evaluation_failed"}


def record_hash(root, path, identities):
    identities[path.relative_to(root).as_posix()] = sha256_file(path)
    return read_json(path)


def model_call_records(root, protocol, identities):
    """Use process time including failed attempts; never substitute turn-only costs."""
    costs = {"generation": [], "judgments": []}
    for category, jobs in (("generation", protocol["generation_jobs"]), ("judgments", protocol["scoring_jobs"])):
        for job in jobs:
            directory = root / "formal" / category / job["id"]
            completion = directory / "completion.json"
            if not completion.exists():
                if category == "judgments":
                    # A block entirely lost during generation has no scoring call.
                    costs[category].append(
                        {
                            "job_id": job["id"],
                            "model_id": job["model"]["id"],
                            "block_id": job["block_id"],
                            "candidate_ids": [],
                            "status": "empty",
                            "wall_sec": 0.0,
                            "successful_wall_sec": 0.0,
                            "attempts": [],
                        }
                    )
                    continue
                raise ValueError(f"incomplete generation call: {job['id']}")
            result = record_hash(root, completion, identities)
            packet = record_hash(root, directory / "packet.json", identities)
            prompt_hash = hashlib.sha256(packet["prompt"].encode()).hexdigest()
            if result["protocol_sha256"] != content_hash(protocol) or result["prompt_sha256"] != prompt_hash:
                raise ValueError("model call/protocol identity mismatch")
            attempts = []
            for attempt in result["attempts"]:
                folder = directory / f"attempt_{attempt['attempt']:02}"
                if attempt["wall_sec"] is None:
                    audit = record_hash(root, folder / "process/interruption_audit.json", identities)
                    if (
                        category != "generation"
                        or audit["wall_sec"] is not None
                        or not audit["confirmed_no_owned_worker_at_audit"]
                    ):
                        raise ValueError("unmeasured scoring cost prevents a complete ready-pool cost analysis")
                    attempts.append(
                        {
                            **attempt,
                            "audit_at_utc": audit["audit_at_utc"],
                            "started_at_utc": None,
                            "finished_at_utc": None,
                            "raw_response": None,
                        }
                    )
                    continue
                process = record_hash(root, folder / "process/attempt.json", identities)
                raw_path = folder / "model/response/result.json"
                raw = record_hash(root, raw_path, identities) if raw_path.exists() else None
                if raw is not None and (
                    raw["protocol_sha256"] != content_hash(protocol)
                    or raw["prompt_sha256"] != prompt_hash
                    or raw["tool_events"]
                ):
                    raise ValueError("raw model isolation/identity mismatch")
                if process["wall_sec"] != attempt["wall_sec"]:
                    raise ValueError("model cost differs from process measurement")
                attempts.append(
                    {
                        **attempt,
                        "started_at_utc": process["started_at_utc"],
                        "finished_at_utc": process["finished_at_utc"],
                        "raw_response": raw_path.relative_to(root).as_posix() if raw else None,
                    }
                )
            known_cost = sum(x["wall_sec"] for x in attempts if x["wall_sec"] is not None)
            missing_count = sum(x["wall_sec"] is None for x in attempts)
            if missing_count:
                if result["wall_sec"] is not None or result["observed_wall_sec_lower_bound"] != known_cost:
                    raise ValueError("unmeasured model cost was imputed")
            elif not math.isclose(result["wall_sec"], known_cost, rel_tol=0, abs_tol=1e-9):
                raise ValueError("model retry cost was omitted")
            costs[category].append(
                {
                    "job_id": job["id"],
                    "model_id": job["model"]["id"],
                    "block_id": job["block_id"],
                    "candidate_ids": packet["candidate_ids"],
                    "status": result["status"],
                    "wall_sec": result["wall_sec"],
                    "successful_wall_sec": result["successful_wall_sec"],
                    "observed_wall_sec_lower_bound": known_cost,
                    "unmeasured_attempt_count": missing_count,
                    "attempts": attempts,
                }
            )
    return costs


def audit_scores(root, protocol, manifest, locked, costs, identities):
    if not locked["complete"] or locked["outcomes_observed"]:
        raise ValueError("scoring is incomplete or outcomes preceded score lock")
    lookup = {row["id"]: row for row in manifest["candidates"]}
    scheduled = {job["id"]: job for job in protocol["scoring_jobs"]}
    if {row["job_id"] for row in locked["jobs"]} != set(scheduled) or len(locked["jobs"]) != len(scheduled):
        raise ValueError("scoring job coverage differs from the fixed plan")
    lock_time = datetime.fromisoformat(locked["locked_at_utc"])
    rows = []
    for job in locked["jobs"]:
        plan = scheduled[job["job_id"]]
        expected = [x for x in plan["candidate_ids"] if lookup[x]["assembly_status"] == "completed"]
        if (
            not job["valid"]
            or job["candidate_ids"] != expected
            or job["block_id"] != plan["block_id"]
            or job["model_id"] != plan["model"]["id"]
        ):
            raise ValueError("scoring job membership changed")
        if not expected:
            if job["scores"] or job["wall_sec"]:
                raise ValueError("empty scoring block has fabricated observations")
            continue
        directory = root / "formal/judgments" / job["job_id"]
        completion = read_json(directory / "completion.json")
        response = record_hash(root, directory / completion["final_response"], identities)
        if response["answer"]["scores"] != job["scores"]:
            raise ValueError("locked scores differ from the successful raw response")
        if datetime.fromisoformat(response["ended_at_utc"]) >= lock_time:
            raise ValueError("model scoring response does not precede the lock")
        call = next(row for row in costs["judgments"] if row["job_id"] == job["job_id"])
        if call["wall_sec"] != job["wall_sec"] or call["candidate_ids"] != expected:
            raise ValueError("scoring cost/membership mismatch")
        for score in job["scores"]:
            for prediction in score["predictions"]:
                rows.append(
                    {
                        "id": score["id"],
                        "window": prediction["window_id"],
                        "judge": job["model_id"],
                        "joint": prediction["probability_joint_target"],
                        "positive": prediction["probability_positive_net_return"],
                        "plausibility": score["financial_plausibility"],
                    }
                )
    scores = pd.DataFrame(rows, columns=["id", "window", "judge", "joint", "positive", "plausibility"])
    assembled = {key for key, row in lookup.items() if row["assembly_status"] == "completed"}
    windows = {row["id"] for row in protocol["execution"]["windows"]}
    expected_pairs = {(identifier, window) for identifier in assembled for window in windows}
    for model in protocol["models"]:
        selected = scores.loc[scores.judge == model["id"]]
        pairs = list(zip(selected.id, selected.window, strict=True))
        if len(pairs) != len(set(pairs)) or set(pairs) != expected_pairs:
            raise ValueError("score coverage does not equal the assembled candidate/scenario set")
    return scores


def audit_outcome_identity(run, candidate, window, protocol, locks, process):
    expected = {
        "candidate_id": candidate["id"],
        "candidate_source_sha256": candidate["source_sha256"],
        "protocol_sha256": content_hash(protocol),
        "semantic_contract_sha256": protocol["semantic_contract_sha256"],
        "judgments_lock_sha256": locks["judgments"],
        "input_sha256": protocol["inputs"]["primary"]["price_sha256"],
        "worker_source_sha256": protocol["code_sha256"]["tools/paper_q2_study/replication_outcome_worker.py"],
        "block_id": candidate["block_id"],
    }
    if any(run.get(key) != value for key, value in expected.items()) or run["window"] != window:
        raise ValueError("outcome identity mismatch")
    started = datetime.fromisoformat(run["started_at_utc"])
    if started <= max(locks["score_time"], locks["analysis_time"]):
        raise ValueError("outcome precedes the score or analysis implementation lock")
    if process["timed_out"] or run["status"] not in TERMINAL_STATUSES:
        raise ValueError("unresolved infrastructure or resource-deferred outcome")
    if run["status"] == "completed":
        if (
            process["exit_code"] != 0
            or run["input_sha256_after_run"] != expected["input_sha256"]
            or run["source_sha256_after_run"] != candidate["source_sha256"]
        ):
            raise ValueError("completed outcome has failed process or mutated source/input")
    if run["status"] == "evaluation_failed":
        error = str(run.get("error", ""))
        infrastructure = (
            "MemoryError",
            "PermissionError",
            "OSError",
            "TimeoutError",
            "source or input mutated",
            "runtime imported outside",
            "candidate overlay",
            "input identity",
            "resource",
        )
        if not error or any(token.casefold() in error.casefold() for token in infrastructure):
            raise ValueError("failed evaluation needs infrastructure adjudication; no zero imputation")


def financial_fields(run, target):
    valid = run["status"] == "completed"
    metrics = (run.get("metrics") or {}) if valid else {}
    values = [metrics.get(key) for key in ("cum_return", "max_drawdown", "actual_segment_win_rate")]
    if any(value is not None and not math.isfinite(value) for value in values):
        raise ValueError("nonfinite financial metric")
    if valid and any(value is None for value in values):
        inactive = (
            metrics.get("signal_stock_count") == 0
            and metrics.get("actual_segment_trade_count") == 0
            and metrics.get("actual_segment_win_rate") == 0
        )
        if not inactive:
            raise ValueError("unexplained missing financial metric")
    achieved = bool(valid and run["objective"]["passed"])
    recomputed = bool(
        valid
        and all(value is not None for value in values)
        and values[0] >= target["cum_return_gte"]
        and values[1] <= target["max_drawdown_lte"]
        and values[2] >= target["actual_segment_win_rate_gte"]
    )
    if achieved != recomputed:
        raise ValueError("qualification label disagrees with the frozen task")
    segments = metrics.get("actual_segment_trade_count")
    return {
        "valid": valid,
        "achieved": achieved,
        "active_achieved": bool(achieved and segments is not None and segments >= 12),
        "return": metrics.get("cum_return"),
        "drawdown": metrics.get("max_drawdown"),
        "win_rate": metrics.get("actual_segment_win_rate"),
        "segments": segments,
        "signal_stock_count": metrics.get("signal_stock_count"),
    }


def outcome_record(root, protocol, candidate, window, locks, identities):
    base = {
        "id": candidate["id"],
        "window": window["id"],
        "family_id": candidate["family_id"],
        "block_id": candidate["block_id"],
        "generator_id": candidate["generator_id"],
        "generation_job": candidate["generation_job"],
        "assembly_status": candidate["assembly_status"],
    }
    if candidate["assembly_status"] != "completed":
        return {
            **base,
            "status": "generation_failed",
            **financial_fields({"status": "generation_failed"}, protocol["execution"]["joint_target"]),
            "wall_sec": 0.0,
            "attempts": 0,
            "error": candidate.get("error"),
        }
    directory = root / "formal/outcomes/primary" / window["id"] / candidate["id"]
    launcher = root / "formal/launcher/primary" / window["id"] / candidate["id"]
    paths = sorted(launcher.glob("run_*/attempt.json"), key=lambda p: str(p).casefold())
    if not paths or len(paths) > protocol["measurement"]["maximum_infrastructure_retries"] + 1:
        raise ValueError("missing outcome or excessive outcome attempts")
    processes = [record_hash(root, path, identities) for path in paths]
    runs = []
    for path in paths:
        measurement = directory / path.parent.name / "measurement.json"
        runs.append(record_hash(root, measurement, identities) if measurement.exists() else None)
    run = runs[-1]
    if run is None:
        raise ValueError("unresolved missing outcome measurement")
    audit_outcome_identity(run, candidate, window, protocol, locks, processes[-1])
    for attempt, process in zip(runs[:-1], processes[:-1], strict=True):
        if attempt is not None and attempt["status"] != "deferred_resource" and not process["timed_out"]:
            raise ValueError("a completed/invalid financial outcome was rerun")
    return {
        **base,
        "status": run["status"],
        **financial_fields(run, protocol["execution"]["joint_target"]),
        "wall_sec": sum(row["wall_sec"] for row in processes),
        "attempts": len(processes),
        "session_sec": run.get("session_wall_sec"),
        "precheck_sec": run.get("precheck_wall_sec"),
        "peak_rss_bytes": max(row["peak_process_tree_rss_bytes"] for row in processes),
        "error": run.get("error"),
        "financial_digest": run.get("financial_digest"),
        "measurement": (directory / paths[-1].parent.name / "measurement.json").relative_to(root).as_posix(),
    }


def collect(root: Path):
    identities = {}
    protocol = record_hash(root, root / "formal/protocol.json", identities)
    if content_hash(protocol) != (root / "formal/protocol.sha256").read_text().strip():
        raise ValueError("protocol changed")
    for path in sorted((root / "formal/amendments").glob("*.json"), key=lambda path: str(path).casefold()):
        amendment = record_hash(root, path, identities)
        if amendment["base_protocol_sha256"] != content_hash(protocol):
            raise ValueError("amendment/protocol binding mismatch")
    manifest = record_hash(root, root / "formal/candidate_manifest.json", identities)
    locked = record_hash(root, root / "formal/judgments_locked.json", identities)
    analysis = record_hash(root, root / "formal/analysis_lock.json", identities)
    if any(record["protocol_sha256"] != content_hash(protocol) for record in (manifest, locked, analysis)):
        raise ValueError("cohort/score/analysis protocol mismatch")
    if locked["candidate_manifest_sha256"] != identities["formal/candidate_manifest.json"]:
        raise ValueError("candidate manifest changed after scoring")
    expected = {row["id"] for row in protocol["candidates"]}
    candidates = manifest["candidates"]
    if len(candidates) != len(expected) or {row["id"] for row in candidates} != expected:
        raise ValueError("candidate funnel differs from the fixed requested cohort")
    costs = model_call_records(root, protocol, identities)
    scores = audit_scores(root, protocol, manifest, locked, costs, identities)
    locks = {
        "judgments": identities["formal/judgments_locked.json"],
        "score_time": datetime.fromisoformat(locked["locked_at_utc"]),
        "analysis_time": datetime.fromisoformat(analysis["locked_at_utc"]),
    }
    rows, fingerprints = [], []
    for candidate in candidates:
        if candidate["assembly_status"] == "completed":
            source = root / "formal/candidates" / Path(candidate["source_path"]).name
            if sha256_file(source) != candidate["source_sha256"]:
                raise ValueError("frozen candidate source changed")
            identities[source.relative_to(root).as_posix()] = candidate["source_sha256"]
            tree = ast.parse(candidate["source"])
            functions = ast.Module(
                body=[x for x in tree.body if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))], type_ignores=[]
            )
            fingerprints.append(
                {
                    "id": candidate["id"],
                    "function_ast_hash": hashlib.sha256(
                        ast.dump(functions, include_attributes=False).encode()
                    ).hexdigest(),
                    "ast_nodes": sum(1 for _ in ast.walk(tree)),
                }
            )
        for window in protocol["execution"]["windows"]:
            rows.append(outcome_record(root, protocol, candidate, window, locks, identities))
    frame = pd.DataFrame(rows)
    for model in protocol["models"]:
        selected = scores.loc[scores.judge == model["id"]].drop(columns="judge")
        selected = selected.rename(
            columns={name: f"{model['id']}_{name}" for name in ("joint", "positive", "plausibility")}
        )
        frame = frame.merge(selected, on=["id", "window"], how="left", validate="one_to_one")
    return frame, {
        "protocol": protocol,
        "model_costs": costs,
        "measurement_hashes": identities,
        "fingerprints": fingerprints,
    }
