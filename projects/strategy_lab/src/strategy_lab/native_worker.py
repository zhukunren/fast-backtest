"""Owned native compiler subprocess entry; progress/checkpoints remain in SQLite."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .identity import write_json
from .native_resources import NativeMemoryLimit, checkpoint_counts


def main():
    for thread_variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS"):
        os.environ[thread_variable] = "1"
    from .native_generation import audit_native, generate_native

    parser = argparse.ArgumentParser()
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    args = parser.parse_args()
    request = json.loads(args.request.read_text(encoding="utf-8"))
    try:
        options = {name: request[name] for name in ("workers", "memory_budget_mb", "min_free_memory_mb")}
        options["compile_scratch"] = request.get("compile_scratch")
        if request["operation"] == "generate":
            result = generate_native(
                request["source"],
                request["output"],
                count=request["count"],
                seed=request["seed"],
                resume=request["resume"],
                max_proposals=request["max_proposals"],
                variants_per_assembly=request.get("variants_per_assembly", 1),
                **options,
            )
        elif request["operation"] == "audit":
            result = audit_native(request["output"], **options)
        else:
            raise ValueError("unknown native compiler worker operation")
    except NativeMemoryLimit as error:
        counts, resumable = checkpoint_counts(request["output"])
        result = {"status": "blocked_memory", "reason": str(error), "counts": counts, "resumable_checkpoint": resumable}
    except Exception as error:
        result = {"ok": False, "status": "failed", "error": str(error), "error_type": type(error).__name__}
    write_json(args.result, result)
    return 0 if result.get("status") not in {"failed", "blocked_memory"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
