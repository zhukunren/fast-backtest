"""Structured factor artifacts for offline authoring and later Web publication."""
from __future__ import annotations

import json
from pathlib import Path
from collections.abc import Mapping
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
        json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True, default=_json_default) + "\n",
        encoding="utf-8",
    )


def write_factor_artifacts(
    result: FactorRunResult,
    output_dir: str | Path,
    *,
    source: str = "",
    source_hash: str = "",
) -> dict[str, str]:
    """Write the stable artifact names required by the factor authoring contract."""
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    _write_json(root / "summary.json", {
        "schema_version": "factor-summary-v1",
        "classification": result.classification,
        "run_contract_hash": result.run_contract_hash,
        "config_canonical_hash": result.run_contract.config_canonical_hash,
        "factor_definition_hash": result.factor_definition_hash,
        "evidence": result.evidence.to_dict(),
        "metrics": [metric.to_dict() for metric in result.metrics],
        "invalid_reasons": list(result.invalid_reasons),
    })
    _write_json(root / "run_contract.json", result.run_contract.to_dict())
    _write_json(root / "factor_definition.json", result.factor_definition.to_dict())
    _write_json(root / "execution_stages.json", {
        "feature_compile": "passed",
        "feature_execution": "passed",
        "label_compile": "passed",
        "label_execution": "passed",
        "evaluation": result.classification.casefold(),
    })
    _write_json(root / "causality.json", result.causality)
    _write_json(root / "factor_metrics.json", [metric.to_dict() for metric in result.metrics])
    _write_json(root / "exposure_report.json", result.exposure_report)
    try:
        import pandas as pd

        pd.DataFrame(result.daily_records).to_parquet(root / "daily_ic.parquet", index=False)
        pd.DataFrame(result.layer_records).to_parquet(root / "layer_returns.parquet", index=False)
    except (ImportError, ModuleNotFoundError):
        _write_json(root / "daily_ic.json", list(result.daily_records))
        _write_json(root / "layer_returns.json", list(result.layer_records))
    if source:
        (root / "source.py").write_text(str(source), encoding="utf-8")
    _write_json(root / "source_identity.json", {
        "source_sha256": str(source_hash),
        "config_canonical_hash": result.run_contract.config_canonical_hash,
        "source_present": bool(source),
    })
    return {
        "summary": str(root / "summary.json"),
        "run_contract": str(root / "run_contract.json"),
        "factor_metrics": str(root / "factor_metrics.json"),
        "causality": str(root / "causality.json"),
    }


__all__ = ["write_factor_artifacts"]
