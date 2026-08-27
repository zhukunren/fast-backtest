"""Builders for candidate Web factor generation tests."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from core.research_identity import stable_hash
from factor_runtime.config import load_factor_config
from web.domains.factors.generation import FactorGenerationStore


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def build_factor_owner(root: Path, name: str = "quality_factor") -> Path:
    factor_dir = root / name
    factor_dir.mkdir(parents=True, exist_ok=True)
    factor_path = factor_dir / "factor.py"
    factor_path.write_text("FACTOR_NAME = 'quality_factor'\n", encoding="utf-8")
    (factor_dir / "config.ini").write_text(
        "[factor]\n"
        f"name = {name}\n"
        "title = Quality Factor\n"
        "family = quality\n"
        "source_file = factor.py\n"
        "universe_mode = static_snapshot\n"
        "universe_prefixes =\n"
        "universe_label = Static snapshot\n"
        "start_date = 20240101\n"
        "end_date = 20241231\n"
        "read_lookback = 0\n"
        "label_tail = 20\n"
        "observation_time = close\n"
        "decision_time = next_open\n"
        "label_price = close\n"
        "horizons = 1,5,10,20\n"
        "quantiles = 5\n"
        "minimum_breadth = 5\n"
        "direction = 1\n"
        "preprocessing =\n"
        "neutralization =\n"
        "tie_policy = average_rank_stable_bucket\n"
        "availability_fields =\n"
        "missing_value_policy = drop\n"
        "benchmark =\n"
        "exact_horizon_policy = calendar_exact\n"
        "missing_horizon_policy = nan\n"
        "objective_horizon = 5\n"
        "qualification_thresholds = {}\n"
        "qualification_comparison = strict\n",
        encoding="utf-8",
    )
    write_json(
        factor_dir / "factor_description.json",
        {
            "schema_version": 1,
            "name": name,
            "title": "Quality Factor",
            "family": "quality",
            "hypothesis": "Higher quality predicts higher forward returns.",
            "source_version": "v1",
            "source": {"file": "factor.py", "sha256": sha256_file(factor_path)},
        },
    )
    return factor_dir


def build_factor_artifacts(
    root: Path,
    factor_dir: Path,
    *,
    dataset_id: str = "dataset-a",
    classification: str = "Passed",
    mean_rank_ic: float = 0.12,
) -> Path:
    source = root / f"source-{dataset_id}"
    source.mkdir(parents=True, exist_ok=True)
    evidence = {
        "universe_mode": "static_snapshot",
        "point_in_time_universe": False,
        "survivorship_bias_controlled": False,
        "evidence_tier": "static_universe",
        "stock_snapshot_sha256": "1" * 64,
        "stock_code_list_sha256": "2" * 64,
    }
    metric = {
        "horizon": 5,
        "mean_ic": 0.1,
        "mean_rank_ic": mean_rank_ic,
        "ic_ir": 0.8,
        "rank_ic_ir": 1.1,
        "mean_long_short": 0.03,
        "valid_dates": 120,
        "total_dates": 130,
        "coverage": 120 / 130,
        "positive_ic_ratio": 0.62,
    }
    config = load_factor_config(factor_dir / "config.ini", expected_name=factor_dir.name)
    run_contract: dict[str, Any] = {
        "dataset_id": dataset_id,
        "dataset_content_hash": "3" * 64,
        "stock_snapshot_hash": "1" * 64,
        "stock_code_list_hash": "2" * 64,
        "runtime_schema_version": "quant-runtime-v1",
        "universe": evidence,
    }
    run_contract.update(config.run_contract_fields())
    write_json(
        source / "meta.json",
        {
            "schema_version": "factor-web-meta-v1",
            "status": "completed",
            "generated_at": "2026-08-25T12:00:00Z",
            "run_contract_hash": stable_hash(run_contract),
            "factor_definition_hash": "b" * 64,
            "source_identity": {
                "factor_sha256": sha256_file(factor_dir / "factor.py"),
                "config_sha256": sha256_file(factor_dir / "config.ini"),
                "config_canonical_hash": config.config_canonical_hash,
                "description_sha256": sha256_file(factor_dir / "factor_description.json"),
            },
        },
    )
    write_json(
        source / "factor_summary.json",
        {
            "schema_version": "factor-summary-v1",
            "classification": classification,
            "objective_horizon": 5,
            "evidence": evidence,
            "metrics": [metric],
        },
    )
    write_json(source / "run_contract.json", run_contract)
    write_json(source / "factor_metrics.json", {"schema_version": "factor-metrics-v1", "metrics": [metric]})
    write_json(
        source / "daily_ic.json",
        {
            "schema_version": "factor-daily-ic-v1",
            "records": [
                {"trade_date": "2024-01-02", "horizon": 5, "ic": 0.1, "rank_ic": mean_rank_ic}
            ],
        },
    )
    write_json(
        source / "layer_returns.json",
        {
            "schema_version": "factor-layer-returns-v1",
            "records": [
                {"trade_date": "2024-01-02", "horizon": 5, "layer": 1, "equal_weight_return": 0.02}
            ],
        },
    )
    write_json(source / "horizon_decay.json", {"schema_version": "factor-horizon-decay-v1", "metrics": [metric]})
    write_json(
        source / "exposure_report.json",
        {"schema_version": "factor-exposure-report-v1", "status": "not_requested", "daily": []},
    )
    write_json(
        source / "causality.json",
        {"schema_version": "factor-causality-v1", "status": "passed", "checks": []},
    )
    return source


def publish_factor(
    root: Path,
    *,
    name: str = "quality_factor",
    generation_id: str = "generation-1",
    dataset_id: str = "dataset-a",
) -> Path:
    factor_dir = build_factor_owner(root, name)
    source = build_factor_artifacts(root, factor_dir, dataset_id=dataset_id)
    FactorGenerationStore(factor_dir).publish(generation_id, source)
    return factor_dir


__all__ = [
    "build_factor_artifacts",
    "build_factor_owner",
    "publish_factor",
    "sha256_file",
    "write_json",
]
