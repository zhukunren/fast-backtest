"""Full financial oracle measurements from immutable native selection cases.

Invoke separately for each implementation root/source, then compare results by
seq/selection/parameters. The ordinary CLI remains the full batch benchmark;
this serial oracle includes digest/SQLite overhead in its reported wall time.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--implementation-root", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--indices", default="1,2,3,5,8,13,21,34,55,89,144,233,377,610,900,1000")
    parser.add_argument("--feature-cache-mb", type=int, default=0)
    parser.add_argument("--raw-cache-mb", type=int, default=256)
    args = parser.parse_args()
    if args.output.exists() and any(args.output.iterdir()):
        parser.error("comparison output must be new/empty; preserve completed evidence")
    root = args.implementation_root.resolve()
    sys.path[:0] = [str(root), str(root / "projects/strategy_lab/src")]
    for name in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "NUMBA_NUM_THREADS",
    ):
        os.environ[name] = "1"
    from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result

    from strategy_lab.engine import EngineSession, load_profile
    from strategy_lab.identity import canonical, file_sha256, write_json
    from strategy_lab.measurement import resource_measurement
    from strategy_lab.native_module import NativeModuleProgram
    from strategy_lab.runtime_guard import RuntimeGuard

    args.output.mkdir(parents=True, exist_ok=True)
    cfg, _ = load_profile(args.profile.resolve(), output_root=args.output / "runtime")
    program = NativeModuleProgram(args.source.resolve())
    guard = RuntimeGuard.capture()
    catalog_sha = file_sha256(args.catalog)
    original = sqlite3.connect(args.catalog.resolve().as_uri() + "?mode=ro", uri=True)
    db = sqlite3.connect(args.output / "financial.sqlite")
    db.execute(
        "CREATE TABLE results(seq INTEGER PRIMARY KEY,old_candidate_id TEXT,candidate_id TEXT,"
        "selection_json TEXT,parameters_json TEXT,status TEXT,financial_digest TEXT,metrics_json TEXT,"
        "timings_json TEXT,cache_json TEXT)"
    )
    requested = {int(value) for value in args.indices.split(",") if value} if args.indices else None
    session = EngineSession(
        cfg,
        program,
        args.output,
        feature_cache_bytes=args.feature_cache_mb * 1024**2,
        raw_cache_bytes=args.raw_cache_mb * 1024**2,
    )
    count = digest_sec = 0
    try:
        with resource_measurement() as measured:
            for seq, old_id, selection_json, values_json in original.execute(
                "SELECT seq,candidate_id,selection_json,parameters_json FROM candidates ORDER BY seq"
            ):
                if requested is not None and seq not in requested:
                    continue
                guard.check()
                selection, values = json.loads(selection_json), json.loads(values_json)
                built = program.compile(selection, values)
                payload = {
                    "selection": selection,
                    "values": built["parameters"],
                    **{name: built[name] for name in ("assembly_id", "contract_hash", "plan_hash")},
                }
                outcome = session.execute(
                    {"candidate_id": built["candidate_id"], "parameters": payload}, include_result=True
                )
                started = time.perf_counter()
                financial = financial_digest_from_result(outcome["_run_result"])[0]
                digest_sec += time.perf_counter() - started
                guard.check()
                with db:
                    db.execute(
                        "INSERT INTO results VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (
                            seq,
                            old_id,
                            built["candidate_id"],
                            selection_json,
                            values_json,
                            outcome["status"],
                            financial,
                            canonical(outcome["metrics"]),
                            canonical(outcome["timings_sec"]),
                            canonical({"nodes": outcome.get("node_cache"), "raw": outcome["market_inputs"]}),
                        ),
                    )
                count += 1
                write_json(args.output / "progress.json", {"completed": count, "last_seq": seq})
                del outcome
        if catalog_sha != file_sha256(args.catalog):
            raise ValueError("frozen oracle case catalog changed during measurement")
        write_json(
            args.output / "comparison_measurement.json",
            {
                "completed": count,
                "catalog_sha256": catalog_sha,
                "source_sha256": program.source_sha256,
                "runtime": guard.snapshot["identity"],
                "measurement": measured,
                "financial_digest_sec": digest_sec,
                "scope": "serial full financial oracle; wall includes digest/SQLite; no batch-throughput claim",
            },
        )
    finally:
        session.close()
        original.close()
        db.close()


if __name__ == "__main__":
    main()
