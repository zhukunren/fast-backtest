"""One fresh, tool-disabled model process for a bounded replication attempt."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import read_json, sha256_file, utc_now, write_json_new
from tools.paper_q2_study.persistent_model import CodexResearchServer


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--effort", default="medium")
    parser.add_argument("--timeout", type=int, default=360)
    args = parser.parse_args()
    packet = read_json(args.packet)
    start, began = time.perf_counter(), utc_now()
    server, result = None, None
    record = {
        "role": packet["role"],
        "job_id": packet["job_id"],
        "packet_sha256": sha256_file(args.packet),
        "started_at_utc": began,
        "status": "failed",
        "model": args.model,
    }
    try:
        server = CodexResearchServer(args.output / "transport")
        result = server.run(
            packet["prompt"],
            packet["schema"],
            output=args.output / "response",
            model=args.model,
            effort=args.effort,
            timeout=args.timeout,
            role=packet["role"],
            protocol_sha256=packet["protocol_sha256"],
        )
        record.update(
            status=result["status"], model_call_elapsed_sec=result["elapsed_sec"], server_startup_sec=server.startup_sec
        )
    except Exception as error:
        record["error"] = f"{type(error).__name__}: {error}"
    finally:
        if server is not None:
            try:
                server.close()
            except Exception as error:
                record["cleanup_error"] = f"{type(error).__name__}: {error}"
        record.update(
            finished_at_utc=utc_now(),
            wrapper_wall_sec=time.perf_counter() - start,
            implementation_sha256=sha256_file(Path(__file__)),
        )
        write_json_new(args.output / "measurement.json", record)
        print(json.dumps(record, ensure_ascii=False), flush=True)
    return 0 if result is not None and result["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
