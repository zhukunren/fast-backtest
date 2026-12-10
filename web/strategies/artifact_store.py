"""Owned immutable user revisions outside every trusted Python library."""

import hashlib
import json
import os
import re
import time
from pathlib import Path
from uuid import uuid4

from core.runtime.artifact_paths import cache_root
from core.runtime.output_lock import output_run_lock
from web.domains.codex.requests.identity import CodexPrincipal

_ID = re.compile(r"strategy-[0-9a-f]{32}\Z")
_REVISION = re.compile(r"revision-[0-9a-f]{32}\Z")
ROOT = Path(__file__).resolve().parents[2]


class ArtifactUnavailable(ValueError):
    pass


def _same_directory(left, right):
    if left == right:
        return True
    try:
        return left.samefile(right)
    except OSError:
        return False


def _root(principal: CodexPrincipal):
    cache = cache_root().resolve()
    base = (cache / "user-strategies").resolve()
    intended = base / hashlib.sha256(principal.user_id.encode()).hexdigest()
    root = intended.resolve()
    if (
        root.is_relative_to(ROOT)
        or any(_same_directory(parent, ROOT) for parent in root.parents)
        or not _same_directory(base.parent, cache)
        or not _same_directory(root.parent, base)
        or intended.is_symlink()
    ):
        raise ArtifactUnavailable("user_strategy_storage_invalid")
    return root


def _path(principal, strategy_id):
    if not isinstance(strategy_id, str) or not _ID.fullmatch(strategy_id):
        raise ArtifactUnavailable("strategy_not_found")
    root = _root(principal)
    path = (root / strategy_id).resolve()
    if path.parent != root or (root / strategy_id).is_symlink():
        raise ArtifactUnavailable("strategy_not_found")
    return path


def _read(path):
    with path.open("rb") as handle:
        data = handle.read(256 * 1024 + 1)
    if len(data) > 256 * 1024:
        raise ArtifactUnavailable("strategy_record_invalid")
    value = json.loads(data)
    if type(value) is not dict:
        raise ArtifactUnavailable("strategy_record_invalid")
    return value


def _write(path, value):
    encoded = json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False, indent=2).encode()
    if len(encoded) > 256 * 1024:
        raise ArtifactUnavailable("strategy_record_invalid")
    with path.open("xb") as handle:
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())


def _publish_current(directory, revision):
    temporary = directory / (".current-" + uuid4().hex + ".json")
    _write(temporary, {"revision": revision})
    os.replace(temporary, directory / "current.json")


def load_strategy_revision(principal, strategy_id, revision=None):
    directory = _path(principal, strategy_id)
    current = _read(directory / "current.json")
    revision = revision or current.get("revision")
    if not isinstance(revision, str) or not _REVISION.fullmatch(revision):
        raise ArtifactUnavailable("strategy_not_found")
    location = (directory / "revisions" / revision).resolve()
    if not location.is_relative_to(directory) or location.is_symlink():
        raise ArtifactUnavailable("strategy_not_found")
    record = _read(location / "manifest.json")
    if (
        record.get("owner_id") != principal.user_id
        or record.get("strategy_id") != strategy_id
        or record.get("revision") != revision
        or record.get("execution_origin") != "isolated_user"
    ):
        raise ArtifactUnavailable("strategy_not_found")
    source_path = location / "strategy.py"
    if source_path.is_symlink() or not source_path.resolve().is_relative_to(location):
        raise ArtifactUnavailable("strategy_record_invalid")
    with source_path.open("rb") as handle:
        source = handle.read(200001)
    if len(source) > 200000 or hashlib.sha256(source).hexdigest() != record.get("source_sha256"):
        raise ArtifactUnavailable("strategy_source_changed")
    record["source"] = source.decode("utf-8")
    return record


def current_revision(principal, strategy_id):
    return _read(_path(principal, strategy_id) / "current.json").get("revision")


def public_strategy(record):
    return {
        key: record[key]
        for key in ("strategy_id", "revision", "source_sha256", "created_at", "request", "description", "feedback")
    }


def list_user_strategies(principal):
    root = _root(principal)
    if not root.exists():
        return []
    result = []
    for path in sorted(root.iterdir(), key=lambda value: value.name.casefold()):
        if path.is_dir() and _ID.fullmatch(path.name):
            result.append(public_strategy(load_strategy_revision(principal, path.name)))
    return result


def save_user_strategy(
    principal, *, task_id, source: bytes, request, description, feedback, strategy_id=None, expected_revision=None
):
    if type(source) is not bytes or len(source) > 200000:
        raise ArtifactUnavailable("strategy_source_invalid")
    source.decode("utf-8")
    root = _root(principal)
    root.mkdir(parents=True, exist_ok=True)
    with output_run_lock(root, run_id=task_id, purpose="save_personal_strategy"):
        return _save_revision(
            principal, task_id, source, request, description, feedback, strategy_id, expected_revision
        )


def _save_revision(principal, task_id, source, request, description, feedback, strategy_id, expected_revision):
    digest = hashlib.sha256(source).hexdigest()
    root = _root(principal)
    # A retry after publication recovers the same task/source instead of
    # producing another strategy or silently replacing its revision.
    for path in sorted(root.iterdir(), key=lambda value: value.name.casefold()):
        if path.is_dir() and _ID.fullmatch(path.name):
            existing = load_strategy_revision(principal, path.name)
            if existing.get("task_id") == task_id and existing["source_sha256"] == digest:
                return public_strategy(existing)
    if strategy_id is not None:
        current = load_strategy_revision(principal, strategy_id)
        if current["revision"] != expected_revision:
            raise ArtifactUnavailable("strategy_revision_changed")
    strategy_id, revision = strategy_id or "strategy-" + uuid4().hex, "revision-" + uuid4().hex
    directory = _path(principal, strategy_id)
    location = directory / "revisions" / revision
    location.mkdir(parents=True, exist_ok=False)
    record = {
        "version": 1,
        "strategy_id": strategy_id,
        "revision": revision,
        "owner_id": principal.user_id,
        "execution_origin": "isolated_user",
        "task_id": task_id,
        "source_sha256": digest,
        "public_contract": "web-strategy-authoring-v1",
        "created_at": time.time(),
        "request": request,
        "description": description,
        "feedback": feedback,
    }
    with (location / "strategy.py").open("xb") as handle:
        handle.write(source)
        handle.flush()
        os.fsync(handle.fileno())
    _write(location / "manifest.json", record)
    _publish_current(directory, revision)
    return public_strategy(record)
