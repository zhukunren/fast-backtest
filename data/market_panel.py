"""Parquet-backed price panel reader used by the runtime."""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pandas as pd

from core.exceptions import ConfigurationError, DataSourceError, DataValidationError

from .catalog_paths import validate_sidecar_bundle
from .panel_contract import BASE_PANEL_COLUMNS as _BASE_PANEL_COLUMNS
from .panel_contract import PANEL_CONTRACT, PanelPreloadResult
from .panel_contract import PARQUET_FILTERED_ATTR as _PARQUET_FILTERED_ATTR
from .parquet_panel_reader import (
    _read_parquet_with_pandas,
    _read_parquet_with_pyarrow_dataset,
    panel_incomplete_ohlcv_policy_from_env,
)
from .price_adjustment import adjustment_read_columns, apply_price_adjustment
from .trade_calendar import _parse_date_yyyymmdd_or_iso

ConfigLoader = Callable[[], object]

DEFAULT_PANEL_PARQUET_PATH = "data/panel_cache/stock_daily.parquet"
PANEL_SOURCE_PARQUET = "parquet"
PANEL_SOURCE_HOT = "hot"


@dataclass(frozen=True, slots=True)
class PanelSourceMetadata:
    """Public provenance fields from the manifest used to read a panel."""

    price_adjustment: str
    max_trade_date: str
    manifest_sha256: str

    @classmethod
    def from_manifest(cls, manifest: dict[str, object]) -> "PanelSourceMetadata":
        return cls(
            str(manifest.get("price_adjustment") or "unknown"),
            str(manifest.get("max_trade_date") or ""),
            str(manifest.get("canonical_manifest_sha256") or ""),
        )


def _cfg_panel(cfg=None):
    return getattr(cfg, "panel", None) if cfg is not None else None


def panel_source_from_env(cfg=None) -> str:
    panel = _cfg_panel(cfg)
    if panel is not None and hasattr(panel, "source"):
        raw = str(getattr(panel, "source", "") or "").strip().lower()
    else:
        raw = str(os.environ.get("PRICE_PANEL_SOURCE") or "parquet").strip().lower()
    if not raw:
        raw = PANEL_SOURCE_PARQUET
    if raw not in {PANEL_SOURCE_PARQUET, PANEL_SOURCE_HOT}:
        raise DataValidationError("PRICE_PANEL_SOURCE only supports parquet or hot")
    return raw


def panel_path_from_env(default: str = DEFAULT_PANEL_PARQUET_PATH, cfg=None) -> str:
    panel = _cfg_panel(cfg)
    if panel is not None and hasattr(panel, "path"):
        return str(getattr(panel, "path", "") or default).strip() or default
    return str(os.environ.get("PRICE_PANEL_PATH") or default).strip() or default


def _resolve_cfg(*, cfg, config_loader: ConfigLoader | None = None):
    if cfg is not None:
        return cfg
    if config_loader is not None:
        return config_loader()
    raise ConfigurationError("data.market_panel 需要显式传入 cfg。")


def resolve_panel_path(raw_path: str | os.PathLike[str] | None, *, cfg) -> Path:
    """Resolve an explicit or configured panel path, including a snapshot's current version."""
    raw = str(raw_path or panel_path_from_env(cfg=cfg)).strip()
    path = Path(raw)
    if not path.is_absolute():
        repo_root = getattr(cfg, "repo_root", None)
        if repo_root is None:
            paths = getattr(cfg, "paths", None)
            repo_root = getattr(paths, "repo_root", None)
        base = Path(repo_root) if repo_root is not None else Path.cwd()
        path = base / path
    resolved = path.resolve()
    if resolved.is_dir() and (resolved / "current.json").is_file():
        from core.panel.snapshot import resolve_panel_snapshot

        return resolve_panel_snapshot(resolved).panel_path
    return resolved


def latest_panel_trade_date(*, cfg, path: str | os.PathLike[str] | None = None) -> str:
    """Return the panel manifest's inclusive maximum trade date."""
    panel_source_from_env(cfg)
    panel_path = resolve_panel_path(path, cfg=cfg)
    validate_sidecar_bundle(cfg=cfg)
    manifest = PANEL_CONTRACT.load_manifest(panel_path)
    if manifest is None:
        raise DataValidationError(f"Parquet panel 缺少 manifest: {PANEL_CONTRACT.manifest_path(panel_path)}")

    PANEL_CONTRACT.validate_manifest(
        panel_path, start_date=None, end_date=None, required_columns=list(_BASE_PANEL_COLUMNS), manifest=manifest
    )
    max_ts = _parse_date_yyyymmdd_or_iso(manifest.get("max_trade_date"))
    if max_ts is None:
        raise DataValidationError(
            f"Parquet panel manifest 缺少有效 max_trade_date: {PANEL_CONTRACT.manifest_path(panel_path)}"
        )
    return max_ts.strftime("%Y%m%d")


def read_published_panel_metadata(*, cfg) -> PanelSourceMetadata | None:
    """Read local publication metadata for polling, without opening price rows."""
    path = resolve_panel_path(None, cfg=cfg)
    if not path.is_file():
        return None
    manifest = PANEL_CONTRACT.load_manifest(path)
    return PanelSourceMetadata.from_manifest(manifest) if manifest is not None else None


def read_stock_price_history(symbol: str, start: str, end: str, *, cfg) -> tuple[pd.DataFrame, PanelSourceMetadata]:
    """Read one OHLCV window and the provenance used for that same read."""
    prices, manifest = _read_parquet_window(
        [symbol],
        start_date=start.replace("-", ""),
        end_date=end.replace("-", ""),
        columns=("stock_code", "trade_date", "open", "high", "low", "close", "volume"),
        cfg=cfg,
    )
    return prices, PanelSourceMetadata.from_manifest(manifest)


def read_price_panel_from_parquet(
    stock_codes: Iterable[str],
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Iterable[str] | None = None,
    path: str | os.PathLike[str] | None = None,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    frame, _ = _read_parquet_window(
        stock_codes,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
        path=path,
        cfg=cfg,
        config_loader=config_loader,
    )
    return frame


def _read_parquet_window(
    stock_codes: Iterable[str],
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Iterable[str] | None = None,
    path: str | os.PathLike[str] | None = None,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> tuple[pd.DataFrame, dict[str, object]]:
    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    codes = PANEL_CONTRACT.clean_stock_codes(stock_codes)
    if not codes:
        return pd.DataFrame(columns=list(_BASE_PANEL_COLUMNS)), {}

    panel_path = resolve_panel_path(path, cfg=cfg)
    if not panel_path.exists():
        raise DataSourceError(f"Parquet panel 路径不存在: {panel_path}")

    validate_sidecar_bundle(cfg=cfg)
    manifest = PANEL_CONTRACT.load_manifest(panel_path)
    if manifest is None:
        raise DataValidationError(f"Parquet panel 缺少 manifest: {PANEL_CONTRACT.manifest_path(panel_path)}")
    requested = adjustment_read_columns(
        PANEL_CONTRACT.execution_read_columns(columns, cfg=cfg, available=manifest.get("columns", ())), cfg=cfg
    )
    PANEL_CONTRACT.validate_manifest(
        panel_path, start_date=start_date, end_date=end_date, required_columns=requested, manifest=manifest
    )
    try:
        raw = _read_parquet_with_pyarrow_dataset(
            panel_path=panel_path, columns=requested, stock_codes=codes, start_date=start_date, end_date=end_date
        )
    except ImportError as exc:
        raise DataSourceError(f"读取 Parquet panel 需要 pyarrow 或 fastparquet: {exc}") from exc
    except DataValidationError:
        raise
    except Exception:
        try:
            raw = _read_parquet_with_pandas(panel_path=panel_path, columns=requested)
        except ImportError as import_exc:
            raise DataSourceError(f"读取 Parquet panel 需要 pyarrow 或 fastparquet: {import_exc}") from import_exc
        except DataValidationError:
            raise
        except Exception as fallback_exc:
            raise DataSourceError(f"读取 Parquet panel 失败: {panel_path}; {fallback_exc}") from fallback_exc

    if raw.empty:
        return pd.DataFrame(columns=list(_BASE_PANEL_COLUMNS)), manifest
    panel = PANEL_CONTRACT.normalize_frame(
        raw, copy_frame=False, incomplete_ohlcv_policy=panel_incomplete_ohlcv_policy_from_env(cfg=cfg)
    )
    filtered = (
        panel
        if bool(raw.attrs.get(_PARQUET_FILTERED_ATTR, False))
        else PANEL_CONTRACT.filter_frame(panel, stock_codes=codes, start_date=start_date, end_date=end_date)
    )
    if filtered is not panel or not isinstance(filtered.index, pd.RangeIndex):
        filtered = filtered.reset_index(drop=True)
    return apply_price_adjustment(filtered, cfg=cfg, copy_frame=False), manifest


def read_price_panel_from_hot(
    stock_codes: Iterable[str],
    *,
    root: str | os.PathLike[str],
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Iterable[str] | None = None,
    path: str | os.PathLike[str] | None = None,
    cfg,
    window_key: object | None = None,
    universe_key: object | None = None,
    pit_identity: object | None = None,
    sidecar_identity: object | None = None,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    """Read an immutable mmap view, building it from Parquet on a cold miss."""

    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    source_path = resolve_panel_path(path, cfg=cfg)
    from .panel_hot_store import read_price_panel_from_hot as _read_hot

    return _read_hot(
        stock_codes,
        root=root,
        path=source_path,
        cfg=cfg,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
        window_key=window_key,
        universe_key=universe_key,
        pit_identity=pit_identity,
        sidecar_identity=sidecar_identity,
    )


def read_price_panel(
    stock_codes: Iterable[str],
    *,
    source: str | None = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Iterable[str] | None = None,
    path: str | os.PathLike[str] | None = None,
    hot_root: str | os.PathLike[str] | None = None,
    window_key: object | None = None,
    universe_key: object | None = None,
    pit_identity: object | None = None,
    sidecar_identity: object | None = None,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    panel_source = panel_source_from_env(cfg) if source is None else str(source).strip().lower()
    if panel_source == PANEL_SOURCE_HOT:
        if not str(hot_root or "").strip():
            raise ConfigurationError("hot panel source requires hot_root")
        return read_price_panel_from_hot(
            stock_codes,
            root=hot_root,
            start_date=start_date,
            end_date=end_date,
            columns=columns,
            path=path,
            cfg=cfg,
            window_key=window_key,
            universe_key=universe_key,
            pit_identity=pit_identity,
            sidecar_identity=sidecar_identity,
            config_loader=config_loader,
        )
    if panel_source != PANEL_SOURCE_PARQUET:
        raise DataValidationError("panel source only supports parquet or hot")
    return read_price_panel_from_parquet(
        stock_codes, start_date=start_date, end_date=end_date, columns=columns, path=path, cfg=cfg
    )


def split_panel_by_stock(panel: pd.DataFrame, *, assume_normalized: bool = False) -> dict[str, pd.DataFrame]:
    if panel is None or panel.empty:
        return {}
    if "stock_code" not in panel.columns or "trade_date" not in panel.columns:
        raise DataValidationError("split_panel_by_stock 需要 stock_code/trade_date 列")

    out: dict[str, pd.DataFrame] = {}
    work = panel if assume_normalized else PANEL_CONTRACT.normalize_frame(panel)
    for code, grp in work.groupby("stock_code", sort=False):
        code_text = str(code).strip().upper()
        if not code_text:
            continue
        out[code_text] = grp.reset_index(drop=True)
    return out


def preload_panel_ohlcv_result(
    stock_codes: Iterable[str],
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Iterable[str] | None = None,
    split_frames: bool = True,
    source: str | None = None,
    hot_root: str | os.PathLike[str] | None = None,
    window_key: object | None = None,
    universe_key: object | None = None,
    pit_identity: object | None = None,
    sidecar_identity: object | None = None,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> PanelPreloadResult:
    timings: dict[str, float] = {}
    started = time.perf_counter()
    panel = read_price_panel(
        stock_codes,
        source=source,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
        hot_root=hot_root,
        window_key=window_key,
        universe_key=universe_key,
        pit_identity=pit_identity,
        sidecar_identity=sidecar_identity,
        cfg=cfg,
        config_loader=config_loader,
    )
    timings["panel_read_price_panel"] = time.perf_counter() - started

    frames: dict[str, pd.DataFrame]
    if split_frames:
        started = time.perf_counter()
        frames = split_panel_by_stock(panel, assume_normalized=True)
        timings["panel_split_by_stock"] = time.perf_counter() - started
    else:
        frames = {}
        timings["panel_split_by_stock"] = 0.0

    return PanelPreloadResult(panel=panel, frames_by_stock=frames, stage_timings_sec=timings)


def preload_panel_ohlcv_frames(
    stock_codes: Iterable[str],
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Iterable[str] | None = None,
    source: str | None = None,
    hot_root: str | os.PathLike[str] | None = None,
    window_key: object | None = None,
    universe_key: object | None = None,
    pit_identity: object | None = None,
    sidecar_identity: object | None = None,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> dict[str, pd.DataFrame]:
    return preload_panel_ohlcv_result(
        stock_codes,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
        source=source,
        hot_root=hot_root,
        window_key=window_key,
        universe_key=universe_key,
        pit_identity=pit_identity,
        sidecar_identity=sidecar_identity,
        split_frames=True,
        cfg=cfg,
        config_loader=config_loader,
    ).frames_by_stock


__all__ = [
    "DEFAULT_PANEL_PARQUET_PATH",
    "PANEL_SOURCE_PARQUET",
    "PANEL_SOURCE_HOT",
    "PanelPreloadResult",
    "PanelSourceMetadata",
    "latest_panel_trade_date",
    "panel_path_from_env",
    "panel_source_from_env",
    "preload_panel_ohlcv_frames",
    "preload_panel_ohlcv_result",
    "read_price_panel",
    "read_price_panel_from_parquet",
    "read_published_panel_metadata",
    "read_stock_price_history",
    "read_price_panel_from_hot",
    "resolve_panel_path",
    "split_panel_by_stock",
]
