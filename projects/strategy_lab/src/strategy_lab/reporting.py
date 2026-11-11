from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

from .behavior import Diversity


def report_run(directory: Path, *, export_csv: Path | None = None) -> dict:
    directory = Path(directory).resolve()
    uri = (directory / "run.sqlite").as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    stream = None
    diversity = Diversity()
    try:
        counts = dict(connection.execute("SELECT state,COUNT(*) FROM tasks GROUP BY state"))
        result = {"counts": counts, "total": sum(counts.values()), "best_final_net_value": None}
        if export_csv is not None:
            target = Path(export_csv).resolve()
            if target.suffix.casefold() != ".csv":
                raise ValueError("summary export must use a .csv path")
            target.parent.mkdir(parents=True, exist_ok=True)
            stream = target.open("w", encoding="utf-8-sig", newline="")
            writer = csv.DictWriter(
                stream,
                fieldnames=[
                    "task_id",
                    "candidate_id",
                    "status",
                    "duration_sec",
                    "final_net_value",
                    "max_drawdown",
                    "error",
                    "logic_id",
                    "signal_fingerprint",
                    "equity_fingerprint",
                    "fill_fingerprint",
                ],
            )
            writer.writeheader()
        for task_id, candidate_id, encoded in connection.execute(
            "SELECT task_id,candidate_id,result_json FROM tasks WHERE result_json IS NOT NULL ORDER BY seq"
        ):
            payload = json.loads(encoded)
            metrics = payload.get("metrics") or {}
            evidence = payload.get("strategy_evidence") or {}
            if not isinstance(evidence, dict):
                evidence = {}
            if payload.get("status") in {"completed", "no_signal"}:
                diversity.add(evidence)
            value = metrics.get("final_net_value")
            if payload.get("status") == "completed" and value is not None:
                best = result["best_final_net_value"]
                if best is None or value > best["value"]:
                    result["best_final_net_value"] = {"candidate_id": candidate_id, "value": value}
            if stream is not None:
                writer.writerow(
                    {
                        "task_id": task_id,
                        "candidate_id": candidate_id,
                        "status": payload.get("status"),
                        "duration_sec": payload.get("duration_sec"),
                        "final_net_value": value,
                        "max_drawdown": metrics.get("max_drawdown"),
                        "error": payload.get("error"),
                        **{
                            key: evidence.get(key)
                            for key in ("logic_id", "signal_fingerprint", "equity_fingerprint", "fill_fingerprint")
                        },
                    }
                )
        if export_csv is not None:
            result["summary_csv"] = str(Path(export_csv).resolve())
        result["scope"] = "execution results; no profitability certification or promotion"
        result["diversity"] = diversity.report()
        return result
    finally:
        if stream:
            stream.close()
        connection.close()
        diversity.close()
