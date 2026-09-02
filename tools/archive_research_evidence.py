"""Archive or selectively prune research evidence directories.

Usage:
    # Dry-run: show what would be kept/removed
    python tools/archive_research_evidence.py --keep-recent 3

    # Keep specific experiments by name
    python tools/archive_research_evidence.py --keep baseline,S9_mini_v3

    # Actually remove (requires --apply)
    python tools/archive_research_evidence.py --keep-recent 3 --apply

    # Create compressed archive before cleanup
    python tools/archive_research_evidence.py --archive-to E:\\研究归档
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = ROOT / "output"
EVIDENCE_DIRS = ["paper_archive", "paper_experiments", "agent_strategy_runs"]


def _dir_size(path: Path) -> int:
    """Calculate total size of directory in bytes."""
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def _dir_file_count(path: Path) -> int:
    """Count files in directory."""
    return sum(1 for _ in path.rglob("*") if _.is_file())


def _list_evidence_subdirs(evidence_dir: Path) -> list[dict[str, Any]]:
    """List subdirectories in an evidence directory with metadata."""
    if not evidence_dir.is_dir():
        return []

    items: list[dict[str, Any]] = []
    for subdir in sorted(evidence_dir.iterdir()):
        if not subdir.is_dir():
            continue
        items.append({
            "name": subdir.name,
            "path": str(subdir),
            "modified": subdir.stat().st_mtime,
            "size_bytes": _dir_size(subdir),
            "file_count": _dir_file_count(subdir),
        })

    # Sort by modification time, newest first
    items.sort(key=lambda x: x["modified"], reverse=True)
    return items


def _create_archive(source_dir: Path, archive_path: Path) -> dict[str, Any]:
    """Create ZIP archive of directory and return metadata."""
    archive_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"Creating archive: {archive_path}")
    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for file_path in source_dir.rglob("*"):
            if file_path.is_file():
                arcname = file_path.relative_to(source_dir.parent)
                zf.write(file_path, arcname)

    # Calculate SHA256
    sha256 = hashlib.sha256()
    with archive_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha256.update(chunk)

    checksum = sha256.hexdigest()
    checksum_path = archive_path.with_suffix(".sha256")
    checksum_path.write_text(f"{checksum}  {archive_path.name}\n", encoding="utf-8")

    return {
        "archive_path": str(archive_path),
        "checksum_path": str(checksum_path),
        "checksum": checksum,
        "size_bytes": archive_path.stat().st_size,
    }


def plan_cleanup(
    *,
    keep_recent: int | None = None,
    keep_names: list[str] | None = None,
) -> dict[str, Any]:
    """Plan which evidence subdirectories to keep/remove."""
    plan: dict[str, Any] = {"evidence_dirs": {}}

    for evidence_name in EVIDENCE_DIRS:
        evidence_dir = OUTPUT_ROOT / evidence_name
        all_items = _list_evidence_subdirs(evidence_dir)

        keep_set: set[str] = set()

        if keep_recent is not None:
            for item in all_items[:keep_recent]:
                keep_set.add(item["name"])

        if keep_names:
            keep_set.update(keep_names)

        kept = [item for item in all_items if item["name"] in keep_set]
        removed = [item for item in all_items if item["name"] not in keep_set]

        plan["evidence_dirs"][evidence_name] = {
            "path": str(evidence_dir),
            "exists": evidence_dir.is_dir(),
            "total_items": len(all_items),
            "kept": kept,
            "removed": removed,
            "kept_size_bytes": sum(item["size_bytes"] for item in kept),
            "removed_size_bytes": sum(item["size_bytes"] for item in removed),
        }

    plan["summary"] = {
        "total_kept": sum(len(d["kept"]) for d in plan["evidence_dirs"].values()),
        "total_removed": sum(len(d["removed"]) for d in plan["evidence_dirs"].values()),
        "kept_size_mb": sum(d["kept_size_bytes"] for d in plan["evidence_dirs"].values()) / (1024 * 1024),
        "removed_size_mb": sum(d["removed_size_bytes"] for d in plan["evidence_dirs"].values()) / (1024 * 1024),
    }

    return plan


def apply_cleanup(plan: dict[str, Any]) -> dict[str, Any]:
    """Execute the cleanup plan."""
    result = {"removed_paths": [], "errors": []}

    for evidence_name, evidence_plan in plan["evidence_dirs"].items():
        for item in evidence_plan["removed"]:
            path = Path(item["path"])
            try:
                if path.is_dir():
                    shutil.rmtree(path)
                    result["removed_paths"].append(str(path))
                    print(f"Removed: {path}")
            except Exception as exc:
                error = f"{path}: {type(exc).__name__}: {exc}"
                result["errors"].append(error)
                print(f"Error: {error}", file=sys.stderr)

    return result


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--keep-recent",
        type=int,
        metavar="N",
        help="Keep the N most recently modified experiments in each evidence directory",
    )
    parser.add_argument(
        "--keep",
        type=str,
        metavar="NAME1,NAME2",
        help="Comma-separated list of experiment names to always keep",
    )
    parser.add_argument(
        "--archive-to",
        type=Path,
        metavar="DIR",
        help="Create ZIP archives in this directory before cleanup",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually remove directories (default is dry-run)",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        metavar="FILE",
        help="Write plan/result to JSON file",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)

    keep_names = [name.strip() for name in args.keep.split(",")] if args.keep else None

    plan = plan_cleanup(keep_recent=args.keep_recent, keep_names=keep_names)

    print(json.dumps(plan, indent=2, ensure_ascii=False))

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Create archives if requested
    if args.archive_to:
        archives: list[dict[str, Any]] = []
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        for evidence_name in EVIDENCE_DIRS:
            evidence_dir = OUTPUT_ROOT / evidence_name
            if not evidence_dir.is_dir():
                continue

            archive_name = f"{evidence_name}_{timestamp}.zip"
            archive_path = args.archive_to / archive_name

            archive_meta = _create_archive(evidence_dir, archive_path)
            archives.append({"evidence_dir": evidence_name, **archive_meta})
            print(f"✓ Archived {evidence_name} → {archive_path}")

        plan["archives"] = archives

    # Apply cleanup if requested
    if args.apply:
        if not plan["summary"]["total_removed"]:
            print("\nNo items to remove.")
            return 0

        print("\n⚠️  WARNING: About to remove directories permanently!")
        print(f"   {plan['summary']['total_removed']} directories, {plan['summary']['removed_size_mb']:.1f} MB")

        result = apply_cleanup(plan)
        plan["apply_result"] = result

        if result["errors"]:
            print(f"\n❌ {len(result['errors'])} errors occurred", file=sys.stderr)
            return 1

        print(f"\n✓ Removed {len(result['removed_paths'])} directories")
    else:
        print("\nDRY RUN: Use --apply to actually remove directories")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
