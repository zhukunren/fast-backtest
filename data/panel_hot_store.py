"""Public facade for immutable, memory-mappable stock-major panel snapshots."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from core.exceptions import DataSourceError, DataValidationError
from core.invariants import PANEL_SORTED_ATTR

from .panel_hot_store_build import PanelHotStoreBuildMixin
from .panel_hot_store_mapping import PanelHotStoreMappingMixin
from .panel_hot_store_support import (
    HOT_PANEL_PROTOCOL_VERSION,
    PanelHotLease,
    PanelHotSnapshot,
    PanelHotStoreError,
    _manifest_path_for_panel,
    _panel_to_frame,
    _requested_columns,
)
from .price_adjustment import adjustment_read_columns, apply_price_adjustment, price_adjustment_mode


class PanelHotStore(PanelHotStoreBuildMixin, PanelHotStoreMappingMixin):
    """Build and lease immutable hot views under one managed root."""

    def _read_cold_frame(self, *args: Any, **kwargs: Any) -> pd.DataFrame:
        """Resolve the facade reader at call time for diagnostic test seams."""

        return _read_cold_frame(*args, **kwargs)


def _read_cold_frame(
    panel_path: Path,
    *,
    cfg: Any,
    stock_codes: list[str],
    start_date: str | None,
    end_date: str | None,
    columns: list[str],
) -> pd.DataFrame:
    """Read and normalize the authoritative Parquet source exactly once."""

    from data.catalog_paths import validate_sidecar_bundle
    from data.panel_contract import PANEL_CONTRACT, PARQUET_FILTERED_ATTR
    from data.parquet_panel_reader import (
        _read_parquet_with_pandas,
        _read_parquet_with_pyarrow_dataset,
        panel_incomplete_ohlcv_policy_from_env,
    )

    if cfg is not None:
        validate_sidecar_bundle(cfg=cfg)
    manifest = PANEL_CONTRACT.load_manifest(panel_path)
    if manifest is None:
        raise DataSourceError(f"Parquet panel 缺少 manifest: {_manifest_path_for_panel(panel_path)}")
    PANEL_CONTRACT.validate_manifest(panel_path, start_date=start_date, end_date=end_date, required_columns=columns)
    try:
        raw = _read_parquet_with_pyarrow_dataset(
            panel_path=panel_path, columns=columns, stock_codes=stock_codes, start_date=start_date, end_date=end_date
        )
    except ImportError as exc:
        raise DataSourceError(f"读取 Parquet panel 需要 pyarrow 或 fastparquet: {exc}") from exc
    except DataValidationError:
        raise
    except Exception:
        raw = _read_parquet_with_pandas(panel_path=panel_path, columns=columns)
    if raw.empty:
        return pd.DataFrame(columns=columns)
    panel = PANEL_CONTRACT.normalize_frame(
        raw, copy_frame=False, incomplete_ohlcv_policy=panel_incomplete_ohlcv_policy_from_env(cfg=cfg)
    )
    if not bool(raw.attrs.get(PARQUET_FILTERED_ATTR, False)):
        panel = PANEL_CONTRACT.filter_frame(panel, stock_codes=stock_codes, start_date=start_date, end_date=end_date)
    panel = panel.reset_index(drop=True)
    panel.attrs[PANEL_SORTED_ATTR] = True
    return apply_price_adjustment(panel, cfg=cfg, copy_frame=False)


def build_panel_hot_snapshot(
    panel_path: str | Path,
    root: str | Path,
    *,
    cfg: Any = None,
    stock_codes: Any = None,
    start_date: str | None = None,
    end_date: str | None = None,
    columns: Any = None,
    window_key: Any = None,
    universe_key: Any = None,
    pit_identity: Any = None,
    sidecar_identity: Any = None,
    panel_frame: pd.DataFrame | None = None,
) -> PanelHotSnapshot:
    return PanelHotStore(root).build(
        panel_path,
        cfg=cfg,
        stock_codes=stock_codes,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
        window_key=window_key,
        universe_key=universe_key,
        pit_identity=pit_identity,
        sidecar_identity=sidecar_identity,
        panel_frame=panel_frame,
    )


def read_price_panel_from_hot(
    stock_codes: Any,
    *,
    root: str | Path,
    path: str | Path,
    cfg: Any,
    start_date: str | None = None,
    end_date: str | None = None,
    columns: Any = None,
    window_key: Any = None,
    universe_key: Any = None,
    pit_identity: Any = None,
    sidecar_identity: Any = None,
) -> pd.DataFrame:
    requested = adjustment_read_columns(_requested_columns(columns), cfg=cfg)
    store = PanelHotStore(root)
    lease = store.open(
        path,
        cfg=cfg,
        stock_codes=stock_codes,
        start_date=start_date,
        end_date=end_date,
        columns=requested,
        window_key=window_key,
        universe_key=universe_key,
        pit_identity=pit_identity,
        sidecar_identity=sidecar_identity,
    )
    try:
        frame = _panel_to_frame(lease.panel, requested)
        if price_adjustment_mode(cfg) != "none":
            frame.attrs["price_adjustment"] = price_adjustment_mode(cfg)
        return frame
    finally:
        lease.close()
        store.close()


__all__ = [
    "HOT_PANEL_PROTOCOL_VERSION",
    "PanelHotLease",
    "PanelHotSnapshot",
    "PanelHotStore",
    "PanelHotStoreError",
    "build_panel_hot_snapshot",
    "read_price_panel_from_hot",
]
