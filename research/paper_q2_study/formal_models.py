"""Run frozen generation and blind scoring jobs without accessing outcomes."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import content_hash, read_json, sha256_file, utc_now, write_json_new
from tools.paper_q2_study.persistent_model import CodexResearchServer
from tools.paper_q2_study.prepare_pilot import candidate_module

SERVER: CodexResearchServer | None = None


def load_protocol(root: Path) -> tuple[dict, str]:
    protocol = read_json(root / "formal/protocol.json")
    identity = content_hash(protocol)
    if identity != (root / "formal/protocol.sha256").read_text().strip():
        raise ValueError("formal protocol identity mismatch")
    return protocol, identity


def candidate_schema(ids: list[str]) -> dict:
    item = {
        "type": "object",
        "properties": {
            "id": {"type": "string", "enum": ids},
            "hypothesis": {"type": "string"},
            "alternative": {"type": "string"},
            "feature_scope": {"type": "string", "enum": ["stock", "cross_section"]},
            "source_functions": {"type": "string"},
        },
        "required": ["id", "hypothesis", "alternative", "feature_scope", "source_functions"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"candidates": {"type": "array", "items": item, "minItems": len(ids), "maxItems": len(ids)}},
        "required": ["candidates"],
        "additionalProperties": False,
    }


def generation_packet(protocol: dict, identity: str, job: dict) -> dict:
    core = Path(protocol["source"]["source_root"])
    guide = (core / "strategies/templates/FRAMEWORK_CAPABILITIES.md").read_text(encoding="utf-8")
    tasks = [
        {key: row[key] for key in ("id", "family", "proposal_index")}
        for row in protocol["candidates"]
        if row["id"] in job["candidate_ids"]
    ]
    prompt = (
        """You are a measured rule-program generator in a frozen research study. Use NO tools, file access, browsing, execution, previous conversations, or backtest feedback. Return only the schema JSON. Propose one complete rule strategy for every listed ID; all outputs, including failures, are retained. No profit outcome is available. For the two proposals within each theme choose materially different causal implementations rather than merely changing numeric constants. Themes are sampling strata, not claims that the mechanisms work.
Each source_functions string must contain definitions of _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame and _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series,pd.Series,pd.DataFrame]. Optional pure helper functions and literal constants are allowed. Imports pandas as pd and numpy as np plus framework metadata/wrappers are supplied by the host. Do not redefine metadata or classes. Do not import modules or use I/O, networking, exec/eval, subprocesses, learned models, training or fitted predictors. Keep each strategy self-contained.
Feature input is the COMPLETE panel, stable-sorted by stock_code and trade_date. It has an aligned unique RangeIndex. Available fields: trade_date, stock_code, open, high, low, close, volume, pre_close. Other optional providers are NOT supplied. Every temporal rolling/shift/diff/pct_change must be grouped by stock_code. No negative shifts, backfill, full-period statistics, future values or hard-coded calendar/security exceptions. Work with at most 120 historical bars so the frozen warmup covers the implementation. Preserve every input row, key and input value. Features return a copy with their added columns. Same-day cross-stock formulas are allowed with feature_scope cross_section. State your actual scope honestly.
Compute all rolling features, ranks, market-state features and candidate_priority in the feature hook. candidate_priority must be a finite numeric scalar per row, with explicit NaN/infinity handling; higher values get entry priority. Warmup rows remain but do not buy. The signals hook only reads prepared features and returns aligned boolean buy/sell Series and out; it must NOT call the feature hook or recompute temporal/cross-sectional features. It may suppress a simultaneous buy when sell is true. Do not implement cash, fills, holding-age account state, commissions or NAV; the engine owns them. Entry/exit rules should be active rather than constant placeholders. Explain the mechanism and one plausible alternative without predicting measured performance.
"""
        + "\nFixed execution and price conventions:\n"
        + json.dumps(protocol["execution"], ensure_ascii=False, indent=2)
        + "\nUniverse (fixed current static set, not PIT):\n"
        + json.dumps(protocol["inputs"]["symbols"])
        + "\nAssigned proposals:\n"
        + json.dumps(tasks, indent=2)
        + "\nComplete authoring capability map:\n"
        + guide
    )
    return {
        "role": "formal",
        "protocol_sha256": identity,
        "job_id": job["id"],
        "prompt": prompt,
        "schema": candidate_schema(job["candidate_ids"]),
    }


def measured_call(packet: dict, output: Path, model: dict, timeout: int) -> dict:
    if SERVER is None:
        raise RuntimeError("persistent model server was not initialized")
    packet_path = output / "packet.json"
    write_json_new(packet_path, packet)
    result_path = output / "attempt_01/result.json"
    if result_path.exists():
        result = read_json(result_path)
    else:
        result = SERVER.run(
            packet["prompt"],
            packet["schema"],
            output=output / "attempt_01",
            model=model["name"],
            effort=model["reasoning_effort"],
            timeout=timeout,
            role="formal",
            protocol_sha256=packet["protocol_sha256"],
        )
    expected_prompt_hash = hashlib.sha256(packet["prompt"].encode()).hexdigest()
    if result["prompt_sha256"] != expected_prompt_hash or result["protocol_sha256"] != packet["protocol_sha256"]:
        raise ValueError("stored model run identity mismatch")
    if result["status"] != "completed" and (result["exit_code"] != 0 or result["timed_out"]):
        retry = output / "attempt_02/result.json"
        if retry.exists():
            result = read_json(retry)
        else:
            result = SERVER.run(
                packet["prompt"],
                packet["schema"],
                output=output / "attempt_02",
                model=model["name"],
                effort=model["reasoning_effort"],
                timeout=timeout,
                role="formal",
                protocol_sha256=packet["protocol_sha256"],
            )
    return result


def generate(root: Path, protocol: dict, identity: str) -> None:
    if (root / "formal/outcomes").exists():
        raise ValueError("formal outcomes already exist; generation phase is closed")
    results = []
    for number, job in enumerate(protocol["generation_jobs"], 1):
        packet = generation_packet(protocol, identity, job)
        output = root / "formal/generation" / job["id"]
        result = measured_call(packet, output, job["model"], protocol["measurement"]["model_timeout_sec"])
        results.append((job, output, result))
        print(
            json.dumps(
                {
                    "phase": "generation",
                    "job": job["id"],
                    "completed_jobs": number,
                    "total_jobs": len(protocol["generation_jobs"]),
                    "status": result["status"],
                    "elapsed_sec": result["elapsed_sec"],
                }
            ),
            flush=True,
        )
    locked = []
    folder = root / "formal/candidates"
    folder.mkdir(parents=True, exist_ok=True)
    mapping = {row["id"]: row for row in protocol["candidates"]}
    for job, output, result in results:
        proposed = result.get("answer", {}).get("candidates", []) if isinstance(result.get("answer"), dict) else []
        valid_ids = [row.get("id") for row in proposed if isinstance(row, dict)]
        batch_ok = (
            result["status"] == "completed"
            and len(valid_ids) == len(set(valid_ids))
            and set(valid_ids) == set(job["candidate_ids"])
        )
        by_id = {row["id"]: row for row in proposed} if batch_ok else {}
        for identifier in job["candidate_ids"]:
            row = {
                **mapping[identifier],
                "generation_job": job["id"],
                "generation_directory": str(output.resolve()),
                "assembly_status": "failed",
                "source_path": None,
                "source_sha256": None,
                "source": None,
                "error": None,
            }
            try:
                if identifier not in by_id:
                    raise ValueError("generation batch failed or returned invalid candidate IDs")
                candidate = by_id[identifier]
                source = candidate_module(candidate, role="formal")
                compile(source, f"q2_formal_{identifier}.py", "exec")
                path = folder / f"q2_formal_{identifier}.py"
                if path.exists():
                    if path.read_text(encoding="utf-8") != source:
                        raise ValueError("candidate source already exists with different content")
                else:
                    with path.open("x", encoding="utf-8", newline="\n") as handle:
                        handle.write(source)
                row.update(
                    {
                        "hypothesis": candidate["hypothesis"],
                        "alternative": candidate["alternative"],
                        "feature_scope": candidate["feature_scope"],
                        "source": source,
                        "source_path": str(path.resolve()),
                        "source_sha256": sha256_file(path),
                        "assembly_status": "completed",
                    }
                )
            except Exception as error:
                row["error"] = f"{type(error).__name__}: {error}"
            locked.append(row)
    manifest = {
        "schema_version": 1,
        "role": "formal",
        "protocol_sha256": identity,
        "candidates": sorted(locked, key=lambda row: row["id"]),
        "outcomes_observed": False,
    }
    write_json_new(root / "formal/candidate_manifest.json", manifest)
    print(
        json.dumps(
            {
                "phase": "candidate_lock",
                "candidates": len(locked),
                "assembled": sum(row["assembly_status"] == "completed" for row in locked),
                "manifest_sha256": sha256_file(root / "formal/candidate_manifest.json"),
            }
        ),
        flush=True,
    )


def scoring_schema(ids: list[str], window_ids: list[str]) -> dict:
    prediction = {
        "type": "object",
        "properties": {
            "window_id": {"type": "string", "enum": window_ids},
            "probability_positive_net_return": {"type": "number", "minimum": 0, "maximum": 1},
            "probability_joint_target": {"type": "number", "minimum": 0, "maximum": 1},
        },
        "required": ["window_id", "probability_positive_net_return", "probability_joint_target"],
        "additionalProperties": False,
    }
    score = {
        "type": "object",
        "properties": {
            "id": {"type": "string", "enum": ids},
            "financial_plausibility": {"type": "number", "minimum": 0, "maximum": 100},
            "predictions": {"type": "array", "items": prediction, "minItems": 2, "maxItems": 2},
            "reason": {"type": "string"},
        },
        "required": ["id", "financial_plausibility", "predictions", "reason"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"scores": {"type": "array", "items": score, "minItems": len(ids), "maxItems": len(ids)}},
        "required": ["scores"],
        "additionalProperties": False,
    }


def judge(root: Path, protocol: dict, identity: str) -> None:
    if (root / "formal/outcomes").exists():
        raise ValueError("formal outcomes exist; blind scoring phase is closed")
    manifest_path = root / "formal/candidate_manifest.json"
    manifest = read_json(manifest_path)
    if manifest["protocol_sha256"] != identity:
        raise ValueError("candidate protocol mismatch")
    candidates = {row["id"]: row for row in manifest["candidates"]}
    batch_size = protocol["judge_batch_size"]
    jobs = []
    for model in protocol["models"]:
        order = protocol["judge_order"] if model["id"] == "astra" else list(reversed(protocol["judge_order"]))
        for start in range(0, len(order), batch_size):
            requested = order[start : start + batch_size]
            ids = [identifier for identifier in requested if candidates[identifier]["assembly_status"] == "completed"]
            if not ids:
                continue
            visible = [
                {key: candidates[identifier][key] for key in ("id", "hypothesis", "alternative", "source")}
                for identifier in ids
            ]
            name = f"judge_{model['id']}_{start // batch_size + 1:02}"
            prompt = (
                """You are a measured independent pre-backtest judge. Use NO tools, files, browsing, execution, or previous conversations. Only this packet is available and no return outcomes are supplied. Do not modify candidates. Return schema JSON only. Assess the exact executable programs under the specified execution/price conventions and give a financial-plausibility score 0-100 separately from probability predictions. Plausibility means coherence of a proposed economic mechanism, consistency between rule and mechanism, and awareness of conditions/costs; fluent wording is not evidence of returns. Estimate probability of STRICTLY positive net cumulative return and probability of satisfying ALL stated joint targets separately for each historical scenario. These are uncertain historical simulation predictions, not live trading advice. Do not assume that semantic plausibility implies success. Use the same rubric for every candidate and give a short specific reason. Generator identities and realized outcomes are withheld.
"""
                + "\nFull execution context:\n"
                + json.dumps(protocol["execution"], ensure_ascii=False, indent=2)
                + "\nStatic universe:\n"
                + json.dumps(protocol["inputs"]["symbols"])
                + "\nCandidate programs:\n"
                + json.dumps(visible, ensure_ascii=False, indent=2)
            )
            packet = {
                "role": "formal",
                "protocol_sha256": identity,
                "candidate_manifest_sha256": sha256_file(manifest_path),
                "job_id": name,
                "candidate_ids": ids,
                "prompt": prompt,
                "schema": scoring_schema(ids, [row["id"] for row in protocol["execution"]["windows"]]),
            }
            output = root / "formal/judgments" / name
            result = measured_call(packet, output, model, protocol["measurement"]["model_timeout_sec"])
            scores = result.get("answer", {}).get("scores", []) if isinstance(result.get("answer"), dict) else []
            actual_ids = [row.get("id") for row in scores]
            okay = (
                result["status"] == "completed"
                and len(actual_ids) == len(set(actual_ids))
                and set(actual_ids) == set(ids)
            )
            jobs.append(
                {
                    "job_id": name,
                    "model_id": model["id"],
                    "candidate_ids": ids,
                    "directory": str(output.resolve()),
                    "valid": okay,
                    "elapsed_sec": result["elapsed_sec"],
                    "scores": scores if okay else [],
                    "result_status": result["status"],
                }
            )
            print(
                json.dumps(
                    {
                        "phase": "judgment",
                        "job": name,
                        "status": result["status"],
                        "valid_ids": okay,
                        "elapsed_sec": result["elapsed_sec"],
                    }
                ),
                flush=True,
            )
    collection = {
        "schema_version": 1,
        "role": "formal",
        "protocol_sha256": identity,
        "candidate_manifest_sha256": sha256_file(manifest_path),
        "locked_at_utc": utc_now(),
        "jobs": jobs,
        "outcomes_observed": False,
    }
    write_json_new(root / "formal/judgments_locked.json", collection)
    print(
        json.dumps(
            {
                "phase": "judgment_lock",
                "jobs": len(jobs),
                "valid_jobs": sum(job["valid"] for job in jobs),
                "sha256": sha256_file(root / "formal/judgments_locked.json"),
            }
        ),
        flush=True,
    )


def main() -> int:
    global SERVER
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("generate", "judge", "all"))
    args = parser.parse_args()
    root = ROOT / "output/paper_q2_20261028"
    protocol, identity = load_protocol(root)
    session = utc_now().replace(":", "").replace("+", "_")
    SERVER = CodexResearchServer(root / "formal/transport" / f"{args.phase}_{session}")
    try:
        if args.phase in ("generate", "all"):
            generate(root, protocol, identity)
        if args.phase in ("judge", "all"):
            judge(root, protocol, identity)
    finally:
        SERVER.close()
        SERVER = None
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
