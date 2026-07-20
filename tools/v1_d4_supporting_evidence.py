"""Bind fixed TopN and Web generation evidence into the formal V1 D4 report."""
from __future__ import annotations

from collections.abc import Mapping
import hashlib
import json
from pathlib import Path


FORMAL_WEB_STRATEGY_COUNT = 14


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_json(path: Path, *, label: str) -> dict[str, object]:
    if not path.is_file():
        raise ValueError(f"D4 {label} evidence is missing: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"D4 {label} evidence is invalid: {path}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"D4 {label} evidence must be a JSON object")
    return payload


def _topn_evidence(path: Path, *, expected_date: str) -> dict[str, object]:
    payload = _load_json(path, label="TopN")
    if payload.get("ok") is not True or payload.get("status") != "topn_slice_ok":
        raise ValueError("D4 TopN evidence did not complete successfully")
    if payload.get("trade_date") != expected_date or int(payload.get("rows") or 0) <= 0:
        raise ValueError("D4 TopN evidence does not match the fixed non-empty date slice")
    input_path = Path(str(payload.get("input_path") or ""))
    if not input_path.is_file():
        raise ValueError(f"D4 TopN input artifact is missing: {input_path}")
    return {
        "ok": True,
        "path": str(path.resolve()),
        "sha256": _sha256_file(path),
        "trade_date": expected_date,
        "rows": int(payload["rows"]),
        "input_path": str(input_path.resolve()),
        "input_sha256": _sha256_file(input_path),
    }


def _ordered_strategy_names(entries: list[object], *, label: str) -> list[str]:
    if not all(isinstance(item, Mapping) for item in entries):
        raise ValueError(f"D4 Web cache {label} entries must all be objects")
    names = [str(item.get("name") or "") for item in entries if isinstance(item, Mapping)]
    if any(not name.strip() or name != name.strip() for name in names):
        raise ValueError(f"D4 Web cache {label} contains an empty or invalid strategy name")
    if len(set(names)) != len(names):
        raise ValueError(f"D4 Web cache {label} contains duplicate strategy names")
    if names != sorted(names, key=str.casefold):
        raise ValueError(f"D4 Web cache {label} strategy names are not deterministically sorted")
    return names


def _web_evidence(path: Path) -> dict[str, object]:
    payload = _load_json(path, label="Web cache rebuild")
    archive = payload.get("archive")
    summary = payload.get("summary")
    results = payload.get("results")
    if payload.get("schema_version") != 2 or payload.get("artifact_type") != "web_cache_rebuild_report":
        raise ValueError("D4 Web cache report has an unsupported schema")
    if not isinstance(summary, Mapping) or not isinstance(results, list) or not isinstance(archive, list):
        raise ValueError("D4 Web cache report is missing archive/summary/results")
    names = _ordered_strategy_names(results, label="results")
    archive_names = _ordered_strategy_names(archive, label="archive")
    if len(names) != FORMAL_WEB_STRATEGY_COUNT or set(names) != set(archive_names):
        raise ValueError("D4 Web cache report does not cover the frozen 14-strategy set")
    count = int(summary.get("strategy_count") or 0)
    succeeded = int(summary.get("succeeded") or 0)
    result_ok = all(
        isinstance(item, Mapping)
        and item.get("ok") is True
        and item.get("status") == "completed"
        and bool(item.get("generation_id"))
        for item in results
    )
    summary_ok = (
        count == succeeded == len(results)
        and int(summary.get("failed") or 0) == 0
        and float(summary.get("elapsed_sec") or 0.0) > 0.0
        and int(summary.get("generation_size_bytes") or 0) > 0
        and int(summary.get("peak_rss_bytes") or 0) > 0
    )
    if not result_ok or not summary_ok:
        raise ValueError("D4 Web cache report did not complete a deterministic full rebuild")
    return {
        "ok": True,
        "path": str(path.resolve()),
        "sha256": _sha256_file(path),
        "strategy_count": count,
        "strategy_names": names,
        "elapsed_sec": float(summary["elapsed_sec"]),
        "generation_size_bytes": int(summary["generation_size_bytes"]),
        "peak_rss_bytes": int(summary["peak_rss_bytes"]),
    }


def load_supporting_evidence(
    *,
    web_cache_report: Path,
    topn_report: Path,
    topn_date: str,
) -> dict[str, object]:
    return {
        "ok": True,
        "topn_slice": _topn_evidence(Path(topn_report), expected_date=topn_date),
        "web_cache_rebuild": _web_evidence(Path(web_cache_report)),
    }


__all__ = ["load_supporting_evidence"]
