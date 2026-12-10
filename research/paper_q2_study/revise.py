"""Create auditable post hoc revision results from unmodified frozen evidence."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import read_json, sha256_file
from tools.paper_q2_study.revision_analysis import (
    activity,
    call_table,
    group_relationships,
    grouping_map,
    screening_diagnostics,
    stationary_crossovers,
)
from tools.paper_q2_study.revision_replay import analyze_replays


def clean(value):
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, (float, np.floating)) and not np.isfinite(value):
        return None
    if isinstance(value, np.generic):
        return value.item()
    return value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT / "output/paper_q2_20261028")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--repetitions", type=int, default=10000)
    args = parser.parse_args()
    destination = args.output or args.root / "revision01"
    destination.mkdir(parents=True, exist_ok=True)
    original_path = args.root / "formal/analysis/results.json"
    identity = sha256_file(original_path)
    original = read_json(original_path)
    frame = pd.DataFrame(original["candidate_records"])
    mapping = grouping_map(args.root, frame)
    print("grouping and screening diagnostics", flush=True)
    diagnostics, features = screening_diagnostics(args.root, frame, mapping, args.repetitions)
    print("paired schedule and multiplier replays", flush=True)
    replay = analyze_replays(frame, original["model_costs"], args.repetitions)
    print("trade activity reconstruction", flush=True)
    activity_rows = activity(args.root, frame)
    calls = call_table(args.root)
    result = clean(
        {
            "schema_version": 1,
            "role": "post_hoc_major_revision",
            "original_results_sha256": identity,
            "original_protocol_sha256": original["protocol_sha256"],
            "repetitions": args.repetitions,
            "seed": 20261030,
            "dependency_map": group_relationships(mapping),
            "screening": diagnostics,
            "crossovers": stationary_crossovers(frame, original["model_costs"]),
            "replay": replay,
            "activity": activity_rows,
            "calls": calls,
            "implementation_sha256": {
                p.name: sha256_file(p)
                for p in [
                    Path(__file__).with_name(name)
                    for name in ("revise.py", "revision_analysis.py", "revision_replay.py")
                ]
            },
        }
    )
    mapping.to_csv(destination / "candidate_grouping.csv", index=False)
    features.to_csv(destination / "static_features.csv", index=False)
    frame.to_csv(destination / "candidate_results_and_scores.csv", index=False)
    pd.DataFrame(activity_rows).drop(columns=["source_sha256"], errors="ignore").to_csv(
        destination / "candidate_activity.csv", index=False
    )
    pd.DataFrame(calls).to_csv(destination / "call_costs.csv", index=False)
    for kind, rows in replay.items():
        pd.DataFrame(rows).to_csv(destination / f"{kind}.csv", index=False)
    (destination / "results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    if sha256_file(original_path) != identity:
        raise RuntimeError("original analysis was modified")
    print(
        json.dumps(
            {
                "output": str(destination / "results.json"),
                "paired_judges": diagnostics["paired_judges"],
                "dependency_map": result["dependency_map"],
                "activity_rows": len(activity_rows),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
