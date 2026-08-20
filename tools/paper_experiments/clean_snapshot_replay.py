from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import sys
import tarfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .common import (
    canonical_json_bytes,
    environment_identity,
    read_json,
    sha256_bytes,
    sha256_file,
    write_json,
)
from .final_strategy_replay import normalized_summary
from core.local_artifact_paths import comparison_workspace_root


ROOT = Path(__file__).resolve().parents[2]
REPORT_SCHEMA_VERSION = 1


def _git(*args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(ROOT), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        timeout=60,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or "git command failed")
    return completed.stdout.strip()


def _copy_verified(source: Path, target: Path, expected_sha256: str) -> str:
    if sha256_file(source) != expected_sha256:
        raise ValueError(f"overlay source hash mismatch: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    if sha256_file(target) != expected_sha256:
        raise ValueError(f"overlay target hash mismatch: {target}")
    return "copy"


def _link_or_copy_verified(source: Path, target: Path, expected_sha256: str) -> str:
    if sha256_file(source) != expected_sha256:
        raise ValueError(f"data source hash mismatch: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    method = "hardlink"
    try:
        os.link(source, target)
    except OSError:
        method = "copy"
        shutil.copy2(source, target)
    if sha256_file(target) != expected_sha256:
        raise ValueError(f"data target hash mismatch: {target}")
    return method


def _safe_extract(archive_path: Path, target: Path) -> None:
    target_resolved = target.resolve()
    with tarfile.open(archive_path, mode="r:") as archive:
        for member in archive.getmembers():
            candidate = (target / member.name).resolve()
            try:
                candidate.relative_to(target_resolved)
            except ValueError as exc:
                raise ValueError(f"unsafe archive member: {member.name}") from exc
        archive.extractall(target, filter="data")


def _export_commit(*, commit: str, snapshot_root: Path, archive_path: Path) -> None:
    with archive_path.open("wb") as handle:
        completed = subprocess.run(
            ["git", "-C", str(ROOT), "archive", "--format=tar", commit],
            stdout=handle,
            stderr=subprocess.PIPE,
            check=False,
            timeout=300,
        )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.decode("utf-8", errors="replace").strip())
    _safe_extract(archive_path, snapshot_root)


def _run_clean_snapshot_replay_in_workspace(
    *,
    protocol_path: Path,
    output_dir: Path,
    workspace_root: Path,
) -> dict[str, Any]:
    protocol_path = protocol_path.resolve()
    protocol = read_json(protocol_path)
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(output_dir)
    output_dir.mkdir(parents=True)
    snapshot_root = Path(workspace_root) / "source_snapshot"
    snapshot_root.mkdir()
    archive_path = Path(workspace_root) / "source.tar"

    source = protocol.get("source_snapshot")
    replay = protocol.get("replay")
    if not isinstance(source, Mapping) or not isinstance(replay, Mapping):
        raise ValueError("clean replay protocol is missing source_snapshot or replay")
    base_commit = str(source["base_commit"])
    if _git("cat-file", "-t", base_commit) != "commit":
        raise ValueError("base snapshot object is not a Git commit")
    actual_tree = _git("rev-parse", f"{base_commit}^{{tree}}")
    if actual_tree != str(source["base_tree"]):
        raise ValueError("base snapshot tree hash mismatch")

    _export_commit(
        commit=base_commit,
        snapshot_root=snapshot_root,
        archive_path=archive_path,
    )
    overlays: list[dict[str, str]] = []
    raw_overlays = source.get("overlay_files")
    if not isinstance(raw_overlays, list):
        raise ValueError("clean replay protocol overlay_files must be a list")
    for item in raw_overlays:
        if not isinstance(item, Mapping):
            raise ValueError("clean replay overlay entry must be an object")
        relative = Path(str(item["path"]))
        expected = str(item["sha256"])
        method = _copy_verified(ROOT / relative, snapshot_root / relative, expected)
        overlays.append(
            {"path": relative.as_posix(), "sha256": expected, "method": method}
        )

    data = source.get("data_files")
    if not isinstance(data, list):
        raise ValueError("clean replay protocol data_files must be a list")
    for item in data:
        if not isinstance(item, Mapping):
            raise ValueError("clean replay data entry must be an object")
        relative = Path(str(item["path"]))
        expected = str(item["sha256"])
        method = _link_or_copy_verified(
            ROOT / relative,
            snapshot_root / relative,
            expected,
        )
        overlays.append(
            {"path": relative.as_posix(), "sha256": expected, "method": method}
        )

    archive_path.unlink()
    strategy_path = snapshot_root / str(replay["strategy_path"])
    if sha256_file(strategy_path) != str(replay["strategy_sha256"]):
        raise ValueError("snapshot strategy hash mismatch")
    worker_protocol = snapshot_root / str(replay["worker_protocol_path"])
    run_output = snapshot_root / "output" / "clean_snapshot_replay"
    command = [
        sys.executable,
        "-m",
        "tools.paper_experiments.workflow_comparison_worker",
        "--protocol",
        str(worker_protocol),
        "--source",
        str(strategy_path),
        "--output-dir",
        str(run_output),
    ]
    started = time.perf_counter()
    completed = subprocess.run(
        command,
        cwd=snapshot_root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        timeout=float(replay["timeout_sec"]),
    )
    wall_sec = time.perf_counter() - started
    (output_dir / "stdout.txt").write_text(completed.stdout, encoding="utf-8")
    (output_dir / "stderr.txt").write_text(completed.stderr, encoding="utf-8")
    summary_path = run_output / "summary.json"
    if not summary_path.is_file():
        raise RuntimeError(
            f"clean snapshot replay exited {completed.returncode} without summary.json"
        )
    summary = read_json(summary_path)
    failures: list[str] = []
    try:
        normalized = normalized_summary(summary)
        normalized_digest = sha256_bytes(canonical_json_bytes(normalized))
    except Exception as exc:
        normalized = {}
        normalized_digest = ""
        failures.append(
            f"summary normalization failed: {type(exc).__name__}: {exc}"
        )
    expected_digest = str(replay["expected_normalized_digest"])
    source_clean = not (snapshot_root / ".git").exists()
    if completed.returncode != 0 or not bool(summary.get("ok")):
        failures.append(
            f"worker failed: {summary.get('status')} {summary.get('reason')}"
        )
    if normalized_digest and normalized_digest != expected_digest:
        failures.append(
            f"normalized digest mismatch: {normalized_digest} != {expected_digest}"
        )
    if not source_clean:
        failures.append("source snapshot unexpectedly contains .git metadata")

    manifest = {
        "base_commit": base_commit,
        "base_tree": actual_tree,
        "archive_export": "git archive",
        "source_snapshot_has_git_metadata": not source_clean,
        "overlays": overlays,
    }
    write_json(output_dir / "snapshot_manifest.json", manifest)
    write_json(output_dir / "normalized_summary.json", normalized)
    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "experiment_id": str(protocol["experiment_id"]),
        "valid": not failures,
        "classification": "clean-source same-host replay",
        "independent_reproducibility_claim": false_value(),
        "protocol_path": str(protocol_path),
        "protocol_sha256": sha256_file(protocol_path),
        "base_commit": base_commit,
        "base_tree": actual_tree,
        "strategy_sha256": sha256_file(strategy_path),
        "return_code": int(completed.returncode),
        "wall_sec": wall_sec,
        "summary_sha256": sha256_file(summary_path),
        "normalized_digest": normalized_digest,
        "expected_normalized_digest": expected_digest,
        "exact_match": normalized_digest == expected_digest,
        "normalized_summary": normalized,
        "snapshot_manifest": manifest,
        "limitations": [
            "The replay used the same physical host, Python executable, dependency installation, and licensed local market data as the original workspace.",
            "The source tree was exported cleanly, but the untracked first-passage universe artifact and ignored panel were added through a hash-bound overlay.",
            "This establishes clean-source same-host repeatability, not independent reproduction by a separate party or environment."
        ],
        "failures": failures,
        "environment": environment_identity(),
    }
    write_json(output_dir / "report.json", report)
    return report


def run_clean_snapshot_replay(
    *,
    protocol_path: Path,
    output_dir: Path,
) -> dict[str, Any]:
    """Run a clean replay in disposable storage and retain only evidence."""

    scratch_parent = comparison_workspace_root()
    scratch_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="clean_snapshot_",
        dir=str(scratch_parent),
    ) as scratch:
        return _run_clean_snapshot_replay_in_workspace(
            protocol_path=protocol_path,
            output_dir=output_dir,
            workspace_root=Path(scratch),
        )


def false_value() -> bool:
    return False


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(list(argv) if argv is not None else None)
    report = run_clean_snapshot_replay(
        protocol_path=args.protocol,
        output_dir=args.output_dir,
    )
    print(
        json.dumps(
            {
                "valid": report["valid"],
                "classification": report["classification"],
                "normalized_digest": report["normalized_digest"],
                "report": str(args.output_dir.resolve() / "report.json"),
            },
            ensure_ascii=True,
            sort_keys=True,
        )
    )
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
