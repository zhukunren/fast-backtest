"""Portable, opt-in artifact receipts; never migrate or authorize an old run."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from contextlib import ExitStack, closing
from pathlib import Path, PurePosixPath

from .identity import digest, file_sha256, write_json
from .ledger import RUN_MANIFEST_SCHEMA, expected_task_count, hash_task, task_set_record
from .observations import read_observations

LEGACY_SCHEMA = "strategy-lab-receipt-v1"
SCHEMA = "strategy-lab-receipt-v2"


def _relative(path, root):
    path = Path(path).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"artifact is outside --artifact-root: {path}")
    return path.relative_to(root).as_posix()


def _resolve(root, name):
    if not isinstance(name, str) or ":" in name or "\\" in name:
        raise ValueError("receipt artifact path must be relative POSIX text")
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("receipt artifact path escapes its root")
    resolved = (root / name).resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("receipt artifact path escapes its root")
    return resolved


def _snapshot(source, destination):
    with (
        closing(sqlite3.connect(Path(source).as_uri() + "?mode=ro", uri=True)) as reader,
        closing(sqlite3.connect(destination)) as writer,
    ):
        reader.backup(writer)
        # Restore one self-contained file, including a source's committed WAL.
        writer.execute("PRAGMA journal_mode=DELETE").fetchone()


def _ledger_binding(path, manifest, observation_path):
    with ExitStack() as stack:
        db = stack.enter_context(closing(sqlite3.connect(Path(path).as_uri() + "?mode=ro", uri=True)))
        db.execute("BEGIN")
        stored = db.execute("SELECT value FROM metadata WHERE key='identity'").fetchone()
        counts = dict(db.execute("SELECT state,COUNT(*) FROM tasks GROUP BY state"))
        binding = manifest["binding"]
        if stored is None or stored[0] != manifest["identity"] or digest(binding) != manifest["identity"]:
            raise ValueError("run manifest and ledger identities differ")
        if any(count for state, count in counts.items() if state != "done"):
            raise ValueError("portable receipts require a complete run; unfinished states remain unknown")
        total = expected_task_count(binding)
        if counts.get("done", 0) != total:
            raise ValueError("receipt ledger does not cover the expected task count")
        task_set = manifest.get("task_set")
        stored_set = db.execute("SELECT value FROM metadata WHERE key='task_set'").fetchone()
        if (stored_set is not None and json.loads(stored_set[0]) != task_set) or (
            stored_set is None and (task_set is not None or manifest.get("schema_version") == RUN_MANIFEST_SCHEMA)
        ):
            raise ValueError("receipt manifest and ledger task sets differ")
        if manifest.get("schema_version") == RUN_MANIFEST_SCHEMA and task_set is None:
            raise ValueError("receipt manifest is missing the frozen task set")
        observation_db = None
        if observation_path is not None:
            observation_db = stack.enter_context(
                closing(sqlite3.connect(Path(observation_path).as_uri() + "?mode=ro", uri=True))
            )
            observation_db.execute("BEGIN")
        export_observations = "account_observations" in binding
        expected_id = binding.get("selected_candidate_id")
        legacy_ids = (
            set(binding["selected_candidates"]) if task_set is None and "selected_candidates" in binding else None
        )
        content = hashlib.sha256()
        for row in db.execute("""
            SELECT t.task_id,t.seq,t.candidate_id,t.feature_group,t.parameters_json,t.result_json,a.result_json
            FROM tasks t LEFT JOIN task_attempts a ON a.task_id=t.task_id AND a.attempt=t.attempts ORDER BY t.seq
        """):
            task_id, _, candidate_id, _, _, encoded, latest = row
            if (
                task_id != digest({"run": manifest["identity"], "candidate": candidate_id})
                or (expected_id is not None and candidate_id != expected_id)
                or (legacy_ids is not None and candidate_id not in legacy_ids)
            ):
                raise ValueError("receipt ledger contains a different task identity")
            if task_set is not None:
                hash_task(content, row[:5])
            if encoded is None or encoded != latest:
                raise ValueError("receipt ledger is missing the final result or its matching attempt")
            result = json.loads(encoded)
            if result.get("candidate_id") != candidate_id or result.get("status") not in {"completed", "no_signal"}:
                raise ValueError("receipt task result differs from the completed task")
            reference = result.get("observations")
            if export_observations or reference is not None:
                if observation_db is None or not reference:
                    raise ValueError("receipt is missing declared account observations")
                context = result.get("strategy_evidence", {}).get("behavior_context")
                if (
                    not context
                    or reference.get("context") != context
                    or reference.get("candidate_id") != candidate_id
                    or reference.get("evidence_id")
                    != digest(
                        {
                            "schema": reference.get("schema"),
                            "candidate": candidate_id,
                            "task": task_id,
                            "context": context,
                        }
                    )
                ):
                    raise ValueError("receipt observation does not belong to the completed task")
                read_observations(observation_db, reference, validate_only=True)
        if task_set is not None and task_set_record(total, content) != task_set:
            raise ValueError("receipt ledger does not match its frozen task set")
        return counts


def write_receipt(run, target, *, artifact_root, extras=(), bundle=None):
    """Capture complete ledgers and referenced bytes, without executing strategy code."""
    run, target, root = Path(run).resolve(), Path(target).resolve(), Path(artifact_root).resolve()
    _relative(target, root)
    if target.exists():
        raise ValueError("receipt output exists; preserve it and use a new path")
    manifest = json.loads((run / "run_manifest.json").read_text(encoding="utf-8"))
    snapshots = target.parent / (target.stem + ".files")
    protected = [Path(manifest["candidate_directory"]).resolve()]
    for stamp in manifest["binding"]["input_identity"]["stamps"]:
        path = Path(stamp[0]).resolve()
        protected.append(path if path.is_dir() else path.parent)
    destinations = [target, snapshots, *([Path(bundle).resolve()] if bundle is not None else [])]
    if any(
        destination == directory or directory in destination.parents
        for destination in destinations
        for directory in protected
    ):
        raise ValueError("receipt outputs must not overlap immutable inputs or frozen candidates")
    if snapshots.exists() and any(snapshots.iterdir()):
        raise ValueError("receipt snapshot directory must be new/empty")
    snapshots.mkdir(parents=True, exist_ok=True)
    ledger_snapshot = snapshots / "run.sqlite"
    observation_snapshot = snapshots / "observations.sqlite" if (run / "observations.sqlite").is_file() else None
    try:
        _snapshot(run / "run.sqlite", ledger_snapshot)
        if observation_snapshot is not None:
            _snapshot(run / "observations.sqlite", observation_snapshot)
        counts = _ledger_binding(ledger_snapshot, manifest, observation_snapshot)
    except BaseException:
        ledger_snapshot.unlink(missing_ok=True)
        if observation_snapshot is not None:
            observation_snapshot.unlink(missing_ok=True)
        raise
    files = {}

    def add(path, role):
        path = Path(path).resolve()
        if not path.is_file():
            return  # input directories are represented by their enumerated files
        if path.name.casefold().endswith(
            (".local.ini", ".pem", ".key", ".p12", ".pfx")
        ) or path.name.casefold().startswith(".env"):
            raise ValueError("private configuration/key files cannot enter an artifact receipt")
        before = path.stat()
        sha = file_sha256(path)
        after = path.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError("artifact changed while calculating receipt")
        if not path.is_relative_to(root):
            copied = snapshots / "external" / digest(str(path))[:16] / path.name
            copied.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, copied)
            if file_sha256(copied) != sha:
                raise ValueError("external artifact changed during receipt copy")
            path = copied
        name = _relative(path, root)
        files[name] = {"path": name, "role": role, "bytes": after.st_size, "sha256": sha}

    add(run / "run_manifest.json", "original_run_manifest")
    add(ledger_snapshot, "complete_ledger_snapshot")
    if observation_snapshot is not None:
        add(observation_snapshot, "account_observations_snapshot")
    directory = Path(manifest["candidate_directory"])
    generation = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    source_name = generation.get("source_file")
    if source_name not in {"batch_source.py", "module_source.py"}:
        raise ValueError("unknown frozen source path")
    if file_sha256(directory / source_name) != generation["source_sha256"]:
        raise ValueError("frozen author source differs")
    from .candidates import catalog_binding

    if catalog_binding(generation) != manifest["binding"]["candidate_catalog"]:
        raise ValueError("candidate catalog binding differs from the run")
    for name in ("manifest.json", "candidates.sqlite", source_name):
        add(directory / name, "frozen_candidate_source")
    for stamp in manifest["binding"]["input_identity"]["stamps"]:
        path = Path(stamp[0])
        stat = path.stat()
        if (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns) != tuple(stamp[1:]):
            raise ValueError(f"run input changed since execution: {path}")
        add(path, "executed_input")
    for extra in extras:
        add(extra, "explicit_extra_artifact")
    runtime = manifest["binding"]["runtime"]
    record = {
        "schema": SCHEMA if manifest.get("task_set") is not None else LEGACY_SCHEMA,
        "run_identity": manifest["identity"],
        "counts": counts,
        "candidate_catalog": manifest["binding"]["candidate_catalog"],
        "runtime_digest": digest(runtime),
        "runtime_requirements": {
            key: runtime.get(key) for key in ("python", "platform", "framework_sources", "lab_sources")
        },
        "files": [files[name] for name in sorted(files, key=str.casefold)],
        "scope": "byte and ledger binding evidence; runtime must match for execution; no migration, profitability or performance certification",
    }
    if manifest.get("task_set") is not None:
        record["task_set"] = manifest["task_set"]
    else:
        record["scope"] = "legacy byte and ledger count evidence; historical task set digest is unavailable"
    record["identity"] = digest(record)
    write_json(target, record)
    result = {"path": str(target), "identity": record["identity"], "files": len(files)}
    if bundle is not None:
        destination = Path(bundle).resolve()
        if destination == root or (destination.exists() and any(destination.iterdir())):
            raise ValueError("receipt bundle directory must be new/empty and separate from its source root")
        destination.mkdir(parents=True, exist_ok=True)
        for item in record["files"]:
            source, copied = _resolve(root, item["path"]), _resolve(destination, item["path"])
            copied.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, copied)
        write_json(destination / "receipt.json", record)
        result["bundle"] = verify_receipt(destination / "receipt.json", artifact_root=destination)
    return result


def verify_receipt(path, *, artifact_root):
    record = json.loads(Path(path).read_text(encoding="utf-8"))
    identity = record.pop("identity", None)
    if record.get("schema") not in {LEGACY_SCHEMA, SCHEMA} or identity != digest(record):
        raise ValueError("receipt identity differs")
    root = Path(artifact_root).resolve()
    names = set()
    roles = {}
    for item in record["files"]:
        file = _resolve(root, item["path"])
        if (
            item["path"] in names
            or not file.is_file()
            or file.stat().st_size != item["bytes"]
            or file_sha256(file) != item["sha256"]
        ):
            raise ValueError(f"receipt artifact missing or changed: {item['path']}")
        names.add(item["path"])
        roles.setdefault(item["role"], []).append(file)
    if any(len(roles.get(role, [])) != 1 for role in ("original_run_manifest", "complete_ledger_snapshot")):
        raise ValueError("receipt requires exactly one run manifest and ledger snapshot")
    observations = roles.get("account_observations_snapshot", [])
    if len(observations) > 1:
        raise ValueError("receipt contains multiple account observation snapshots")
    manifest = json.loads(roles["original_run_manifest"][0].read_text(encoding="utf-8"))
    scoped = record.get("schema") == SCHEMA
    if scoped != (manifest.get("task_set") is not None) or record.get("task_set") != manifest.get("task_set"):
        raise ValueError("receipt declared task set differs from the run manifest")
    if (
        record["run_identity"] != manifest["identity"]
        or record["counts"]
        != _ledger_binding(roles["complete_ledger_snapshot"][0], manifest, next(iter(observations), None))
        or record["candidate_catalog"] != manifest["binding"]["candidate_catalog"]
        or record["runtime_digest"] != digest(manifest["binding"]["runtime"])
    ):
        raise ValueError("receipt declared binding differs from captured artifacts")
    return {
        "ok": True,
        "identity": identity,
        "files_verified": len(names),
        "task_set_verified": scoped,
        "scope": record["scope"],
    }
