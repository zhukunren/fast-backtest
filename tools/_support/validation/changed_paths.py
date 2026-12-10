"""Normalize and decode Git paths for change-impact planning."""

from __future__ import annotations

import subprocess
from collections.abc import Iterable, Sequence
from pathlib import Path


def normalize_repo_path(path: str | Path) -> str:
    normalized = str(path).replace("\\", "/").strip()
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def _sorted_unique(paths: Iterable[str]) -> tuple[str, ...]:
    return tuple(sorted({normalize_repo_path(path) for path in paths if normalize_repo_path(path)}, key=str.casefold))


def _git_output(repo_root: Path, args: Sequence[str]) -> tuple[str, ...]:
    completed = subprocess.run(
        # Force the portable quoted form; `_decode_git_path` converts Git's
        # UTF-8 octal escapes after the subprocess boundary.
        ["git", "-c", "core.quotepath=true", *args],
        cwd=repo_root,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return tuple(
        decoded
        for line in completed.stdout.splitlines()
        if line.strip()
        for decoded in (_decode_git_path(line),)
        if decoded
    )


def _decode_git_path(value: str) -> str:
    """Decode Git's quoted C-style path form without trusting local config."""
    text = str(value)
    if len(text) < 2 or text[0] != '"' or text[-1] != '"':
        return text

    body = text[1:-1]
    output = bytearray()
    index = 0
    escapes = {
        "a": b"\a",
        "b": b"\b",
        "f": b"\f",
        "n": b"\n",
        "r": b"\r",
        "t": b"\t",
        "v": b"\v",
        "\\": b"\\",
        '"': b'"',
    }
    while index < len(body):
        char = body[index]
        if char != "\\":
            output.extend(char.encode("utf-8"))
            index += 1
            continue
        index += 1
        if index >= len(body):
            output.extend(b"\\")
            break
        char = body[index]
        if char in "01234567":
            end = index + 1
            while end < len(body) and end < index + 3 and body[end] in "01234567":
                end += 1
            output.append(int(body[index:end], 8))
            index = end
            continue
        escaped = escapes.get(char)
        if escaped is None:
            output.extend(char.encode("utf-8"))
        else:
            output.extend(escaped)
        index += 1
    try:
        return output.decode("utf-8")
    except UnicodeDecodeError:
        return body


def _is_known_runtime_artifact(path: str) -> bool:
    parts = tuple(part.casefold() for part in normalize_repo_path(path).split("/") if part)
    if any(part.startswith(".pytest_tmp") for part in parts):
        return True
    if len(parts) >= 2 and parts[0] == "web" and ".vite" in parts[1:]:
        return True
    return "strategy_library" in parts and "web_cache" in parts
