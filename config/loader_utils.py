"""
Shared helpers for config section loaders.
"""

from __future__ import annotations

import configparser

from .parsing import parse_bool, parse_float, parse_int, pick_env


def _apply_bounds(value, *, minimum=None, maximum=None):
    if minimum is not None:
        value = max(value, minimum)
    if maximum is not None:
        value = min(value, maximum)
    return value


def pick_raw(
    parser: configparser.ConfigParser, section: str, option: str, *, env: str | None = None, fallback: str
) -> str:
    raw = parser.get(section, option, fallback=fallback)
    return pick_env(env, raw) if env else raw


def pick_text(
    parser: configparser.ConfigParser,
    section: str,
    option: str,
    *,
    env: str | None = None,
    fallback: str = "",
    default: str | None = None,
    lower: bool = False,
) -> str:
    value = str(pick_raw(parser, section, option, env=env, fallback=fallback)).strip()
    if lower:
        value = value.lower()
    if default is not None and not value:
        return default
    return value


def split_csv_items(raw: str | None) -> tuple[str, ...]:
    return tuple(item for item in (str(part).strip() for part in str(raw or "").split(",")) if item)


def pick_bool(
    parser: configparser.ConfigParser,
    section: str,
    option: str,
    *,
    env: str | None = None,
    fallback: str | None = None,
    default: bool,
) -> bool:
    raw = pick_raw(parser, section, option, env=env, fallback=str(default) if fallback is None else fallback)
    return parse_bool(raw, default)


def pick_int(
    parser: configparser.ConfigParser,
    section: str,
    option: str,
    *,
    env: str | None = None,
    fallback: str | None = None,
    default: int,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    raw = pick_raw(parser, section, option, env=env, fallback=str(default) if fallback is None else fallback)
    value = parse_int(raw, default)
    return int(_apply_bounds(value, minimum=minimum, maximum=maximum))


def pick_float(
    parser: configparser.ConfigParser,
    section: str,
    option: str,
    *,
    env: str | None = None,
    fallback: str | None = None,
    default: float,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    raw = pick_raw(parser, section, option, env=env, fallback=str(default) if fallback is None else fallback)
    value = parse_float(raw, default)
    return float(_apply_bounds(value, minimum=minimum, maximum=maximum))


__all__ = ["pick_bool", "pick_float", "pick_int", "pick_raw", "pick_text", "split_csv_items"]
