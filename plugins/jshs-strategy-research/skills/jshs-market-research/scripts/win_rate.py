"""Read the canonical trade-segment win rate from one selected authoring run."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def read_win_rate(run_dir: Path) -> dict:
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    request_path = run_dir / "request.json"
    request = json.loads(request_path.read_text(encoding="utf-8")) if request_path.is_file() else {}
    request.update(summary.get("request") or {})
    result = {
        "run_id": summary.get("run_id"),
        "module": summary.get("module") or request.get("module"),
        "source_sha256": (summary.get("identity") or {}).get("strategy_source_sha256"),
        "start_time": request.get("start_time"),
        "end_time": request.get("end_time"),
        "metric": "actual_segment_win_rate",
        "status": "unavailable",
        "trade_count": None,
        "win_rate": None,
    }
    if summary.get("run_valid") is not True:
        result["status"] = "invalid_run" if summary.get("run_valid") is False else "validity_unknown"
        return result
    metrics = summary.get("metrics")
    if not isinstance(metrics, dict):
        metrics = {}
    metrics_path = run_dir / "metrics.json"
    if not {"actual_segment_trade_count", "actual_segment_win_rate"}.issubset(metrics) and metrics_path.is_file():
        metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    if not isinstance(metrics, dict):
        return result
    count = metrics.get("actual_segment_trade_count")
    if type(count) is not int or count < 0:
        return result
    result["trade_count"] = count
    if count == 0:
        result["status"] = "no_sample"
        return result
    rate = metrics.get("actual_segment_win_rate")
    if type(rate) not in (int, float) or not math.isfinite(rate) or not 0 <= rate <= 1:
        return result
    result.update(status="available", win_rate=rate)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path, help="Directory containing the chosen run's summary.json")
    args = parser.parse_args()
    print(json.dumps(read_win_rate(args.run_dir), ensure_ascii=False, allow_nan=False))
