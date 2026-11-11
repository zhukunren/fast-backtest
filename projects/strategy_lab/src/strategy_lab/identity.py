from __future__ import annotations

import hashlib
import json
import math
import os
from collections.abc import Mapping
from enum import Enum
from pathlib import Path


def json_value(value):
    if isinstance(value, Mapping):
        return {str(key): json_value(item) for key, item in sorted(value.items(), key=lambda p: str(p[0]).casefold())}
    if isinstance(value, (tuple, list)):
        return [json_value(item) for item in value]
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, Enum):
        return json_value(value.value)
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return value
    raise TypeError(f"expected finite JSON data, got {type(value).__name__}")


def canonical(value) -> str:
    return json.dumps(json_value(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def file_sha256(path: Path) -> str:
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def write_json(path: Path, value) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(json_value(value), ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False))
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def tree_identity(root: Path, directories: tuple[str, ...]) -> str:
    result = hashlib.sha256()
    for directory in sorted(directories, key=str.casefold):
        base = root / directory
        for path in sorted(base.rglob("*.py"), key=lambda p: p.as_posix().casefold()):
            if "__pycache__" in path.parts:
                continue
            result.update(path.relative_to(root).as_posix().encode("utf-8"))
            result.update(bytes.fromhex(file_sha256(path)))
    return result.hexdigest()
