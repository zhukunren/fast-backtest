"""Publish canonical strategy sources into declared Web library snapshots."""

from __future__ import annotations

import argparse
import configparser
import hashlib
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Sequence


ROOT = Path(__file__).resolve().parents[1]
MANIFEST_RELATIVE_PATH = PurePosixPath("web/strategy_publication_manifest.json")
HASH_NORMALIZATION = "utf8_lf_sha256"
_MANIFEST_KEYS = frozenset({"schema_version", "authority", "hash_normalization", "entries"})
_ENTRY_KEYS = frozenset(
    {
        "name",
        "source",
        "snapshot",
        "config",
        "source_sha256",
        "snapshot_sha256",
        "config_sha256",
    }
)
_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_]*\Z")
_SHA256_PATTERN = re.compile(r"[0-9a-f]{64}\Z")


class PublicationError(RuntimeError):
    """Raised when the publication declaration or a managed snapshot is invalid."""


@dataclass(frozen=True)
class PublicationEntry:
    name: str
    source_relative: str
    snapshot_relative: str
    config_relative: str
    source_path: Path
    snapshot_path: Path
    config_path: Path
    source_sha256: str
    snapshot_sha256: str
    config_sha256: str


@dataclass(frozen=True)
class SourceIdentity:
    source_bytes: bytes
    source_sha256: str
    config_sha256: str


@dataclass(frozen=True)
class _StagedUpdate:
    destination: Path
    replacement: Path
    rollback: Path | None


def _fail(message: str) -> PublicationError:
    return PublicationError(message)


def _require_exact_keys(payload: dict[str, Any], expected: frozenset[str], *, label: str) -> None:
    actual = frozenset(payload)
    missing = sorted(expected - actual, key=str.casefold)
    extra = sorted(actual - expected, key=str.casefold)
    if missing or extra:
        raise _fail(f"{label} keys mismatch: missing={missing} extra={extra}")


def _resolve_declared_path(repo_root: Path, raw: Any, *, label: str) -> tuple[str, Path]:
    if not isinstance(raw, str) or not raw:
        raise _fail(f"{label} must be a non-empty repository-relative path")
    if "\\" in raw:
        raise _fail(f"{label} must use POSIX separators: {raw!r}")
    relative = PurePosixPath(raw)
    if relative.is_absolute() or relative.as_posix() != raw:
        raise _fail(f"{label} must be a canonical repository-relative path: {raw!r}")
    if any(part in {"", ".", ".."} or ":" in part for part in relative.parts):
        raise _fail(f"{label} contains an unsafe path component: {raw!r}")
    root = repo_root.resolve()
    lexical = root / Path(*relative.parts)
    resolved = lexical.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise _fail(f"{label} escapes the repository root: {raw!r}") from exc
    _reject_path_indirection(root, lexical, label=label)
    return raw, lexical


def _reject_path_indirection(root: Path, path: Path, *, label: str) -> None:
    try:
        relative = path.relative_to(root)
    except ValueError as exc:
        raise _fail(f"{label} escapes the repository root: {path}") from exc
    cursor = root
    for part in relative.parts:
        cursor = cursor / part
        is_junction = getattr(cursor, "is_junction", None)
        if cursor.is_symlink() or (callable(is_junction) and is_junction()):
            raise _fail(f"{label} cannot traverse a symlink or junction: {cursor}")
        if cursor.exists() and cursor.resolve() != cursor:
            raise _fail(f"{label} contains filesystem path indirection: {cursor}")


def _optional_sha256(raw: Any, *, label: str) -> str:
    if not isinstance(raw, str):
        raise _fail(f"{label} must be a string")
    if raw and not _SHA256_PATTERN.fullmatch(raw):
        raise _fail(f"{label} must be blank or a lowercase SHA-256 digest")
    return raw


def _load_entry(repo_root: Path, raw: Any, *, index: int) -> PublicationEntry:
    label = f"entries[{index}]"
    if not isinstance(raw, dict):
        raise _fail(f"{label} must be an object")
    _require_exact_keys(raw, _ENTRY_KEYS, label=label)
    name = raw["name"]
    if not isinstance(name, str) or _NAME_PATTERN.fullmatch(name) is None:
        raise _fail(f"{label}.name is invalid: {name!r}")

    source_relative, source_path = _resolve_declared_path(
        repo_root,
        raw["source"],
        label=f"{label}.source",
    )
    snapshot_relative, snapshot_path = _resolve_declared_path(
        repo_root,
        raw["snapshot"],
        label=f"{label}.snapshot",
    )
    config_relative, config_path = _resolve_declared_path(
        repo_root,
        raw["config"],
        label=f"{label}.config",
    )
    source_parts = PurePosixPath(source_relative).parts
    expected_snapshot = f"web/strategy_library/{name}/strategy.py"
    expected_config = f"web/strategy_library/{name}/config.ini"
    if source_parts[0] != "strategy_library" or not source_relative.endswith(".py"):
        raise _fail(f"{label}.source must be a Python file under strategy_library")
    if source_path.stem != name:
        raise _fail(f"{label}.source basename must match the managed strategy name")
    if snapshot_relative != expected_snapshot:
        raise _fail(f"{label}.snapshot must equal {expected_snapshot!r}")
    if config_relative != expected_config:
        raise _fail(f"{label}.config must equal {expected_config!r}")

    return PublicationEntry(
        name=name,
        source_relative=source_relative,
        snapshot_relative=snapshot_relative,
        config_relative=config_relative,
        source_path=source_path,
        snapshot_path=snapshot_path,
        config_path=config_path,
        source_sha256=_optional_sha256(raw["source_sha256"], label=f"{label}.source_sha256"),
        snapshot_sha256=_optional_sha256(raw["snapshot_sha256"], label=f"{label}.snapshot_sha256"),
        config_sha256=_optional_sha256(raw["config_sha256"], label=f"{label}.config_sha256"),
    )


def load_manifest(repo_root: Path = ROOT) -> tuple[Path, tuple[PublicationEntry, ...]]:
    root = repo_root.resolve()
    manifest_path = root / Path(*MANIFEST_RELATIVE_PATH.parts)
    _reject_path_indirection(root, manifest_path, label="publication manifest")
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise _fail(f"publication manifest is missing or is a symlink: {manifest_path}")
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise _fail(f"publication manifest is not valid UTF-8 JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise _fail("publication manifest root must be an object")
    _require_exact_keys(payload, _MANIFEST_KEYS, label="manifest")
    if payload["schema_version"] != 1 or isinstance(payload["schema_version"], bool):
        raise _fail("manifest.schema_version must equal 1")
    if payload["authority"] != "strategy_library":
        raise _fail("manifest.authority must equal 'strategy_library'")
    if payload["hash_normalization"] != HASH_NORMALIZATION:
        raise _fail(f"manifest.hash_normalization must equal {HASH_NORMALIZATION!r}")
    raw_entries = payload["entries"]
    if not isinstance(raw_entries, list) or not raw_entries:
        raise _fail("manifest.entries must be a non-empty list")
    entries = tuple(_load_entry(root, raw, index=index) for index, raw in enumerate(raw_entries))

    names = [entry.name for entry in entries]
    if names != sorted(names, key=str.casefold):
        raise _fail("manifest.entries must be sorted by name using case-insensitive ordering")
    for label, values in (
        ("name", names),
        ("source", [entry.source_relative for entry in entries]),
        ("snapshot", [entry.snapshot_relative for entry in entries]),
        ("config", [entry.config_relative for entry in entries]),
    ):
        folded = [value.casefold() for value in values]
        if len(folded) != len(set(folded)):
            raise _fail(f"manifest.entries contains duplicate {label} ownership")
    return manifest_path, entries


def _normalized_text_bytes(path: Path, *, label: str) -> tuple[bytes, bytes]:
    if path.is_symlink() or not path.is_file():
        raise _fail(f"{label} is missing or is a symlink: {path}")
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise _fail(f"{label} is not readable UTF-8 text: {path}: {exc}") from exc
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
    return raw, normalized


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _validate_web_config(entry: PublicationEntry, normalized: bytes) -> None:
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    try:
        parser.read_string(normalized.decode("utf-8"), source=entry.config_relative)
    except (configparser.Error, UnicodeError) as exc:
        raise _fail(f"managed config is invalid: {entry.config_relative}: {exc}") from exc
    if not parser.has_section("strategy") or parser.get("strategy", "module", fallback="").strip() != "strategy.py":
        raise _fail(f"managed config must set [strategy] module = strategy.py: {entry.config_relative}")


def _read_source_identities(entries: Sequence[PublicationEntry]) -> dict[str, SourceIdentity]:
    identities: dict[str, SourceIdentity] = {}
    for entry in entries:
        source_bytes, normalized_source = _normalized_text_bytes(
            entry.source_path,
            label=f"canonical source for {entry.name}",
        )
        _, normalized_config = _normalized_text_bytes(
            entry.config_path,
            label=f"Web config for {entry.name}",
        )
        _validate_web_config(entry, normalized_config)
        identities[entry.name] = SourceIdentity(
            source_bytes=source_bytes,
            source_sha256=_sha256(normalized_source),
            config_sha256=_sha256(normalized_config),
        )
    return identities


def _render_manifest(entries: Sequence[PublicationEntry], identities: dict[str, SourceIdentity]) -> bytes:
    payload = {
        "schema_version": 1,
        "authority": "strategy_library",
        "hash_normalization": HASH_NORMALIZATION,
        "entries": [
            {
                "name": entry.name,
                "source": entry.source_relative,
                "snapshot": entry.snapshot_relative,
                "config": entry.config_relative,
                "source_sha256": identities[entry.name].source_sha256,
                "snapshot_sha256": identities[entry.name].source_sha256,
                "config_sha256": identities[entry.name].config_sha256,
            }
            for entry in entries
        ],
    }
    return (json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _validate_destinations(
    repo_root: Path,
    manifest_path: Path,
    entries: Sequence[PublicationEntry],
) -> None:
    root = repo_root.resolve()
    for entry in entries:
        for path, label in (
            (entry.source_path, f"canonical source for {entry.name}"),
            (entry.snapshot_path, f"snapshot destination for {entry.name}"),
            (entry.config_path, f"Web config for {entry.name}"),
        ):
            _reject_path_indirection(root, path, label=label)
    _reject_path_indirection(root, manifest_path, label="publication manifest")
    for path, label in (
        *((entry.snapshot_path, f"snapshot destination for {entry.name}") for entry in entries),
        (manifest_path, "publication manifest"),
    ):
        if path.is_symlink():
            raise _fail(f"{label} cannot be a symlink: {path}")
        if not path.parent.is_dir() or path.parent.is_symlink():
            raise _fail(f"{label} parent must be an existing regular directory: {path.parent}")
        if path.exists() and not path.is_file():
            raise _fail(f"{label} must be a regular file: {path}")


def _stage_bytes(destination: Path, content: bytes, temporary_paths: list[Path], *, purpose: str) -> Path:
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.{purpose}.",
        suffix=".tmp",
        dir=destination.parent,
    )
    temporary = Path(temporary_name)
    temporary_paths.append(temporary)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    return temporary


def _prepare_updates(
    updates: Sequence[tuple[Path, bytes]],
    temporary_paths: list[Path],
) -> list[_StagedUpdate]:
    staged: list[_StagedUpdate] = []
    for destination, content in updates:
        previous = destination.read_bytes() if destination.is_file() else None
        if previous == content:
            continue
        replacement = _stage_bytes(destination, content, temporary_paths, purpose="publish")
        rollback = (
            _stage_bytes(destination, previous, temporary_paths, purpose="rollback")
            if previous is not None
            else None
        )
        staged.append(_StagedUpdate(destination, replacement, rollback))
    return staged


def _rollback_updates(applied: Sequence[_StagedUpdate]) -> list[str]:
    errors: list[str] = []
    for update in reversed(applied):
        try:
            if update.rollback is None:
                update.destination.unlink(missing_ok=True)
            else:
                os.replace(update.rollback, update.destination)
        except OSError as exc:
            errors.append(f"{update.destination}: {exc}")
    return errors


def _atomic_publish(
    updates: Sequence[tuple[Path, bytes]],
    *,
    verify: Callable[[], None] | None = None,
) -> tuple[Path, ...]:
    temporary_paths: list[Path] = []
    applied: list[_StagedUpdate] = []
    try:
        staged = _prepare_updates(updates, temporary_paths)
        for update in staged:
            os.replace(update.replacement, update.destination)
            applied.append(update)
        if verify is not None:
            verify()
        return tuple(update.destination for update in applied)
    except (OSError, PublicationError) as exc:
        rollback_errors = _rollback_updates(applied)
        detail = f"atomic publication failed and restored {len(applied)} applied file(s): {exc}"
        if rollback_errors:
            detail += "; rollback failures: " + " | ".join(rollback_errors)
        raise _fail(detail) from exc
    finally:
        for temporary in temporary_paths:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def _report(
    *,
    mode: str,
    repo_root: Path,
    manifest_path: Path,
    entries: Sequence[PublicationEntry],
    updated: Sequence[Path] = (),
) -> dict[str, Any]:
    root = repo_root.resolve()
    return {
        "ok": True,
        "mode": mode,
        "managed_count": len(entries),
        "manifest": manifest_path.relative_to(root).as_posix(),
        "hash_normalization": HASH_NORMALIZATION,
        "managed_names": [entry.name for entry in entries],
        "updated": [path.relative_to(root).as_posix() for path in updated],
    }


def check_publication(repo_root: Path = ROOT) -> dict[str, Any]:
    root = repo_root.resolve()
    manifest_path, entries = load_manifest(root)
    _validate_destinations(root, manifest_path, entries)
    identities = _read_source_identities(entries)
    errors: list[str] = []
    for entry in entries:
        identity = identities[entry.name]
        try:
            _, normalized_snapshot = _normalized_text_bytes(
                entry.snapshot_path,
                label=f"Web snapshot for {entry.name}",
            )
        except PublicationError as exc:
            errors.append(str(exc))
            continue
        actual_snapshot_sha256 = _sha256(normalized_snapshot)
        for field, recorded, actual in (
            ("source_sha256", entry.source_sha256, identity.source_sha256),
            ("snapshot_sha256", entry.snapshot_sha256, actual_snapshot_sha256),
            ("config_sha256", entry.config_sha256, identity.config_sha256),
        ):
            if recorded != actual:
                errors.append(
                    f"{entry.name}.{field} drift: recorded={recorded or '<blank>'} actual={actual}"
                )
        if actual_snapshot_sha256 != identity.source_sha256:
            errors.append(
                f"{entry.name} snapshot content differs from canonical source after LF normalization"
            )
    if errors:
        raise _fail("publication check failed:\n- " + "\n- ".join(errors))
    return _report(
        mode="check",
        repo_root=root,
        manifest_path=manifest_path,
        entries=entries,
    )


def publish(repo_root: Path = ROOT) -> dict[str, Any]:
    root = repo_root.resolve()
    manifest_path, entries = load_manifest(root)
    identities = _read_source_identities(entries)
    _validate_destinations(root, manifest_path, entries)
    updates = [
        (entry.snapshot_path, identities[entry.name].source_bytes)
        for entry in entries
    ]
    updates.append((manifest_path, _render_manifest(entries, identities)))
    updated = _atomic_publish(updates, verify=lambda: check_publication(root))
    return _report(
        mode="publish",
        repo_root=root,
        manifest_path=manifest_path,
        entries=entries,
        updated=updated,
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Publish or verify declared Web strategy snapshots from strategy_library.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify the manifest and snapshots without writing files.",
    )
    parser.add_argument("--repo-root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        report = check_publication(args.repo_root) if args.check else publish(args.repo_root)
    except PublicationError as exc:
        print(
            json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True, sort_keys=True),
            file=sys.stderr,
        )
        return 1
    print(json.dumps(report, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
