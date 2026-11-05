"""Retained whole-process costs and fixed retries for independent model calls."""

from __future__ import annotations

import hashlib
import sys
import time
from pathlib import Path

import psutil

from tools.paper_q2_study.common import read_json, utc_now, write_json_new
from tools.paper_q2_study.run_formal_outcomes import measured_process


def measured_call(packet, directory: Path, model, timeout=360, attempts=2):
    write_json_new(directory / "packet.json", packet)
    expected = hashlib.sha256(packet["prompt"].encode()).hexdigest()
    runs = []
    selected = None
    for number in range(1, attempts + 1):
        folder = directory / f"attempt_{number:02}"
        outer = folder / "process/attempt.json"
        if not outer.exists():
            if (folder / "process").exists():
                audit_path = folder / "process/interruption_audit.json"
                if not audit_path.exists():
                    raise RuntimeError("interrupted process attempt must be audited before resuming")
                audit = read_json(audit_path)
                if (
                    audit["protocol_sha256"] != packet["protocol_sha256"]
                    or audit["job_id"] != packet["job_id"]
                    or not audit["confirmed_no_owned_worker_at_audit"]
                    or audit["wall_sec"] is not None
                ):
                    raise ValueError("invalid interruption audit")
                runs.append(
                    {
                        "attempt": number,
                        "wall_sec": None,
                        "outer_exit": None,
                        "outer_timed_out": None,
                        "model_status": "interrupted_without_measurement",
                        "valid_completion": False,
                    }
                )
                continue
            while psutil.virtual_memory().available < 1024**3:
                print(f"[WAIT] replication model memory at {utc_now()}", flush=True)
                time.sleep(15)
            command = [
                sys.executable,
                "-u",
                "-X",
                "utf8",
                str(Path(__file__).with_name("replication_model_worker.py")),
                "--packet",
                str((directory / "packet.json").resolve()),
                "--output",
                str((folder / "model").resolve()),
                "--model",
                model["name"],
                "--effort",
                model["reasoning_effort"],
                "--timeout",
                str(timeout),
            ]
            measured_process(command, folder / "process", timeout + 240)
        process = read_json(outer)
        result_path = folder / "model/response/result.json"
        raw = read_json(result_path) if result_path.exists() else None
        if raw is not None and (
            raw["prompt_sha256"] != expected
            or raw["protocol_sha256"] != packet["protocol_sha256"]
            or raw["tool_events"]
        ):
            raise ValueError("model isolation or packet binding failed")
        valid = (
            raw is not None and raw["status"] == "completed" and process["exit_code"] == 0 and not process["timed_out"]
        )
        runs.append(
            {
                "attempt": number,
                "wall_sec": process["wall_sec"],
                "outer_exit": process["exit_code"],
                "outer_timed_out": process["timed_out"],
                "model_status": None if raw is None else raw["status"],
                "valid_completion": valid,
            }
        )
        if valid:
            selected = raw
            break
    result = {
        "role": packet["role"],
        "job_id": packet["job_id"],
        "model_id": model["id"],
        "protocol_sha256": packet["protocol_sha256"],
        "prompt_sha256": expected,
        "status": "completed" if selected is not None else "failed",
        "answer": None if selected is None else selected["answer"],
        "attempts": runs,
        "wall_sec": sum(x["wall_sec"] for x in runs) if all(x["wall_sec"] is not None for x in runs) else None,
        "successful_wall_sec": sum(x["wall_sec"] for x in runs if x["valid_completion"]),
        "cost_boundary": "entire fresh worker + app-server startup + thread + response + cleanup; failures/retries retained",
        "final_response": None if selected is None else f"attempt_{runs[-1]['attempt']:02}/model/response/result.json",
    }
    if any(x["wall_sec"] is None for x in runs):
        result["cost_measurement_complete"] = False
        result["observed_wall_sec_lower_bound"] = sum(x["wall_sec"] for x in runs if x["wall_sec"] is not None)
        result["unmeasured_attempts"] = [x["attempt"] for x in runs if x["wall_sec"] is None]
    write_json_new(directory / "completion.json", result)
    return result
