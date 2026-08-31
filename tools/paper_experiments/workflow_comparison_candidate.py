from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from . import workflow_comparison_contracts as workflow_contracts
from .common import read_json, sha256_bytes, sha256_file, write_json


ROOT = Path(__file__).resolve().parents[2]

def run_candidate(
    *,
    protocol_path: Path,
    source: str,
    output_dir: Path,
    timeout_sec: float,
    definitions: Sequence[tuple[str, str, float]],
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=False)
    source_path = output_dir / "candidate.py"
    source_path.write_text(source, encoding="utf-8", newline="\n")
    command = [
        sys.executable,
        "-m",
        "tools.paper_experiments.workflow_comparison_worker",
        "--protocol",
        str(protocol_path),
        "--source",
        str(source_path),
        "--output-dir",
        str(output_dir / "backtest"),
    ]
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            command,
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=timeout_sec,
        )
        timed_out = False
        return_code = int(completed.returncode)
        stdout = completed.stdout
        stderr = completed.stderr
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        return_code = -1
        stdout = str(exc.stdout or "")
        stderr = str(exc.stderr or "")
    wall_sec = time.perf_counter() - started
    (output_dir / "stdout.txt").write_text(stdout, encoding="utf-8")
    (output_dir / "stderr.txt").write_text(stderr, encoding="utf-8")
    summary_path = output_dir / "backtest" / "summary.json"
    if summary_path.is_file():
        summary = read_json(summary_path)
    else:
        summary = {
            "ok": False,
            "status": "worker_timeout" if timed_out else "worker_no_summary",
            "reason": (
                f"candidate evaluation exceeded {timeout_sec:.1f} s"
                if timed_out
                else f"candidate worker exited {return_code} without summary.json"
            ),
            "failure_stage": "paper_worker",
        }
    classification = workflow_contracts.classify_summary(summary, definitions=definitions)
    record = {
        "source_sha256": sha256_bytes(source.encode("utf-8")),
        "command": command,
        "return_code": return_code,
        "timed_out": timed_out,
        "wall_sec": wall_sec,
        "summary_path": str(summary_path),
        "summary_sha256": sha256_file(summary_path) if summary_path.is_file() else "",
        "summary": summary,
        "classification": classification,
    }
    write_json(output_dir / "evaluation.json", record)
    return record


def parse_failure_evaluation(
    reason: str,
    *,
    failure_stage: str = "candidate_parser",
) -> dict[str, Any]:
    summary = {
        "ok": False,
        "status": (
            "candidate_generation_failed"
            if failure_stage == "candidate_generator"
            else "candidate_parse_failed"
        ),
        "reason": reason,
        "failure_stage": failure_stage,
    }
    return {
        "source_sha256": "",
        "command": [],
        "return_code": -1,
        "timed_out": False,
        "wall_sec": 0.0,
        "summary_path": "",
        "summary_sha256": "",
        "summary": summary,
        "classification": {
            "state": "Invalid",
            "valid": False,
            "objective_checks": [],
            "failure_stage": failure_stage,
            "reason": reason,
        },
    }
