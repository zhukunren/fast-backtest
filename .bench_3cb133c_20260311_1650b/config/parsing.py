"""
Primitive parsing helpers for app config.
"""
from __future__ import annotations

import os
from pathlib import Path


def parse_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    s = str(value).strip().lower()
    if s in {"1", "true", "yes", "y", "on"}:
        return True
    if s in {"0", "false", "no", "n", "off"}:
        return False
    raise ValueError(f"无法解析为 bool: {value!r} (支持 1/0, true/false, yes/no, on/off)")


def parse_int(value: str | None, default: int) -> int:
    if value is None:
        return default
    s = str(value).strip()
    if s == "":
        raise ValueError("无法解析为 int: 空字符串")
    try:
        return int(s)
    except Exception:
        raise ValueError(f"无法解析为 int: {value!r}") from None


def parse_float(value: str | None, default: float) -> float:
    if value is None:
        return default
    s = str(value).strip()
    if s == "":
        raise ValueError("无法解析为 float: 空字符串")
    try:
        return float(s)
    except Exception:
        raise ValueError(f"无法解析为 float: {value!r}") from None


def pick_env(name: str, fallback: str) -> str:
    if name in os.environ:
        return os.environ.get(name, "")
    return fallback


def resolve_path(base: Path, raw: str) -> Path:
    p = Path(str(raw).strip())
    if not str(p):
        return base
    if p.is_absolute():
        return p
    return (base / p).resolve()
