"""Bounded archive extraction for Web strategy uploads."""

from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from web.maintenance_common import MaintenanceRequestError

MAX_ZIP_TOTAL_BYTES = 50 * 1024 * 1024
MAX_ZIP_FILES = 400


def safe_zip_parts(filename: str) -> tuple[str, ...] | None:
    normalized = str(filename or "").replace("\\", "/")
    if not normalized or normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise MaintenanceRequestError("zip 包含非法路径")
    parts = tuple(part for part in PurePosixPath(normalized).parts if part not in {"", "."})
    if not parts:
        return None
    if any(part == ".." or ":" in part or part.endswith((" ", ".")) for part in parts):
        raise MaintenanceRequestError("zip 包含非法路径")
    return None if parts[0] == "__MACOSX" else parts


def extract_zip_upload(upload: Any, target_dir: Path) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    try:
        archive = zipfile.ZipFile(upload.stream)
    except zipfile.BadZipFile as exc:
        raise MaintenanceRequestError("zip 包无法读取") from exc
    destinations: set[str] = set()
    with archive:
        infos = [info for info in archive.infolist() if not info.is_dir()]
        if len(infos) > MAX_ZIP_FILES:
            raise MaintenanceRequestError("zip 文件数量过多")
        if sum(int(info.file_size or 0) for info in infos) > MAX_ZIP_TOTAL_BYTES:
            raise MaintenanceRequestError("zip 解压内容不能超过 50MB")
        for info in infos:
            if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                raise MaintenanceRequestError("zip 不能包含符号链接")
            parts = safe_zip_parts(info.filename)
            if parts is None:
                continue
            destination = target_dir.joinpath(*parts)
            key = str(destination.relative_to(target_dir)).casefold()
            if key in destinations:
                raise MaintenanceRequestError("zip 包含重复文件路径")
            destinations.add(key)
            try:
                destination.resolve().relative_to(target_dir.resolve())
            except (OSError, RuntimeError, ValueError) as exc:
                raise MaintenanceRequestError("zip 解压路径越界") from exc
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, destination.open("wb") as output:
                shutil.copyfileobj(source, output)


def select_zip_payload_root(extract_dir: Path) -> Path:
    children = sorted(extract_dir.iterdir(), key=lambda path: path.name.casefold())
    files = [path for path in children if path.is_file()]
    directories = [path for path in children if path.is_dir()]
    return (
        directories[0]
        if not (extract_dir / "config.ini").is_file() and len(directories) == 1 and not files
        else extract_dir
    )


def materialize_zip_payload(source_root: Path, target_dir: Path) -> None:
    shutil.copytree(source_root, target_dir)
    if not (target_dir / "config.ini").is_file():
        raise MaintenanceRequestError("zip 缺少 config.ini")
    if not (target_dir / "strategy_description.json").is_file():
        raise MaintenanceRequestError("zip 缺少 strategy_description.json")


__all__ = ["extract_zip_upload", "materialize_zip_payload", "safe_zip_parts", "select_zip_payload_root"]
