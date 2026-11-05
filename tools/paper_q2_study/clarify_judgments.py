"""Pre-outcome sensitivity to an explicit engine-metric definition; original judgments remain primary."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study import formal_models
from tools.paper_q2_study.common import read_json, sha256_file, utc_now, write_json_new
from tools.paper_q2_study.persistent_model import CodexResearchServer

CLARIFICATION = """
Additional metric definition from the evaluated engine, supplied before any return outcomes:
The primary win-rate threshold refers to the engine-defined actual trade-segment win rate, NOT only completed sell transactions. A position cycle aggregates fills until the position returns to zero; a position still open at the window end can contribute a terminal marked segment. Terminal marking creates no liquidation fill and does not realize cash. The win rate is the fraction of segments with positive net segment return; zero-return segments are not wins; with no segments the rate is zero. Thus a high win rate with very few segments remains weak evidence. The >=12-segment analysis is a separately reported activity sensitivity and does not alter the primary joint target. Use the exact engine-native definition when predicting the joint target. No empirical outcomes or other judges' responses are available.
"""


def main() -> int:
    root = ROOT / "output/paper_q2_20261028"
    if (root / "formal/outcomes").exists():
        raise ValueError("clarification sensitivity must be fully locked before any formal outcomes")
    protocol, identity = formal_models.load_protocol(root)
    note_path = root / "formal/amendments/metric_clarification_01.json"
    if not note_path.exists():
        write_json_new(
            note_path,
            {
                "amendment_id": "metric_clarification_01",
                "base_protocol_sha256": identity,
                "created_at_utc": utc_now(),
                "status": "secondary sensitivity added before all financial outcomes",
                "reason": "Source inspection showed that engine-native trade segments may include terminal marks. The brief original context used the native metric name but did not spell out this projection.",
                "original_primary_endpoint_and_judgments_retained": True,
                "targets_and_execution_unchanged": True,
                "activity_threshold_definition": "12 engine-defined actual segments; the prior minimum_completed_segments field name is a terminology error, not a different metric",
                "clarification": CLARIFICATION,
                "formal_outcomes_exist": False,
            },
        )
    notes = read_json(note_path)
    if notes["base_protocol_sha256"] != identity:
        raise ValueError("clarification protocol mismatch")
    model_map = {row["id"]: row for row in protocol["models"]}
    session = utc_now().replace(":", "").replace("+", "_")
    server = CodexResearchServer(root / "formal/transport" / f"clarified_{session}")
    formal_models.SERVER = server
    jobs = []
    try:
        for packet_path in sorted(
            (root / "formal/judgments").glob("*/packet.json"), key=lambda path: str(path).casefold()
        ):
            original = read_json(packet_path)
            name = original["job_id"]
            model_id = name.split("_")[1]
            packet = {
                **original,
                "job_id": name + "_clarified",
                "context_sensitivity": "explicit_engine_metric",
                "clarification_sha256": sha256_file(note_path),
                "prompt": original["prompt"] + CLARIFICATION,
            }
            directory = root / "formal/judgments_clarified" / name
            result = formal_models.measured_call(
                packet, directory, model_map[model_id], protocol["measurement"]["model_timeout_sec"]
            )
            scores = (result.get("answer") or {}).get("scores", [])
            actual_ids = [row.get("id") for row in scores]
            valid = (
                result["status"] == "completed"
                and len(actual_ids) == len(set(actual_ids))
                and set(actual_ids) == set(packet["candidate_ids"])
            )
            jobs.append(
                {
                    "job_id": name,
                    "model_id": model_id,
                    "candidate_ids": packet["candidate_ids"],
                    "directory": str(directory.resolve()),
                    "valid": valid,
                    "elapsed_sec": result["elapsed_sec"],
                    "scores": scores if valid else [],
                    "result_status": result["status"],
                }
            )
            print(
                json.dumps(
                    {
                        "phase": "metric_clarification",
                        "job": name,
                        "status": result["status"],
                        "valid_ids": valid,
                        "elapsed_sec": result["elapsed_sec"],
                    }
                ),
                flush=True,
            )
    finally:
        server.close()
        formal_models.SERVER = None
    write_json_new(
        root / "formal/judgments_clarified_locked.json",
        {
            "schema_version": 1,
            "role": "formal_secondary_sensitivity",
            "protocol_sha256": identity,
            "amendment_sha256": sha256_file(note_path),
            "candidate_manifest_sha256": sha256_file(root / "formal/candidate_manifest.json"),
            "locked_at_utc": utc_now(),
            "jobs": jobs,
            "outcomes_observed": False,
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
