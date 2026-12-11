"""Bind workers to the parent's code and environment; fail closed on drift."""

from __future__ import annotations

import importlib.metadata
import os
import platform
import re
import sys
from pathlib import Path

from core import package_source_path

from .identity import digest, tree_identity

BRIDGE_SCHEMA = 2

FRAMEWORK_DIRECTORIES = (
    "app",
    "backtest",
    "config",
    "core",
    "data",
    "quant_runtime",
    "runtime_lifecycle",
    "strategies",
    "trading",
)


class FrozenRuntimeChanged(RuntimeError):
    pass


def _distributions():
    selected = {}
    for distribution in importlib.metadata.distributions():
        name = distribution.metadata.get("Name")
        if name:
            # Keep import-path precedence without repeatedly searching every
            # installation directory once for each installed package.
            normalized = re.sub(r"[-_.]+", "-", name).casefold()
            selected.setdefault(normalized, distribution)
    return [(name, selected[name]) for name in sorted(selected, key=str.casefold)]


def runtime_packages() -> dict[str, str]:
    return {name: distribution.version for name, distribution in _distributions()}


def _stamp(path: Path):
    stat = path.stat()
    return (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)


def _directory_members(path: Path, *, kind: str):
    return _members_from_entries(_scan_directory(path), kind=kind)


def _scan_directory(path: Path):
    with os.scandir(path) as entries:
        return sorted(entries, key=lambda entry: entry.name.casefold())


def _members_from_entries(entries, *, kind: str):
    members = []
    for entry in entries:
        if entry.name == "__pycache__":
            continue
        if kind == "environment":
            if entry.name.endswith((".dist-info", ".egg-info", ".egg-link")):
                members.append(entry.name)
        elif kind == "metadata" or entry.name.casefold().endswith(".py") or entry.is_dir():
            members.append(entry.name)
    return members


def capture_runtime_watch() -> dict:
    import config

    import strategy_lab

    root = Path(config.__file__).resolve().parents[1]
    roots = [package_source_path(root, name) for name in FRAMEWORK_DIRECTORIES]
    roots.append(Path(strategy_lab.__file__).resolve().parent)
    source_files = set()
    source_directories = set()
    for base in roots:
        if not base.is_dir():
            continue
        for directory, subdirs, filenames in os.walk(base):
            subdirs[:] = sorted((name for name in subdirs if name != "__pycache__"), key=str.casefold)
            for name in sorted(filenames, key=str.casefold):
                if not name.casefold().endswith(".py"):
                    continue
                path = Path(directory) / name
                source_files.add(path.resolve())
                parent = path.parent
                while True:
                    source_directories.add(parent.resolve())
                    if parent == base:
                        break
                    parent = parent.parent
    metadata_files = set()
    metadata_directories = set()
    environment_roots = set()
    for _name, distribution in _distributions():
        metadata = getattr(distribution, "_path", None)
        if metadata is None:
            raise FrozenRuntimeChanged("distribution metadata location cannot be verified")
        path = Path(str(metadata)).resolve()
        if path.is_dir():
            metadata_directories.add(path)
            environment_roots.add(path.parent)
            metadata_files.update(
                item for item in sorted(path.iterdir(), key=lambda p: p.name.casefold()) if item.is_file()
            )
        elif path.is_file():
            metadata_files.add(path)
            environment_roots.add(path.parent)
        else:
            raise FrozenRuntimeChanged(f"distribution metadata is unavailable: {path}")
    return {
        "files": {
            str(path): _stamp(path) for path in sorted(source_files | metadata_files, key=lambda p: str(p).casefold())
        },
        "source_directories": {
            str(path): _directory_members(path, kind="source")
            for path in sorted(source_directories, key=lambda p: str(p).casefold())
        },
        "metadata_directories": {
            str(path): _directory_members(path, kind="metadata")
            for path in sorted(metadata_directories, key=lambda p: str(p).casefold())
        },
        "environment_roots": {
            str(path): _directory_members(path, kind="environment")
            for path in sorted(environment_roots, key=lambda p: str(p).casefold())
        },
    }


class RuntimeGuard:
    def __init__(self, snapshot: dict):
        if (
            snapshot.get("schema_version") != 1
            or not snapshot.get("identity")
            or not snapshot.get("watch", {}).get("files")
        ):
            raise FrozenRuntimeChanged("worker requires a complete frozen runtime snapshot")
        self.snapshot = snapshot
        self._files_by_directory = {}
        self._memberships = {}
        for raw, expected in snapshot["watch"]["files"].items():
            path = Path(raw)
            self._files_by_directory.setdefault(path.parent, {})[path.name] = tuple(expected)
        for field, kind in (
            ("source_directories", "source"),
            ("metadata_directories", "metadata"),
            ("environment_roots", "environment"),
        ):
            for raw, expected in snapshot["watch"].get(field, {}).items():
                self._memberships.setdefault(Path(raw), []).append((kind, list(expected)))
        self._directories = tuple(
            sorted(self._files_by_directory.keys() | self._memberships.keys(), key=lambda path: str(path).casefold())
        )

    @classmethod
    def capture(cls):
        watch = capture_runtime_watch()
        identity = runtime_identity()
        guard = cls({"schema_version": 1, "identity": identity, "watch": watch})
        guard.check()
        return guard

    @classmethod
    def verify_worker(cls, snapshot: dict):
        guard = cls(snapshot)
        guard.check()
        if digest(runtime_identity()) != digest(snapshot["identity"]):
            raise FrozenRuntimeChanged("worker runtime identity differs from the frozen run")
        guard.check()
        return guard

    def check(self) -> None:
        try:
            for directory in self._directories:
                # Fresh DirEntry objects on every check. On Windows their stat
                # data comes from the same directory enumeration, avoiding a
                # separate filesystem call for each of the frozen files.
                entries = _scan_directory(directory)
                by_name = {entry.name: entry for entry in entries}
                for name, expected in self._files_by_directory.get(directory, {}).items():
                    entry = by_name.get(name)
                    if entry is None:
                        raise FrozenRuntimeChanged(f"runtime file is unavailable: {directory / name}")
                    stat = entry.stat()
                    if (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns) != expected:
                        raise FrozenRuntimeChanged(f"runtime code or installation metadata changed: {directory / name}")
                for kind, expected in self._memberships.get(directory, ()):
                    if _members_from_entries(entries, kind=kind) != expected:
                        raise FrozenRuntimeChanged(f"runtime {kind} namespace changed: {directory}")
        except OSError as exc:
            raise FrozenRuntimeChanged(f"cannot verify frozen runtime: {exc}") from exc
        for name, expected in self.snapshot["identity"].get("numeric_environment", {}).items():
            if os.environ.get(name) != expected:
                raise FrozenRuntimeChanged(f"runtime numerical environment changed: {name}")


def runtime_identity() -> dict:
    import config

    import strategy_lab

    root = Path(config.__file__).resolve().parents[1]
    package_root = Path(strategy_lab.__file__).resolve().parent
    packages = runtime_packages()
    return {
        "bridge_schema": BRIDGE_SCHEMA,
        "python": sys.version,
        "platform": platform.platform(),
        "numeric_environment": {
            name: os.environ.get(name)
            for name in (
                "NUMBA_DISABLE_JIT",
                "NUMBA_CPU_NAME",
                "NUMBA_CPU_FEATURES",
                "PANDAS_COPY_ON_WRITE",
                "PYTHONHASHSEED",
            )
        },
        "worker_numeric_threads": 1,
        "packages": packages,
        "framework_sources": tree_identity(
            root,
            tuple(package_source_path(root, name).relative_to(root).as_posix() for name in FRAMEWORK_DIRECTORIES),
        ),
        "lab_sources": tree_identity(package_root.parent, (package_root.name,)),
    }
