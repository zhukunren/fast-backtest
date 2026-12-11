"""Build the frozen identity protocol for all 29 current Web strategy owners."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections.abc import Mapping
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools._support.performance.build_web27_protocol_support import (
    DEFAULT_FREEZE_ROOT,
    EXPECTED_WEB_OWNER_COUNT,
    PROTOCOL_SCHEMA_VERSION,
    PROTOCOL_VERSION,
    ROOT,
    _canonical_digest,
    _json_value,
    _manifest_path,
    _owner_record,
    _relative_path,
    _validate_frozen_evidence,
    file_digest,
)


def _measurement_identity(output_dir: Path) -> dict[str, Any]:
    support = ROOT / "tools" / "_support"
    performance = support / "performance"
    return {
        "version": "single-tree-walk-single-original-USS-scan-v1",
        "root": str(ROOT.resolve()),
        "snapshot_root": str((output_dir / "measurement_driver").resolve()),
        "poll_sleep_seconds": 0.02,
        "uss_semantics": "unchanged psutil memory_full_info().uss",
        "observer_time_subtraction": False,
        "files": [
            {"path": path.relative_to(ROOT).as_posix(), "sha256": file_digest(path)}
            for path in sorted(
                [
                    *ROOT.joinpath("tools").glob("rewrite_acceptance*.py"),
                    *ROOT.joinpath("tools").glob("build_web27_protocol*.py"),
                    *performance.glob("rewrite_acceptance*.py"),
                    *performance.glob("build_web27_protocol*.py"),
                    *performance.glob("__init__.py"),
                    *support.glob("__init__.py"),
                ],
                key=lambda path: str(path).casefold(),
            )
        ],
    }


def reissue_measurement_protocol(prior_path: Path, output_dir: Path) -> dict[str, Any]:
    """Keep the original workload exactly; replace only its observer version."""
    from tools._support.performance.rewrite_acceptance_capture_web_protocol import (
        load_web_protocol,
        verify_source_snapshot,
    )

    prior = load_web_protocol(prior_path)
    if not prior.get("acceptance") or prior.get("pending_inputs"):
        raise ValueError("observer reissue requires a complete formal frozen contract")
    for side in ("baseline", "candidate"):
        root = Path(prior["source"][side]["root"])
        if not root.is_absolute():
            root = ROOT / root
        if output_dir.resolve().is_relative_to(root.resolve()):
            raise ValueError("observer output cannot alter a product snapshot")
        verify_source_snapshot(prior, side, root.resolve())
    protocol = deepcopy(prior)
    protocol["protocol"].update(
        id=PROTOCOL_VERSION,
        created_at_utc=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        performance_status="NOT_MEASURED",
    )
    protocol["measurement_implementation"] = _measurement_identity(output_dir)
    protocol["supersedes"] = {
        "path": str(prior_path.resolve()),
        "sha256": file_digest(prior_path),
        "reason": "eliminate repeated memory observations without changing workload, metrics, gates or sample cadence",
    }
    protocol["verification"].update(performance_runs=0, financial_comparisons=0)
    return protocol


def build_protocol(*, freeze_root: Path, candidate_root: Path, output_dir: Path) -> dict[str, Any]:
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
    candidate_web_root = candidate_root / "strategy_library" / "published"
    if not candidate_web_root.exists() and not (candidate_root / "src/core/strategy_catalog.py").exists():
        candidate_web_root = candidate_root / "web/strategy_library"  # Historical checkout.
    if not candidate_web_root.is_dir():
        raise ValueError(f"candidate Web strategy root is missing: {candidate_web_root}")

    from tools.strategy_backtest_smoke import discover_web_strategy_targets

    discovered = discover_web_strategy_targets(candidate_web_root)
    discovered_ids = {target.name for target in discovered}
    config_paths = sorted(candidate_web_root.glob("*/config.ini"), key=lambda path: str(path).casefold())
    configured_names = {path.parent.name for path in config_paths}
    configured_ids = {f"web:{name}" for name in configured_names}
    if len(config_paths) != EXPECTED_WEB_OWNER_COUNT or len(discovered_ids) != EXPECTED_WEB_OWNER_COUNT:
        raise ValueError(
            f"active Web discovery must contain exactly {EXPECTED_WEB_OWNER_COUNT} owners: "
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
    frozen_indices = {
        str(item.get("role", "")).removeprefix("index:")
        for item in frozen["inputs"]
        if str(item.get("role", "")).startswith("index:")
    }
    for owner_id, owner in baseline_owners.items():
        required = owner.get("required_index_codes")
        if not isinstance(required, list) or not required:
            raise ValueError(f"frozen inventory lacks actual index-provider dependencies: {owner_id}")
        if set(required) - frozen_indices:
            raise ValueError(f"frozen index inputs missing for {owner_id}: {sorted(set(required) - frozen_indices)}")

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
            "purpose": "Independent pre-repair oracle and exact/per-owner non-regression for all 29 Web owners.",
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
                "source_files_manifest": str((freeze_root / "baseline_source_manifest.json").resolve()),
                "source_files_manifest_sha256": file_digest(freeze_root / "baseline_source_manifest.json"),
            },
            "candidate": {
                "root": _relative_path(ROOT, candidate_root),
                "capture_scope": "frozen candidate source; owner source/config hashes are recorded per owner",
                "source_files_manifest": str((freeze_root / "candidate_source_manifest.json").resolve()),
                "source_files_manifest_sha256": file_digest(freeze_root / "candidate_source_manifest.json"),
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
            "executor": "web.library.runtime._run_single via web.execution.execute_web_backtest",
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
        "acceptance": {
            "required_cases": ["cold", "warm"],
            "required_paired_runs": 3,
            "noise_extension_paired_runs": 7,
            "comparison": "exact",
            "performance": "each owner/case/metric candidate median <= baseline median",
            "performance_fields": [
                "backtest_wall_sec_samples",
                "wall_sec_samples",
                "peak_working_set_bytes_samples",
                "peak_uss_bytes_samples",
            ],
        },
        "measurement_implementation": _measurement_identity(output_dir),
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
    driver = payload.get("measurement_implementation")
    if isinstance(driver, Mapping):
        root = Path(driver["root"])
        target_root = path.parent / "measurement_driver"
        for item in driver["files"]:
            source = _manifest_path(root, item["path"])
            if file_digest(source) != item["sha256"]:
                raise ValueError("measurement driver changed while freezing: " + item["path"])
            target = _manifest_path(target_root, item["path"])
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Freeze the replay identity for all 29 active Web strategy owners.")
    parser.add_argument("--freeze-root", type=Path, default=DEFAULT_FREEZE_ROOT)
    parser.add_argument("--candidate-root", type=Path, default=ROOT)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--reuse-contract",
        type=Path,
        help="Reissue an existing complete workload with the repaired observer; do not re-resolve dates or configuration.",
    )
    parser.add_argument(
        "--freeze-repair-baseline",
        action="store_true",
        help="Create an independent pre-isolation baseline and candidate snapshots first.",
    )
    parser.add_argument(
        "--baseline-ref", default="HEAD", help="Independent pre-repair Git ref; resolved to a commit before capture."
    )
    parser.add_argument("--repair-evidence", type=Path, default=ROOT / "output/strategy_isolation_repair_20261027")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    try:
        if args.reuse_contract is not None and args.freeze_repair_baseline:
            raise ValueError("reuse-contract and freeze-repair-baseline are mutually exclusive")
        candidate_root = args.candidate_root
        if args.freeze_repair_baseline:
            from tools._support.performance.rewrite_acceptance_freeze import freeze_repair_pair

            freeze_repair_pair(ROOT, args.freeze_root, args.repair_evidence, baseline_ref=args.baseline_ref)
            candidate_root = args.freeze_root / "candidate_source"
        protocol = (
            reissue_measurement_protocol(args.reuse_contract, args.output_dir)
            if args.reuse_contract is not None
            else build_protocol(freeze_root=args.freeze_root, candidate_root=candidate_root, output_dir=args.output_dir)
        )
        protocol_path = args.output_dir.resolve() / "web29_protocol.json"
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
