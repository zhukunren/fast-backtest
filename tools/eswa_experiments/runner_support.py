"""Shared input, identity, and trajectory helpers for the ESWA runner."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping

import pandas as pd

from .objectives import summarize_metrics
from .protocol import (
    ExperimentProtocol,
    ProtocolError,
    resolve_protocol_file,
    stable_hash,
    stable_input_identity,
    verify_file_identity,
)
from .trajectory import TrajectoryEvent


MODULE_NAME_RE = re.compile(r"[^a-z0-9_]+")


def _slug(value: str, *, fallback: str = "item") -> str:
    text = MODULE_NAME_RE.sub("_", str(value or "").strip().casefold()).strip("_")
    return text[:50] or fallback


def _seed(base: int, *parts: object) -> int:
    digest = stable_hash([base, *parts])
    return int(digest[:16], 16)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_codes(path: Path) -> tuple[str, ...]:
    if not path.is_file():
        raise ProtocolError(f"universe codes file does not exist: {path}")
    values: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        code = raw.split("#", 1)[0].strip().upper()
        if code:
            values.append(code)
    if not values:
        raise ProtocolError(f"universe codes file is empty: {path}")
    if len(set(values)) != len(values):
        raise ProtocolError(f"universe codes file contains duplicates: {path}")
    return tuple(sorted(values, key=str.casefold))


def _input_identity(protocol: ExperimentProtocol, protocol_path: Path) -> tuple[dict[str, Any], tuple[str, ...]]:
    data = protocol.payload["data"]
    universe = protocol.payload["universe"]
    panel_path = resolve_protocol_file(protocol_path, data["panel"]["path"])
    manifest_path = resolve_protocol_file(protocol_path, data["manifest"]["path"])
    codes_path = resolve_protocol_file(protocol_path, universe["codes"]["path"])
    identity = {
        "panel": verify_file_identity(panel_path, data["panel"]["sha256"], label="data.panel"),
        "manifest": verify_file_identity(manifest_path, data["manifest"]["sha256"], label="data.manifest"),
        "universe": verify_file_identity(codes_path, universe["codes"]["sha256"], label="universe.codes"),
    }
    if bool(data.get("pit_required")):
        pit = data.get("pit_snapshot") or {}
        try:
            from core.pit_identity import pit_snapshot_from_root

            pit_root = resolve_protocol_file(protocol_path, pit["root"])
            pit_identity = pit_snapshot_from_root(
                pit_root,
                snapshot_id=str(pit["snapshot_id"]),
                expected_version=str(pit["version"]),
                verify_content=True,
            )
        except Exception as exc:
            raise ProtocolError(f"data.pit_snapshot is not usable: {exc}") from exc
        if str(pit_identity.get("manifest_sha256") or "").lower() != str(pit["manifest_sha256"]).lower():
            raise ProtocolError("data.pit_snapshot manifest SHA-256 mismatch")
        identity["pit_snapshot"] = pit_identity
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ProtocolError(f"data.manifest is not valid JSON: {manifest_path}: {exc}") from exc
    if not isinstance(manifest, Mapping):
        raise ProtocolError("data.manifest must contain an object")
    declared_panel_hash = str(manifest.get("file_sha256") or manifest.get("content_sha256") or "").strip().lower()
    if declared_panel_hash and declared_panel_hash != identity["panel"]["sha256"]:
        raise ProtocolError(
            "data.manifest panel hash does not match data.panel: "
            f"manifest={declared_panel_hash} panel={identity['panel']['sha256']}"
        )
    required_columns = {"trade_date", "stock_code", "open", "high", "low", "close", "volume"}
    declared_columns = {str(item).strip().casefold() for item in manifest.get("columns", []) if str(item).strip()}
    if protocol.role == "formal" and not required_columns.issubset(declared_columns):
        raise ProtocolError(f"data.manifest is missing required columns: {sorted(required_columns - declared_columns)}")
    duplicate_keys = manifest.get("duplicate_keys")
    if duplicate_keys is not None and int(duplicate_keys) != 0:
        raise ProtocolError(f"data.manifest reports duplicate keys: {duplicate_keys}")
    rows = manifest.get("rows")
    stocks = manifest.get("stocks")
    if protocol.role == "formal" and (int(rows or 0) <= 0 or int(stocks or 0) <= 0):
        raise ProtocolError("data.manifest must declare positive rows and stocks")
    identity["dataset_id"] = str(manifest.get("dataset_id") or identity["manifest"]["sha256"])
    identity["manifest_semantic_fingerprint"] = str(manifest.get("semantic_fingerprint") or "")
    identity["panel_quality"] = {
        "schema_version": manifest.get("schema_version"),
        "rows": rows,
        "stocks": stocks,
        "min_trade_date": manifest.get("min_trade_date"),
        "max_trade_date": manifest.get("max_trade_date"),
        "duplicate_keys": duplicate_keys,
        "incomplete_ohlcv": manifest.get("incomplete_ohlcv"),
    }
    identity["stable_identity"] = stable_input_identity(identity)
    identity["stable_identity_sha256"] = stable_hash(identity["stable_identity"])
    return identity, _load_codes(codes_path)


def _curve_path(candidate_output: Path) -> Path | None:
    candidates = (
        candidate_output / "runtime" / "net_value_unique_date" / "merged_net_value_with_sum.csv",
        candidate_output / "runtime" / "net_value_unique_date" / "merged_net_value.csv",
    )
    return next((path for path in candidates if path.is_file()), None)


def _load_curve_metrics(candidate_output: Path, payload: Mapping[str, Any]) -> dict[str, Any]:
    curve_path = _curve_path(candidate_output)
    curve = pd.read_csv(curve_path) if curve_path is not None else None
    return dict(summarize_metrics(curve, base_metrics=payload.get("metrics", {})))


def _engine_overrides(protocol: ExperimentProtocol) -> dict[str, Any]:
    engine = protocol.payload["engine"]
    cost = protocol.payload["cost"]
    overrides = dict(engine.get("overrides") or {})
    overrides.update(
        {
            "portfolio.engine": engine["name"],
            "transaction_cost.enable": True,
            "transaction_cost.commission_rate": cost["commission_rate"],
            "transaction_cost.min_commission": cost["min_commission"],
            "transaction_cost.stamp_duty_rate": cost["stamp_duty_rate"],
            "transaction_cost.slippage_bps": cost["slippage_bps"],
            "transaction_cost.include_buy_commission": cost["include_buy_commission"],
            "transaction_cost.include_sell_commission": cost["include_sell_commission"],
        }
    )
    return overrides


def _operator_identity(protocol: ExperimentProtocol, condition: Mapping[str, Any]) -> tuple[str, str, str]:
    operator = str(condition.get("operator") or "").strip().casefold()
    if operator in {"random", "evolutionary", "one_shot", "iterative"}:
        return "not_applicable", "deterministic-dsl-v1", "deterministic-dsl-v1"
    llm = protocol.payload["llm"]
    return (
        str(condition.get("model") or llm["model"]),
        str(condition.get("model_version") or llm["model_version"]),
        str(condition.get("prompt_version") or llm["prompt_sha256"]),
    )


def _feedback(objective_result: Mapping[str, Any], metrics: Mapping[str, Any]) -> dict[str, Any]:
    unmet = list(objective_result.get("unmet") or [])
    weakest_metric = ""
    if unmet and objective_result.get("objectives"):
        for item in objective_result["objectives"]:
            if str(item.get("id")) in unmet:
                weakest_metric = str(item.get("metric") or "")
                break
    return {
        "weakest_metric": weakest_metric,
        "objective_gap": next(
            (item.get("gap") for item in objective_result.get("objectives", []) if item.get("gap") is not None),
            None,
        ),
        "metrics": dict(metrics),
    }


def _event_for_error(
    *,
    protocol: ExperimentProtocol,
    objective_id: str,
    run_id: str,
    condition: Mapping[str, Any],
    iteration: int,
    budget: int,
    seed: int,
    parent_strategy: str,
    error: str,
) -> TrajectoryEvent:
    model, version, prompt = _operator_identity(protocol, condition)
    return TrajectoryEvent.from_mapping(
        {
            "experiment_id": protocol.experiment_id,
            "objective_id": objective_id,
            "run_id": run_id,
            "iteration": iteration,
            "condition": str(condition["id"]),
            "budget": budget,
            "strategy_version": "INVALID",
            "parent_strategy": parent_strategy or "ROOT",
            "dataset_version": "UNRESOLVED",
            "universe_version": "UNRESOLVED",
            "llm_model": model,
            "llm_version": version,
            "prompt_version": prompt,
            "metrics": {"error": error[:500]},
            "constraint_status": "invalid",
            "modification_type": "INVALID",
            "execution_time_sec": 0.0,
            "token_cost": None,
            "status": "invalid",
            "seed": seed,
            "api_request_id": "",
            "strategy_hash": "INVALID",
            "llm_api_date": str(protocol.payload["llm"].get("api_date") or ""),
            "sampling": {
                "temperature": protocol.payload["llm"].get("temperature"),
                "top_p": protocol.payload["llm"].get("top_p"),
            },
        }
    )


__all__ = [
    "_engine_overrides",
    "_event_for_error",
    "_feedback",
    "_input_identity",
    "_load_curve_metrics",
    "_operator_identity",
    "_seed",
    "_sha256_file",
    "_slug",
]
