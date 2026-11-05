"""Run two independent packet-only pilot judges before any outcomes are opened."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import read_json
from tools.paper_q2_study.run_model import run_model


def main() -> int:
    root = ROOT / "output/paper_q2_20261028"
    if (root / "pilot/outcomes").exists():
        raise ValueError("pilot outcomes already exist; do not add new pre-outcome judges")
    packet = read_json(root / "pilot/judgment_packet.json")
    jobs = (("judge_astra_001", "gpt-6-astra"), ("judge_sol_001", "gpt-6.1-sol"))
    failures = 0
    for name, model in jobs:
        output = root / "pilot" / name
        if (output / "result.json").exists():
            result = read_json(output / "result.json")
        else:
            result = run_model(
                packet["prompt"], packet["schema"], output=output, model=model, effort="low", timeout=240
            )
        failures += result["status"] != "completed"
        print(
            json.dumps(
                {
                    "run": name,
                    "model": model,
                    "status": result["status"],
                    "elapsed_sec": result["elapsed_sec"],
                    "answer": result["answer"],
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
