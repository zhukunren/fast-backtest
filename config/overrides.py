from __future__ import annotations

from dataclasses import is_dataclass, replace
from pathlib import Path
from typing import Any, Mapping

from .loader_utils import split_csv_items
from .models import AppConfig


def _parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _coerce_override_value(
    cfg: AppConfig,
    *,
    section_name: str,
    field_name: str,
    current: Any,
    value: Any,
) -> Any:
    if value is None:
        return None
    if isinstance(current, bool):
        return _parse_bool(value)
    if isinstance(current, int) and not isinstance(current, bool):
        return int(value)
    if isinstance(current, float):
        return float(value)
    if isinstance(current, Path):
        return _coerce_path_override_value(cfg, field_name=field_name, value=value)
    if isinstance(current, tuple):
        return _coerce_tuple_override_value(value)
    if isinstance(current, str):
        return str(value)
    return value


def _coerce_path_override_value(cfg: AppConfig, *, field_name: str, value: Any) -> Path:
    path = value if isinstance(value, Path) else Path(str(value)).expanduser()
    if path.is_absolute():
        return path
    base_dir = cfg.paths.repo_root if field_name == "repo_root" else cfg.paths.data_root
    return (base_dir / path).resolve()


def _coerce_tuple_override_value(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return split_csv_items(value)
    return tuple(str(item).strip() for item in value if str(item).strip())


def _group_override_updates(cfg: AppConfig, overrides: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for dotted_key, raw_value in overrides.items():
        key = str(dotted_key or "").strip()
        if "." not in key:
            raise KeyError(f"invalid config override key: {dotted_key!r}")
        section_name, field_name = key.split(".", 1)
        section = getattr(cfg, section_name, None)
        if not is_dataclass(section):
            raise KeyError(f"unknown config section: {section_name!r}")
        if not hasattr(section, field_name):
            raise KeyError(f"unknown config field: {key!r}")
        current = getattr(section, field_name)
        grouped.setdefault(section_name, {})[field_name] = _coerce_override_value(
            cfg,
            section_name=section_name,
            field_name=field_name,
            current=current,
            value=raw_value,
        )
    return grouped


def apply_config_overrides(cfg: AppConfig, overrides: Mapping[str, Any] | None = None) -> AppConfig:
    if not overrides:
        return cfg

    result = cfg
    for section_name, updates in _group_override_updates(cfg, overrides).items():
        section = getattr(result, section_name)
        result = replace(result, **{section_name: replace(section, **updates)})
    return result


__all__ = ["apply_config_overrides"]
