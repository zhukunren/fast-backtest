"""Capture and compare semantic Web strategy result digests."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from web.cache_generation import resolve_current_web_cache


DIGEST_SCHEMA_VERSION = 2
_ARTIFACT_FILES = (
    "daily_holdings.json",
    "meta.json",
    "net_value.json",
    "position_changes.json",
    "positions.json",
    "trades.json",
)
_VOLATILE_KEYS = frozenset(
    {
        "created_at",
        "created_at_utc",
        "duration_sec",
        "finished_at",
        "generation_id",
        "latest_attempt_generation_id",
        "latest_attempt_evaluation_context_id",
        "latest_attempt_evaluation_id",
        "path",
        "physical_path",
        "run_id",
        "started_at",
        "stable_path",
        "timestamp",
        "updated_at",
        "cache_projection",
        "projection",
    }
)

_META_SEMANTIC_KEYS = (
    "artifact_type",
    "schema_version",
    "strategy_module",
    "strategy_meta",
    "backtest",
    "execution_policy",
    "risk_control",
    "diagnostics",
    "audit",
    "robustness",
    "result",
    "library_strategy",
    "universe",
)


def _canonicalize(value: Any, *, key: str | None = None) -> Any:
    if isinstance(value, dict):
        return {
            str(name): _canonicalize(item, key=str(name))
            for name, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())
            if str(name) not in _VOLATILE_KEYS
        }
    if isinstance(value, list):
        return [_canonicalize(item) for item in value]
    if isinstance(value, float):
        if value != value:
            return "NaN"
        if value == float("inf"):
            return "Infinity"
        if value == float("-inf"):
            return "-Infinity"
    return value


def _semantic_payload(payload: Any, filename: str) -> Any:
    """Keep result facts while excluding run identity and operational metadata."""
    if filename == "meta.json" and isinstance(payload, dict):
        selected = {
            key: payload[key]
            for key in _META_SEMANTIC_KEYS
            if key in payload
        }
        extra = payload.get("extra")
        if isinstance(extra, dict) and "status" in extra:
            selected["status"] = extra["status"]
        return _canonicalize(selected)
    return _canonicalize(payload)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"invalid JSON: {path}: {exc}") from exc


def _digest(value: Any) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _strategy_dirs(library_root: Path) -> list[Path]:
    if not library_root.is_dir():
        raise ValueError(f"Web strategy library root does not exist: {library_root}")
    return sorted(
        (
            path
            for path in library_root.iterdir()
            if path.is_dir() and not path.name.startswith((".", "_"))
        ),
        key=lambda path: path.name.casefold(),
    )


def _artifact_digest(snapshot: Any, filename: str) -> dict[str, Any] | None:
    entry_path = f"cache/{filename}"
    entries = snapshot.manifest.get("artifacts", [])
    registered = {
        str(item.get("relative_path")): item
        for item in entries
        if isinstance(item, dict)
    }
    if entry_path not in registered:
        return None
    path = snapshot.artifact_path(filename)
    payload = _semantic_payload(_read_json(path), filename)
    return {
        "sha256": _digest(payload),
        "payload": payload,
    }


def _capture_strategy(strategy_dir: Path) -> dict[str, Any]:
    snapshot = resolve_current_web_cache(strategy_dir, force_validate=True)
    artifacts: dict[str, Any] = {}
    for filename in _ARTIFACT_FILES:
        item = _artifact_digest(snapshot, filename)
        if item is not None:
            artifacts[filename] = item
    if not artifacts:
        raise ValueError(f"current Web cache has no registered artifacts: {strategy_dir.name}")
    artifact_digests = {
        filename: str(item["sha256"])
        for filename, item in sorted(artifacts.items(), key=lambda item: item[0].casefold())
    }
    return {
        "generation_id": snapshot.generation_id,
        "manifest_sha256": str(snapshot.generation.manifest.get("manifest_sha256") or ""),
        "artifact_digests": artifact_digests,
        "strategy_digest": _digest(artifact_digests),
        "artifacts": {filename: item["payload"] for filename, item in artifacts.items()},
    }


def capture(library_root: Path) -> dict[str, Any]:
    strategies: dict[str, Any] = {}
    for strategy_dir in _strategy_dirs(library_root):
        strategies[strategy_dir.name] = _capture_strategy(strategy_dir)
    strategy_digests = {
        name: str(item["strategy_digest"])
        for name, item in sorted(strategies.items(), key=lambda item: item[0].casefold())
    }
    return {
        "schema_version": DIGEST_SCHEMA_VERSION,
        "kind": "web_result_digest",
        "strategy_count": len(strategies),
        "aggregate_digest": _digest(strategy_digests),
        "strategies": strategies,
    }


def _first_difference(left: Any, right: Any, path: str = "$") -> dict[str, Any] | None:
    if type(left) is not type(right):
        return {"path": path, "baseline": left, "candidate": right}
    if isinstance(left, dict):
        keys = sorted(set(left) | set(right), key=str.casefold)
        for key in keys:
            child = f"{path}.{key}"
            if key not in left or key not in right:
                return {
                    "path": child,
                    "baseline": left.get(key),
                    "candidate": right.get(key),
                }
            difference = _first_difference(left[key], right[key], child)
            if difference is not None:
                return difference
        return None
    if isinstance(left, list):
        if len(left) != len(right):
            return {"path": f"{path}.length", "baseline": len(left), "candidate": len(right)}
        for index, (baseline, candidate) in enumerate(zip(left, right, strict=True)):
            difference = _first_difference(baseline, candidate, f"{path}[{index}]")
            if difference is not None:
                return difference
        return None
    return None if left == right else {"path": path, "baseline": left, "candidate": right}


def compare(baseline_path: Path, candidate_path: Path) -> dict[str, Any]:
    baseline = _read_json(baseline_path)
    candidate = _read_json(candidate_path)
    if not isinstance(baseline, dict) or not isinstance(candidate, dict):
        raise ValueError("digest reports must be JSON objects")
    baseline_strategies = baseline.get("strategies")
    candidate_strategies = candidate.get("strategies")
    if not isinstance(baseline_strategies, dict) or not isinstance(candidate_strategies, dict):
        raise ValueError("digest reports must contain strategies objects")

    checks: list[dict[str, Any]] = []
    for name in sorted(
        set(baseline_strategies) | set(candidate_strategies),
        key=str.casefold,
    ):
        left = baseline_strategies.get(name)
        right = candidate_strategies.get(name)
        left_comparable = (
            {
                "artifact_digests": left.get("artifact_digests"),
                "artifacts": left.get("artifacts"),
            }
            if isinstance(left, dict)
            else left
        )
        right_comparable = (
            {
                "artifact_digests": right.get("artifact_digests"),
                "artifacts": right.get("artifacts"),
            }
            if isinstance(right, dict)
            else right
        )
        difference = _first_difference(left_comparable, right_comparable, f"$.strategies.{name}")
        checks.append(
            {
                "strategy": name,
                "equal": difference is None,
                "baseline_digest": left.get("strategy_digest") if isinstance(left, dict) else None,
                "candidate_digest": right.get("strategy_digest") if isinstance(right, dict) else None,
                "first_difference": difference,
            }
        )
    equal = all(bool(item["equal"]) for item in checks) and set(baseline_strategies) == set(candidate_strategies)
    return {
        "schema_version": DIGEST_SCHEMA_VERSION,
        "kind": "web_result_digest_compare",
        "equal": equal,
        "baseline_aggregate_digest": baseline.get("aggregate_digest"),
        "candidate_aggregate_digest": candidate.get("aggregate_digest"),
        "checks": checks,
    }


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture or compare semantic Web strategy result digests")
    subparsers = parser.add_subparsers(dest="command", required=True)

    capture_parser = subparsers.add_parser("capture")
    capture_parser.add_argument("--library-root", type=Path, default=ROOT / "web" / "strategy_library")
    capture_parser.add_argument("--output", type=Path, required=True)

    compare_parser = subparsers.add_parser("compare")
    compare_parser.add_argument("--baseline", type=Path, required=True)
    compare_parser.add_argument("--candidate", type=Path, required=True)
    compare_parser.add_argument("--output", type=Path, required=True)

    args = parser.parse_args(argv)
    try:
        if args.command == "capture":
            payload = capture(args.library_root.resolve())
            _write(args.output, payload)
            print(json.dumps({"equal": True, "strategy_count": payload["strategy_count"], "output": str(args.output)}, ensure_ascii=False))
            return 0
        payload = compare(args.baseline, args.candidate)
        _write(args.output, payload)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if bool(payload["equal"]) else 1
    except Exception as exc:
        print(json.dumps({"equal": False, "error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
