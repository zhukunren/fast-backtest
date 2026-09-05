"""Resolve local stock metadata and trading-calendar sidecars."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Callable

from core.exceptions import ConfigurationError, DataValidationError


ConfigLoader = Callable[[], object]
STOCK_BASIC_FILENAME = "stock_basic.csv"
TRADE_CALENDAR_FILENAME = "trade_calendar.csv"


def _fixture_data_dir() -> Path | None:
    raw = os.environ.get("LOCAL_DATA_DIR") or os.environ.get("SAMPLE_DATA_DIR")
    return Path(raw).expanduser().resolve() if raw else None


def _resolve_cfg(*, cfg, config_loader: ConfigLoader | None):
    if cfg is not None:
        return cfg
    if config_loader is not None:
        return config_loader()
    raise ConfigurationError(
        "无法定位本地数据目录：请显式传入 cfg，或设置 LOCAL_DATA_DIR/SAMPLE_DATA_DIR。"
    )


def _resolve_panel_path(*, cfg, config_loader: ConfigLoader | None) -> Path:
    resolved_cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    panel = getattr(resolved_cfg, "panel", None)
    raw_panel_path = str(getattr(panel, "path", "") or "data/panel_cache/stock_daily.parquet").strip()
    panel_path = Path(raw_panel_path).expanduser()
    if not panel_path.is_absolute():
        paths = getattr(resolved_cfg, "paths", None)
        repo_root = getattr(paths, "repo_root", None) or getattr(resolved_cfg, "repo_root", None)
        panel_path = Path(repo_root or Path.cwd()) / panel_path
    return panel_path.resolve()


def _resolve_panel_parent(*, cfg, config_loader: ConfigLoader | None) -> Path:
    resolved = _resolve_panel_path(cfg=cfg, config_loader=config_loader)
    # ``data.market_panel`` accepts both a single parquet file and a parquet
    # dataset directory. Sidecars belong beside the dataset in either form:
    # a file uses its parent, while a directory uses itself.
    if resolved.exists() and resolved.is_dir():
        return resolved
    if resolved.exists() and resolved.is_file():
        return resolved.parent
    if resolved.suffix.casefold() == ".parquet":
        return resolved.parent
    # A non-existent path without a suffix is conventionally a dataset
    # directory (for example ``stock_daily``), so keep it as the sidecar root.
    if not resolved.suffix:
        return resolved
    return resolved.parent


def _panel_manifest_path(panel_path: Path) -> Path:
    if panel_path.suffix.casefold() == ".parquet":
        return panel_path.with_suffix(".manifest.json")
    return panel_path.with_name(f"{panel_path.name}.manifest.json")


def _bundle_root(panel_path: Path) -> Path:
    if panel_path.exists() and panel_path.is_dir():
        return panel_path
    if panel_path.suffix.casefold() == ".parquet":
        return panel_path.parent
    return panel_path


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_panel_manifest(manifest_path: Path) -> dict[str, object]:
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise DataValidationError(
            f"Parquet panel manifest 无法读取: {manifest_path}; {exc}"
        ) from exc
    if not isinstance(payload, dict):
        raise DataValidationError(f"Parquet panel manifest 格式无效: {manifest_path}")
    return payload


def _validate_sidecar_record(
    *,
    name: str,
    expected_name: str,
    path: Path,
    record: object,
) -> None:
    if not isinstance(record, dict):
        raise DataValidationError(f"Parquet panel manifest 缺少 sidecar: {name}")
    declared_file = str(record.get("file") or "").replace("\\", "/")
    if declared_file != expected_name:
        raise DataValidationError(
            f"Parquet panel manifest sidecar 文件名无效: {name}={declared_file!r}"
        )
    declared_hash = str(record.get("file_sha256") or "").strip().casefold()
    if len(declared_hash) != 64:
        raise DataValidationError(f"Parquet panel manifest 缺少 sidecar hash: {name}")
    if not path.is_file():
        raise DataValidationError(f"Parquet panel sidecar 不存在: {path}")
    actual_hash = _sha256_file(path)
    if actual_hash != declared_hash:
        raise DataValidationError(
            f"Parquet panel sidecar hash 不匹配: {name} "
            f"declared={declared_hash} actual={actual_hash}"
        )


def _validate_manifest_sidecars(
    *,
    panel_path: Path,
    manifest_path: Path,
    payload: dict[str, object],
    cfg,
    config_loader: ConfigLoader | None,
) -> None:
    records = payload.get("sidecars")
    schema_version = int(payload.get("schema_version") or 0)
    if records is None:
        if schema_version >= 3:
            raise DataValidationError(f"Parquet panel manifest 缺少 sidecars: {manifest_path}")
        return
    if not isinstance(records, dict):
        raise DataValidationError(f"Parquet panel manifest sidecars 格式无效: {manifest_path}")

    expected = {
        "stock_basic": resolve_stock_basic_path(cfg=cfg, config_loader=config_loader),
        "trade_calendar": resolve_trade_calendar_path(cfg=cfg, config_loader=config_loader),
    }
    bundle_root = _bundle_root(panel_path).resolve()
    expected_default = {
        "stock_basic": (bundle_root / STOCK_BASIC_FILENAME).resolve(),
        "trade_calendar": (bundle_root / TRADE_CALENDAR_FILENAME).resolve(),
    }
    for name, expected_name in (
        ("stock_basic", STOCK_BASIC_FILENAME),
        ("trade_calendar", TRADE_CALENDAR_FILENAME),
    ):
        path = expected[name].resolve()
        if path != expected_default[name]:
            continue
        _validate_sidecar_record(
            name=name,
            expected_name=expected_name,
            path=path,
            record=records.get(name),
        )


def validate_sidecar_bundle(*, cfg=None, config_loader: ConfigLoader | None = None) -> None:
    """Fail closed when a built panel's catalog sidecars are inconsistent.

    Hand-built fixtures without a panel manifest remain supported. A schema-v3
    manifest, however, must declare both sidecars and their content hashes.
    Explicit sidecar path overrides are intentionally outside the bundle hash.
    """
    if cfg is None and config_loader is None and _fixture_data_dir() is not None:
        return
    try:
        panel_path = _resolve_panel_path(cfg=cfg, config_loader=config_loader)
    except ConfigurationError:
        return

    manifest_path = _panel_manifest_path(panel_path)
    if not manifest_path.is_file():
        return
    payload = _read_panel_manifest(manifest_path)
    _validate_manifest_sidecars(
        panel_path=panel_path,
        manifest_path=manifest_path,
        payload=payload,
        cfg=cfg,
        config_loader=config_loader,
    )


def _resolve_catalog_path(
    filename: str,
    *,
    explicit_env: str,
    cfg=None,
    config_loader: ConfigLoader | None = None,
) -> Path:
    fixture_dir = _fixture_data_dir()
    if fixture_dir is not None:
        return fixture_dir / filename

    explicit = str(os.environ.get(explicit_env) or "").strip()
    if explicit:
        return Path(explicit).expanduser().resolve()

    return _resolve_panel_parent(cfg=cfg, config_loader=config_loader) / filename


def resolve_stock_basic_path(*, cfg=None, config_loader: ConfigLoader | None = None) -> Path:
    return _resolve_catalog_path(
        STOCK_BASIC_FILENAME,
        explicit_env="STOCK_BASIC_PATH",
        cfg=cfg,
        config_loader=config_loader,
    )


def resolve_trade_calendar_path(*, cfg=None, config_loader: ConfigLoader | None = None) -> Path:
    return _resolve_catalog_path(
        TRADE_CALENDAR_FILENAME,
        explicit_env="TRADE_CALENDAR_PATH",
        cfg=cfg,
        config_loader=config_loader,
    )


def prepared_bundle_guidance() -> str:
    return (
        "请获取包含 panel、stock_basic.csv 和 trade_calendar.csv 的完整数据包，"
        "或在已配置 TuShare token 的维护环境运行 python tools/build_panel_parquet.py。"
    )


__all__ = [
    "STOCK_BASIC_FILENAME",
    "TRADE_CALENDAR_FILENAME",
    "prepared_bundle_guidance",
    "resolve_stock_basic_path",
    "resolve_trade_calendar_path",
    "validate_sidecar_bundle",
]
