"""Public facade for immutable, memory-mappable stock-major panel snapshots."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from core.exceptions import DataSourceError, DataValidationError
from core.frames.invariants import PANEL_SORTED_ATTR
from core.panel.snapshot_paths import panel_manifest_path
from core.panel_native import PricePanel

from .panel_hot_store_build import PanelHotStoreBuildMixin
from .panel_hot_store_mapping import PanelHotStoreMappingMixin
from .panel_hot_store_support import (
    HOT_PANEL_PROTOCOL_VERSION,
    PanelHotLease,
    PanelHotSnapshot,
    PanelHotStoreError,
    _as_storage_array,
    _panel_to_frame,
    _requested_columns,
)
from .price_adjustment import (
    adjust_price_columns,
    adjustment_read_columns,
    apply_price_adjustment,
    price_adjustment_mode,
)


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
    from data.panel_contract import PANEL_CONTRACT, PARQUET_FILTERED_ATTR
    from data.parquet_panel_reader import panel_incomplete_ohlcv_policy_from_env

    raw = _read_source_projection(
        panel_path, cfg=cfg, stock_codes=stock_codes, start_date=start_date, end_date=end_date, columns=columns
    )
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


def _read_source_projection(
    panel_path: Path, *, cfg, stock_codes: list[str], start_date: str | None, end_date: str | None, columns: list[str]
) -> pd.DataFrame:
    from data.catalog_paths import validate_sidecar_bundle
    from data.panel_contract import PANEL_CONTRACT
    from data.parquet_panel_reader import _read_parquet_with_pandas, _read_parquet_with_pyarrow_dataset

    if cfg is not None:
        validate_sidecar_bundle(cfg=cfg)
    manifest = PANEL_CONTRACT.load_manifest(panel_path)
    if manifest is None:
        raise DataSourceError(f"Parquet panel 缺少 manifest: {panel_manifest_path(panel_path)}")
    PANEL_CONTRACT.validate_manifest(panel_path, start_date=start_date, end_date=end_date, required_columns=columns)
    try:
        return _read_parquet_with_pyarrow_dataset(
            panel_path=panel_path, columns=columns, stock_codes=stock_codes, start_date=start_date, end_date=end_date
        )
    except ImportError as exc:
        raise DataSourceError(f"读取 Parquet panel 需要 pyarrow 或 fastparquet: {exc}") from exc
    except DataValidationError:
        raise
    except Exception:
        return _read_parquet_with_pandas(panel_path=panel_path, columns=columns)


def read_aligned_hot_columns(
    panel_path: Path,
    panel: PricePanel,
    *,
    cfg,
    stock_codes: list[str],
    start_date: str | None,
    end_date: str | None,
    columns: list[str],
) -> dict[str, np.ndarray]:
    """Read additional source columns and align them to an existing validated price window."""
    from data.panel_contract import PANEL_CONTRACT, PARQUET_FILTERED_ATTR

    keys = ["stock_code", "trade_date"]
    raw = _read_source_projection(
        panel_path,
        cfg=cfg,
        stock_codes=stock_codes,
        start_date=start_date,
        end_date=end_date,
        columns=[*keys, *columns],
    )
    missing = sorted(set(columns) - set(raw), key=str.casefold)
    if missing:
        raise PanelHotStoreError(f"cold panel is missing requested columns: {missing}")
    if not raw.empty:
        PANEL_CONTRACT.normalize_keys(raw)
        if not raw.attrs.get(PARQUET_FILTERED_ATTR, False):
            raw = PANEL_CONTRACT.filter_frame(raw, stock_codes=stock_codes, start_date=start_date, end_date=end_date)
    codes = raw["stock_code"].to_numpy(copy=False)
    dates = raw["trade_date"].to_numpy(dtype="datetime64[ns]", copy=False)
    if not (np.array_equal(codes, panel.stock_code_by_row) and np.array_equal(dates, panel.index.trade_dates)):
        # A canonical window may already have discarded invalid OHLCV rows.
        # Positional reuse is legal only for the exact validated stock/date keys.
        source = pd.MultiIndex.from_arrays((codes, dates))
        target = pd.MultiIndex.from_arrays((panel.stock_code_by_row, panel.index.trade_dates))
        positions = source.get_indexer(target)
        if np.any(positions < 0):
            raise DataValidationError("supplemental panel columns do not match the validated stock/date rows")
        raw = raw.iloc[positions]
    selected = raw.loc[:, columns].copy()
    if len(selected) and price_adjustment_mode(cfg) == "hfq":
        adjust_price_columns(selected, np.asarray(panel.columns["adj_factor"], dtype=np.float64))
    result = {}
    for name in columns:
        values = selected[name].to_numpy(copy=False)
        if name == "stock_name" and values.dtype.hasobject:
            # Keep nullable names lossless in the resident projection; the on-disk text codec maps None to "".
            owner = values.copy()
            owner.setflags(write=False)
            result[name] = owner.view()
            continue
        array = _as_storage_array(name, values)
        # An immutable backing buffer also prevents a strategy from re-enabling
        # writes with numpy.setflags on a view returned by this cache.
        result[name] = np.frombuffer(array.tobytes(), dtype=array.dtype)
    return result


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
