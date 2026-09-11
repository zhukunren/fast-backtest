"""Build the frozen identity protocol for the 27 Web strategy owners."""
from __future__ import annotations

import argparse
from collections.abc import Mapping
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from .build_web27_protocol_support import (
    DEFAULT_FREEZE_ROOT,
    EXPECTED_WEB_OWNER_COUNT,
    PROTOCOL_SCHEMA_VERSION,
    PROTOCOL_VERSION,
    ROOT,
    _canonical_digest,
    _json_value,
    _owner_record,
    _relative_path,
    _validate_frozen_evidence,
    file_digest,
)


def build_protocol(
    *,
    freeze_root: Path,
    candidate_root: Path,
    output_dir: Path,
) -> dict[str, Any]:
    freeze_root = freeze_root.resolve()
    candidate_root = candidate_root.resolve()
    output_dir = output_dir.resolve()
    try:
        output_dir.relative_to(freeze_root)
    except ValueError:
        pass
    else:
        raise ValueError("new protocol output must not be inside the read-only freeze root")
    if output_dir.exists():
        raise FileExistsError(f"protocol output directory already exists: {output_dir}")

    source_manifest, inventory, frozen = _validate_frozen_evidence(freeze_root)
    baseline_root = frozen["baseline_root"]
    candidate_web_root = candidate_root / "web" / "strategy_library"
    if not candidate_web_root.is_dir():
        raise ValueError(f"candidate Web strategy root is missing: {candidate_web_root}")

    from tools.strategy_backtest_smoke import discover_web_strategy_targets

    discovered = discover_web_strategy_targets(candidate_web_root)
    discovered_ids = {target.name for target in discovered}
    config_paths = sorted(
        candidate_web_root.glob("*/config.ini"),
        key=lambda path: str(path).casefold(),
    )
    configured_names = {path.parent.name for path in config_paths}
    configured_ids = {f"web:{name}" for name in configured_names}
    if len(config_paths) != EXPECTED_WEB_OWNER_COUNT or len(discovered_ids) != EXPECTED_WEB_OWNER_COUNT:
        raise ValueError(
            "active Web discovery must contain exactly 27 owners: "
            f"configs={len(config_paths)} discovered={len(discovered_ids)}"
        )
    if configured_ids != discovered_ids:
        raise ValueError(
            "Web config/discovery IDs differ: "
            f"config_only={sorted(configured_ids - discovered_ids)} "
            f"discovered_only={sorted(discovered_ids - configured_ids)}"
        )

    baseline_owners = {
        str(owner["semantic_id"]): owner
        for owner in inventory["owners"]
        if isinstance(owner, Mapping) and owner.get("kind") == "web"
    }
    if set(baseline_owners) != configured_ids:
        raise ValueError(
            "frozen/current Web owner IDs differ: "
            f"frozen_only={sorted(set(baseline_owners) - configured_ids)} "
            f"current_only={sorted(configured_ids - set(baseline_owners))}"
        )

    from config import get_config

    base_config = get_config(reload=True)
    pending_inputs = list(frozen["pending_inputs"])
    window_cache: dict[tuple[str, str], dict[str, str]] = {}
    owners = [
        _owner_record(
            owner_name=path.parent.name,
            baseline_root=baseline_root,
            candidate_root=candidate_root,
            baseline_owner=baseline_owners[f"web:{path.parent.name}"],
            candidate_dir=path.parent,
            output_dir=output_dir,
            base_config=base_config,
            pending_inputs=pending_inputs,
            window_cache=window_cache,
        )
        for path in config_paths
    ]
    owners.sort(key=lambda item: str(item["id"]).casefold())

    source_manifest_packages = _json_value(source_manifest.get("packages", []))
    protocol = {
        "schema_version": PROTOCOL_SCHEMA_VERSION,
        "protocol": {
            "id": PROTOCOL_VERSION,
            "status": "FROZEN_WITH_PENDING_INPUTS" if pending_inputs else "FROZEN",
            "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "performance_status": "NOT_MEASURED",
            "purpose": "Replay identity for the 27 active Web strategy owners before Luna migration.",
        },
        "discovery": {
            "tool": "tools.strategy_backtest_smoke.discover_web_strategy_targets",
            "root": _relative_path(ROOT, candidate_web_root),
            "config_glob": "*/config.ini",
            "sort": "casefold",
            "owner_count": len(owners),
            "stable_id_format": "web:<strategy-directory-name>",
        },
        "source": {
            "baseline": {
                "root": _relative_path(ROOT, baseline_root),
                "commit": source_manifest.get("baseline_commit"),
                "source_manifest": frozen["verification"]["source_manifest"],
                "source_manifest_sha256": frozen["verification"]["source_manifest_sha256"],
                "source_archive": frozen["verification"]["source_archive"],
                "source_archive_sha256": frozen["verification"]["source_archive_sha256"],
            },
            "candidate": {
                "root": _relative_path(ROOT, candidate_root),
                "capture_scope": "current workspace at L00 capture; owner source/config hashes are recorded per owner",
            },
        },
        "inputs": {
            "canonical_root": _relative_path(ROOT, freeze_root),
            "files": frozen["inputs"],
            "sidecar_policy": "panel manifest and its declared parquet hash are verified before replay",
            "live_binding_checks": "recorded for diagnosis; replay must bind both sides to canonical frozen files",
        },
        "dependencies": {
            "python": source_manifest.get("python"),
            "platform": source_manifest.get("platform"),
            "packages_sha256": _canonical_digest(source_manifest_packages),
            "packages": source_manifest_packages,
            "source_manifest_driver_sha256": source_manifest.get("driver_sha256"),
        },
        "numeric_semantics": {
            "comparison": "exact",
            "projection": "stable financial fields plus keys, row order, OHLCV, raw signals, selection, orders, fills, holdings, cash, risk, NAV, trade segments, and user metrics",
            "nan_policy": "canonical NaN; do not drop or fill comparison values",
            "dtype_shape_order": "preserve dtype, shape, key order, row order, infinities, and signed zero where observable",
            "float_policy": "no fast-math and no reordered floating-point reduction",
            "causality": "preserve existing signal visibility, T+1, next-bar, halt/volume/limit, cash competition, execution timing, and engine preset semantics",
            "rolling_shift_order": "sort by trade_date within stock before shift or rolling",
        },
        "output_policy": {
            "executor": "web.library_runtime._run_single via web.execution.execute_web_backtest",
            "semantic_overrides": {
                "run.run_mode": "curve",
                "run.quiet": True,
                "run.plot_net_value": False,
                "run.clear_outputs": False,
                "run.clear_all_tables": False,
            },
            "root_template": "<protocol-output>/web27/<owner>",
            "publication": "isolated candidate artifacts only; never overwrite Web current generation",
            "timing_end": "required output export and readable generation publication",
            "required_output_families": [
                "signal_data",
                "stock_data",
                "trade_data",
                "return_date",
                "return_date_with_returns",
                "net_value_unique_date",
            ],
        },
        "resource_budget": {
            "minimum_start_available_gib": 4.5,
            "stop_available_gib": 2.0,
            "sample_timeout_sec": 240,
            "memory_protection": "enabled",
            "measurement_environment": {
                "OUTER_WORKERS": "1",
                "KERNEL_THREADS": "1",
                "OPENBLAS_NUM_THREADS": "1",
                "MKL_NUM_THREADS": "1",
                "OMP_NUM_THREADS": "1",
                "NUMEXPR_NUM_THREADS": "1",
                "NUMBA_NUM_THREADS": "1",
            },
            "performance_status": "NOT_MEASURED",
        },
        "owners": owners,
        "pending_inputs": pending_inputs,
        "verification": {
            **frozen["verification"],
            "active_owner_count": len(owners),
            "active_owner_ids_unique": len({owner["id"] for owner in owners}) == len(owners),
            "performance_runs": 0,
            "financial_comparisons": 0,
        },
    }
    return protocol


def _write_exclusive(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=False)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Capture the replay identity for the 27 active Web strategy owners."
    )
    parser.add_argument("--freeze-root", type=Path, default=DEFAULT_FREEZE_ROOT)
    parser.add_argument("--candidate-root", type=Path, default=ROOT)
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    try:
        protocol = build_protocol(
            freeze_root=args.freeze_root,
            candidate_root=args.candidate_root,
            output_dir=args.output_dir,
        )
        protocol_path = args.output_dir.resolve() / "web27_protocol.json"
        _write_exclusive(protocol_path, protocol)
    except (FileExistsError, OSError, TypeError, ValueError) as exc:
        print(f"[FAILED] web27 protocol: {exc}")
        return 2
    digest = file_digest(protocol_path)
    print(
        json.dumps(
            {
                "status": protocol["protocol"]["status"],
                "performance_status": protocol["protocol"]["performance_status"],
                "owners": len(protocol["owners"]),
                "pending_inputs": len(protocol["pending_inputs"]),
                "path": _relative_path(ROOT, protocol_path),
                "sha256": digest,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
