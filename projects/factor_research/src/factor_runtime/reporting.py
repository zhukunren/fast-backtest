"""Structured factor artifacts for offline authoring and later Web publication."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .contracts import FactorRunResult


def _json_default(value: Any) -> Any:
    if isinstance(value, Mapping):
        return dict(value)
    if hasattr(value, "item"):
        return value.item()
    if hasattr(value, "tolist"):
        return value.tolist()
    raise TypeError(f"value is not JSON serializable: {type(value).__name__}")


def _write_json(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True, default=_json_default) + "\n", encoding="utf-8"
    )


def invalidate_factor_handoff(output_dir: str | Path) -> None:
    meta = Path(output_dir) / "web_generation" / "meta.json"
    if meta.is_file():
        _write_json(meta, {"schema_version": "factor-web-meta-v1", "status": "incomplete"})


def write_factor_artifacts(
    result: FactorRunResult,
    output_dir: str | Path,
    *,
    source: str = "",
    source_hash: str = "",
    config: str = "",
    config_hash: str = "",
) -> dict[str, str]:
    """Write the stable artifact names required by the factor authoring contract."""
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    invalidate_factor_handoff(root)
    _write_json(
        root / "summary.json",
        {
            "schema_version": "factor-summary-v1",
            "classification": result.classification,
            "run_contract_hash": result.run_contract_hash,
            "config_canonical_hash": result.run_contract.config_canonical_hash,
            "factor_definition_hash": result.factor_definition_hash,
            "evidence": result.evidence.to_dict(),
            "metrics": [metric.to_dict() for metric in result.metrics],
            "invalid_reasons": list(result.invalid_reasons),
        },
    )
    _write_json(root / "run_contract.json", result.run_contract.to_dict())
    _write_json(root / "factor_definition.json", result.factor_definition.to_dict())
    _write_json(
        root / "execution_stages.json",
        {
            "feature_compile": "passed",
            "feature_execution": "passed",
            "label_compile": "passed",
            "label_execution": "passed",
            "evaluation": result.classification.casefold(),
        },
    )
    _write_json(root / "causality.json", {"schema_version": "factor-causality-v1", **dict(result.causality)})
    _write_json(
        root / "factor_metrics.json",
        {"schema_version": "factor-metrics-v1", "metrics": [metric.to_dict() for metric in result.metrics]},
    )
    horizon_decay = dict(result.horizon_decay)
    horizon_decay.setdefault("schema_version", "factor-horizon-decay-v1")
    horizon_decay.setdefault("metrics", [metric.to_dict() for metric in result.metrics])
    _write_json(root / "horizon_decay.json", horizon_decay)
    _write_json(
        root / "exposure_report.json", {"schema_version": "factor-exposure-report-v1", **dict(result.exposure_report)}
    )
    _write_json(root / "daily_ic.json", {"schema_version": "factor-daily-ic-v1", "records": list(result.daily_records)})
    layer_returns = {"schema_version": "factor-layer-returns-v1", "records": list(result.layer_records)}
    if result.layer_analysis:
        layer_returns["analysis"] = dict(result.layer_analysis)
    _write_json(root / "layer_returns.json", layer_returns)
    _write_json(
        root / "factor_values.json", {"schema_version": "factor-values-v1", "records": list(result.factor_records)}
    )
    try:
        import pandas as pd

        pd.DataFrame(result.daily_records).to_parquet(root / "daily_ic.parquet", index=False)
        pd.DataFrame(result.layer_records).to_parquet(root / "layer_returns.parquet", index=False)
    except (ImportError, ModuleNotFoundError, ValueError):
        pass
    resolved_source_hash = str(source_hash or hashlib.sha256(str(source).encode("utf-8")).hexdigest())
    if source:
        source_text = str(source)
        (root / "source.py").write_text(source_text, encoding="utf-8")
        (root / "factor.py").write_text(source_text, encoding="utf-8")
    if config:
        (root / "config.ini").write_text(str(config), encoding="utf-8")
    description_payload = {
        "schema_version": 1,
        "name": result.factor_definition.name,
        "title": result.factor_definition.title or result.factor_definition.name,
        "family": result.factor_definition.family,
        "hypothesis": result.factor_definition.hypothesis or "Runtime-generated factor.",
        "source_version": result.factor_definition.source_version or "runtime-generated",
        "universe_label": result.factor_definition.universe_label or "静态股票快照",
        "source": {"file": "factor.py", "sha256": resolved_source_hash},
    }
    _write_json(root / "factor_description.json", description_payload)
    description_hash = hashlib.sha256((root / "factor_description.json").read_bytes()).hexdigest()
    resolved_config_hash = str(config_hash or hashlib.sha256(str(config).encode("utf-8")).hexdigest())
    _write_json(
        root / "source_identity.json",
        {
            "source_sha256": resolved_source_hash,
            "config_canonical_hash": result.run_contract.config_canonical_hash,
            "source_present": bool(source),
        },
    )

    # Keep the Web handoff isolated from local diagnostic artifacts. The
    # generation source contains exactly the nine files accepted by the Web
    # generation contract and can be published by FactorGenerationStore.
    web_root = root / "web_generation"
    web_root.mkdir(parents=True, exist_ok=True)
    for filename in (
        "factor_summary.json",
        "run_contract.json",
        "factor_metrics.json",
        "daily_ic.json",
        "layer_returns.json",
        "horizon_decay.json",
        "exposure_report.json",
        "causality.json",
    ):
        source_path = root / ("summary.json" if filename == "factor_summary.json" else filename)
        (web_root / filename).write_bytes(source_path.read_bytes())
    _write_json(
        web_root / "meta.json",
        {
            "schema_version": "factor-web-meta-v1",
            "status": "completed",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "run_contract_hash": result.run_contract_hash,
            "factor_definition_hash": result.factor_definition_hash,
            "source_identity": {
                "factor_sha256": resolved_source_hash,
                "config_sha256": resolved_config_hash,
                "config_canonical_hash": result.run_contract.config_canonical_hash,
                "description_sha256": description_hash,
            },
        },
    )
    return {
        "summary": str(root / "summary.json"),
        "run_contract": str(root / "run_contract.json"),
        "factor_metrics": str(root / "factor_metrics.json"),
        "causality": str(root / "causality.json"),
        "web_source": str(web_root),
    }


def _read_json_file(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"JSON artifact must contain an object: {path}")
    return payload


def _read_factor_records(root: Path, json_name: str, parquet_name: str) -> tuple[dict[str, Any], ...]:
    json_path = root / json_name
    if json_path.is_file():
        payload = _read_json_file(json_path)
        records = payload.get("records", payload)
        if not isinstance(records, list):
            raise ValueError(f"factor records must be a list: {json_path}")
        if any(not isinstance(item, dict) for item in records):
            raise ValueError(f"factor records must contain objects: {json_path}")
        return tuple(records)
    parquet_path = root / parquet_name
    if parquet_path.is_file():
        import pandas as pd

        return tuple(pd.read_parquet(parquet_path).to_dict("records"))
    return ()


def load_factor_result(path: str | Path) -> FactorRunResult:
    """Load a complete local factor result directory or full result JSON."""
    root_or_file = Path(path)
    root = root_or_file if root_or_file.is_dir() else root_or_file.parent
    summary_path = root_or_file / "summary.json" if root_or_file.is_dir() else root_or_file
    summary = _read_json_file(summary_path)
    if summary.get("status") == "Invalid":
        raise ValueError("factor evaluation failed; old artifacts cannot be used as a result")
    if summary.get("schema_version") == "factor-run-result-v1":
        result = FactorRunResult.from_dict(summary)
        _validate_result_identity(result, summary)
        return result
    if summary.get("schema_version") != "factor-summary-v1":
        raise ValueError("unsupported factor summary schema")
    required = (root / "run_contract.json", root / "factor_definition.json")
    missing = [str(item) for item in required if not item.is_file()]
    if missing:
        raise ValueError(f"complete factor result artifacts are missing: {missing}")
    metrics_payload = _read_json_file(root / "factor_metrics.json")
    metrics = metrics_payload.get("metrics", metrics_payload)
    if not isinstance(metrics, list):
        raise ValueError("factor_metrics.json.metrics must be a list")
    layer_payload = _read_json_file(root / "layer_returns.json") if (root / "layer_returns.json").is_file() else {}
    horizon_decay = _read_json_file(root / "horizon_decay.json") if (root / "horizon_decay.json").is_file() else {}
    causality = _read_json_file(root / "causality.json") if (root / "causality.json").is_file() else {}
    exposure = _read_json_file(root / "exposure_report.json") if (root / "exposure_report.json").is_file() else {}
    result = FactorRunResult.from_dict(
        {
            "schema_version": "factor-run-result-v1",
            "classification": summary.get("classification", "Diagnostic"),
            "run_contract": _read_json_file(root / "run_contract.json"),
            "factor_definition": _read_json_file(root / "factor_definition.json"),
            "metrics": metrics,
            "daily_records": _read_factor_records(root, "daily_ic.json", "daily_ic.parquet"),
            "layer_records": _read_factor_records(root, "layer_returns.json", "layer_returns.parquet"),
            "factor_records": _read_factor_records(root, "factor_values.json", "factor_values.parquet"),
            "causality": causality,
            "exposure_report": exposure,
            "layer_analysis": layer_payload.get("analysis", {}),
            "horizon_decay": horizon_decay,
            "invalid_reasons": summary.get("invalid_reasons", []),
        }
    )
    _validate_result_identity(result, summary)
    if summary.get("metrics") != [metric.to_dict() for metric in result.metrics]:
        raise ValueError("factor summary and metrics artifact disagree")
    return result


def _validate_result_identity(result: FactorRunResult, summary: Mapping[str, Any]) -> None:
    for key, actual in (
        ("run_contract_hash", result.run_contract_hash),
        ("factor_definition_hash", result.factor_definition_hash),
    ):
        if summary.get(key) != actual:
            raise ValueError(f"factor result identity mismatch: {key}")


__all__ = ["invalidate_factor_handoff", "load_factor_result", "write_factor_artifacts"]
