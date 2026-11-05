"""Synthetic semantic-packet smoke only; no new financial candidate/outcome."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import content_hash, read_json, write_json_new
from tools.paper_q2_study.replication_model_calls import measured_call
from tools.paper_q2_study.replication_semantics import execution_contract


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    study = ROOT / "output/paper_q2_20261028"
    target = study / "replication_20261030/pilot_semantics"
    original = read_json(study / "formal/protocol.json")
    semantics = execution_contract(original["execution"])
    expected = {
        "unsold_cycle_win_rate": 0.0,
        "partial_cycle_return": 0.1,
        "two_slot_end_cash": 1982.0,
        "two_slot_end_equity": 10382.0,
        "two_slot_joint_qualification": False,
        "cash_buffer_on_5000_cash": 250.0,
        "star_250_request_is_quantity_valid": True,
        "no_signal_joint_qualification": False,
    }
    schema = {
        "type": "object",
        "properties": {
            key: {"type": "boolean" if isinstance(value, bool) else "number"} for key, value in expected.items()
        },
        "required": list(expected),
        "additionalProperties": False,
    }
    for model in original["models"]:
        packet = {
            "role": "synthetic_semantic_packet_smoke",
            "protocol_sha256": content_hash(semantics),
            "job_id": f"semantic_smoke_{model['id']}",
            "prompt": "Use no tools, files, network, other agents or prior conversations. This is a deterministic task-definition smoke check, not a strategy-performance observation. Read the complete simulator contract and return the schema answers. Use its worked cases for unsold_cycle_win_rate, partial_cycle_return, two_slot_end_cash, two_slot_end_equity, two_slot_joint_qualification. Additionally give the buffer amount with cash=5000/equity=10000, whether a STAR buy request for 250 units satisfies only the quantity rule, and whether the no-entry path qualifies.\n"
            + json.dumps(semantics, ensure_ascii=False, indent=2),
            "schema": schema,
        }
        write_json_new(target / model["id"] / "packet.json", packet)
        if args.prepare_only:
            continue
        result = measured_call(packet, target / model["id"], model)
        if result["status"] != "completed":
            raise RuntimeError("semantic smoke model call did not complete")
        answers = result["answer"]
        checks = {
            key: answers.get(key) == value
            if isinstance(value, bool)
            else isinstance(answers.get(key), (int, float)) and abs(answers[key] - value) < 1e-10
            for key, value in expected.items()
        }
        report = {
            "model_id": model["id"],
            "checks": checks,
            "all_passed": all(checks.values()),
            "cost_sec": result["wall_sec"],
            "scope": "synthetic contract/transport smoke; not evidence that all future model predictions interpret every rule correctly",
            "contract_sha256": content_hash(semantics),
        }
        write_json_new(target / model["id"] / "semantic_check.json", report)
        print(json.dumps(report), flush=True)
        if not report["all_passed"]:
            return 1
    write_json_new(target / "semantic_contract.json", semantics)
    if args.prepare_only:
        print(
            json.dumps(
                {
                    "prepared_packets": len(original["models"]),
                    "contract_sha256": content_hash(semantics),
                    "directory": str(target),
                }
            ),
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
