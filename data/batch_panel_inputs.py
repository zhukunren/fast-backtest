"""Explicit, bounded raw-market inputs for serial resident batch workers.

Only Parquet columns and their positional indexes are shared. Author functions,
features, signals and account state never enter this store. The batch owns the
store and must discard each run's result before starting the next run.
"""

from __future__ import annotations

import sys
import time
from collections import OrderedDict
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

import numpy as np
import pandas as pd

from core.caching.price_frame import normalize_price_cache_code
from core.constants import COL_UNIVERSE_ELIGIBLE
from core.exceptions import DataValidationError
from core.panel.storage import has_mapped_storage
from core.panel_native import PricePanel
from core.research_identity import stable_hash
from core.runtime.output_lock import OutputRunLockTimeout, output_run_lock
from data.catalog_paths import resolve_stock_basic_path, resolve_trade_calendar_path
from data.market_panel import resolve_panel_path
from data.panel_contract import PANEL_CONTRACT
from data.panel_hot_store import PanelHotLease, PanelHotStore, read_aligned_hot_columns
from data.panel_hot_store_support import PanelHotStoreError, PanelHotViewLimit, _normalise_pit_identity, _panel_to_frame
from data.price_adjustment import adjustment_read_columns, price_adjustment_mode
from data.universe_utils import annotate_historical_st, historical_non_st_mask, historical_st_columns


def market_input_files(cfg) -> tuple[Path, ...]:
    """Enumerate the actual data bundle once, including partitioned inputs."""
    panel = resolve_panel_path(cfg.panel.path, cfg=cfg)
    paths = [
        PANEL_CONTRACT.manifest_path(panel),
        resolve_stock_basic_path(cfg=cfg),
        resolve_trade_calendar_path(cfg=cfg),
    ]
    if panel.is_dir():
        paths.append(panel)
        paths.extend(sorted(panel.rglob("*"), key=lambda p: str(p).casefold()))
    else:
        paths.append(panel)
    configured = Path(cfg.panel.path)
    if not configured.is_absolute():
        configured = Path(cfg.paths.repo_root) / configured
    if configured.is_dir() and (configured / "current.json").is_file():
        paths.append(configured / "current.json")
    return tuple(sorted({p.resolve() for p in paths}, key=lambda p: str(p).casefold()))


def market_input_stamp(paths: tuple[Path, ...]) -> tuple[tuple[str, int, int, int], ...]:
    try:
        return tuple((str(p), s.st_size, s.st_mtime_ns, s.st_ctime_ns) for p in paths for s in (p.stat(),))
    except OSError as exc:
        raise DataValidationError(f"batch market input is unavailable: {exc}") from exc


def resolve_batch_market_root(default: Path, shared: Path | None, *protected_roots: Path) -> Path:
    if shared is None:
        return default
    root = Path(shared).expanduser().resolve()
    if any(root.is_relative_to(path) or path.is_relative_to(root) for path in protected_roots):
        raise ValueError("shared market cache must be separate from batch inputs and results")
    return root


@dataclass(slots=True)
class _RetainedWindow:
    lease: PanelHotLease
    size: int
    projection: PricePanel
    extra_columns: dict[str, np.ndarray] = field(default_factory=dict)
    daily_st_mask: np.ndarray | None = None
    projection_uses_daily_st: bool = False


def _mapped_mask_copy_bytes(panel: PricePanel) -> int:
    mask = panel.universe_eligible
    return mask.nbytes if mask is not None and has_mapped_storage(mask) else 0


def _supplemental_column_bytes(array: np.ndarray) -> int:
    if not array.dtype.hasobject:
        return array.nbytes
    # The lossless historical-name projection contains nullable strings. Arrow may
    # share one Python string across many rows; charge each actual allocation once.
    objects = {id(value): value for value in array}
    return array.nbytes + sum(sys.getsizeof(value) for value in objects.values())


class BatchPanelInputs:
    """Run-scoped borrowed market arrays with a bounded set of retained leases."""

    def __init__(
        self,
        root: Path,
        *,
        cfg,
        max_bytes: int = 512 * 1024**2,
        max_views: int = 4,
        max_disk_views: int = 16,
        before_retention_change: Callable[[], None] | None = None,
        build_missing: bool = True,
        cache_projected_views: bool = False,
        store: PanelHotStore | None = None,
    ):
        if max_bytes < 1 or max_views < 1 or max_disk_views < 1:
            raise ValueError("batch panel limits must be positive")
        if store is not None and store.root != root.resolve():
            raise ValueError("batch cache store must use the requested root")
        self.store = store if store is not None else PanelHotStore(root)
        self.panel_path = resolve_panel_path(cfg.panel.path, cfg=cfg)
        self._source_columns = (PANEL_CONTRACT.load_manifest(self.panel_path) or {}).get("columns", ())
        self.files = market_input_files(cfg)
        self.stamp = market_input_stamp(self.files)
        self.input_stamp_hash = stable_hash(self.stamp)
        self.max_bytes = int(max_bytes)
        self.max_views = int(max_views)
        self.max_disk_views = int(max_disk_views)
        self.build_missing = bool(build_missing)
        self.cache_projected_views = bool(cache_projected_views)
        self._before_retention_change = before_retention_change
        self._leases: OrderedDict[str, _RetainedWindow] = OrderedDict()
        self._temporary: list[PanelHotLease] = []
        self._active = False
        self._closed = False
        self._stock_basic = None
        self._cacheable_columns: set[str] | None = None
        self._annotations: dict[int, tuple[str, PricePanel, int]] = {}
        self.hits = 0
        self.misses = 0
        self.uncached_views = 0
        self.annotation_hits = self.annotation_misses = self.annotation_admission_rejections = 0
        self.annotation_bytes = 0
        self.annotation_map_sec = self.annotation_size_sec = self.annotation_panel_sec = 0.0
        self.view_timings = {
            "view_lock_wait_sec": 0.0,
            "view_build_sec": 0.0,
            "view_open_sec": 0.0,
            "lease_hit_sec": 0.0,
            "view_fallback_sec": 0.0,
            "column_read_sec": 0.0,
        }
        self.view_builds = self.view_opens = self.verified_view_opens = 0
        self.column_reads = self.columns_loaded = 0

    def _retained_bytes(self) -> int:
        return sum(window.size for window in self._leases.values())

    def retention_headroom(self, panel: PricePanel) -> int:
        """Budget available to indexes that borrow a retained row space."""
        if not any(window.lease.panel.index is panel.index for window in self._leases.values()):
            return 0
        return max(0, self.max_bytes - self._retained_bytes())

    def check_inputs(self) -> None:
        if self._closed:
            raise RuntimeError("batch panel inputs are closed")
        if market_input_stamp(self.files) != self.stamp:
            raise DataValidationError("batch market inputs changed; start a new batch for the new data version")

    @contextmanager
    def run_scope(self):
        if self._active:
            raise RuntimeError("batch panel inputs require serial run scopes")
        self.check_inputs()
        self._active = True
        try:
            yield self
            self.check_inputs()
        finally:
            self._active = False
            for lease in self._temporary:
                lease.close()
            self._temporary.clear()

    def load(self, *, cfg, stock_codes, start_date, end_date, columns, daily_st=False):
        if not self._active:
            raise RuntimeError("borrowed batch panel inputs require an active run scope")
        self.check_inputs()
        if resolve_panel_path(cfg.panel.path, cfg=cfg) != self.panel_path:
            raise DataValidationError("batch panel source differs from the pinned input bundle")
        stock_codes = sorted(PANEL_CONTRACT.clean_stock_codes(stock_codes), key=str.casefold)
        if daily_st:
            columns = historical_st_columns(columns)
        requested = adjustment_read_columns(
            PANEL_CONTRACT.execution_read_columns(columns, cfg=cfg, available=self._source_columns), cfg=cfg
        )
        if self._cacheable_columns is None:
            import pyarrow as pa
            import pyarrow.dataset as ds

            schema = ds.dataset(str(self.panel_path), format="parquet", partitioning="hive").schema
            self._cacheable_columns = {"stock_code", "trade_date", "volume"}
            self._cacheable_columns.update(
                field.name
                for field in schema
                if pa.types.is_integer(field.type)
                or pa.types.is_floating(field.type)
                or pa.types.is_boolean(field.type)
                or pa.types.is_timestamp(field.type)
                or pa.types.is_date(field.type)
            )
            if "stock_name" in schema.names:
                name_type = schema.field("stock_name").type
                if pa.types.is_dictionary(name_type):
                    name_type = name_type.value_type
                if pa.types.is_string(name_type) or pa.types.is_large_string(name_type):
                    self._cacheable_columns.add("stock_name")
        if set(requested).difference(self._cacheable_columns):
            # The existing hot codec encodes nullable object strings as text.
            # Preserve arbitrary author-visible values/dtypes by using the
            # authoritative reader for those schemas instead of changing nulls.
            return self._read_uncached(cfg, stock_codes, start_date, end_date, requested, daily_st)
        base_columns = adjustment_read_columns(
            PANEL_CONTRACT.execution_read_columns(None, cfg=cfg, available=self._source_columns), cfg=cfg
        )
        if self.cache_projected_views:
            key, window = self._get_window(cfg, stock_codes, start_date, end_date, requested, preserve_text=True)
            if window is not None:
                return self._project_window(key, window, cfg, stock_codes, start_date, end_date, requested, daily_st)
        key, window = self._get_window(cfg, stock_codes, start_date, end_date, base_columns)
        if window is None:
            return self._read_uncached(cfg, stock_codes, start_date, end_date, requested, daily_st)
        return self._project_window(key, window, cfg, stock_codes, start_date, end_date, requested, daily_st)

    def _get_window(self, cfg, stock_codes, start_date, end_date, columns, *, preserve_text=False):
        started = time.perf_counter()
        key = stable_hash(
            {
                "codes": stock_codes,
                "start": start_date,
                "end": end_date,
                "base_columns": columns,
                "preserve_text": preserve_text,
                "incomplete_ohlcv_policy": cfg.panel.incomplete_ohlcv_policy,
                "price_adjustment": price_adjustment_mode(cfg),
                "pit": _normalise_pit_identity(None, cfg),
            }
        )
        window = self._leases.get(key)
        if window is not None:
            self.hits += 1
            self._leases.move_to_end(key)
            self.view_timings["lease_hit_sec"] += time.perf_counter() - started
        else:
            window = self._open_window(
                key, cfg, stock_codes, start_date, end_date, columns, preserve_text=preserve_text
            )
        return key, window

    def _open_window(self, key, cfg, stock_codes, start_date, end_date, columns, *, preserve_text=False):
        self.misses += 1
        # A shared output-root lock also protects the first conversion from
        # simultaneous publishers in different worker processes.
        lease = None
        lock_started = time.perf_counter()
        try:
            with output_run_lock(self.store.root, purpose="batch_market_inputs"):
                opened_at = time.perf_counter()
                self.view_timings["view_lock_wait_sec"] += opened_at - lock_started
                try:
                    lease = self.store.open(
                        self.panel_path,
                        cfg=cfg,
                        stock_codes=stock_codes,
                        start_date=start_date,
                        end_date=end_date,
                        columns=columns,
                        window_key={"incomplete_ohlcv_policy": cfg.panel.incomplete_ohlcv_policy},
                        input_stamp=self.input_stamp_hash,
                        max_disk_views=self.max_disk_views,
                        build=self.build_missing,
                        max_mapped_bytes=self.max_bytes
                        if self.cache_projected_views or not self.build_missing
                        else None,
                        preserve_text=preserve_text,
                    )
                except PanelHotViewLimit:
                    pass
                except PanelHotStoreError:
                    if self.build_missing and not preserve_text:
                        raise
                if lease is not None and lease.built_view:
                    self.store.collect()
        except BaseException as exc:
            if lease is not None:
                lease.close()
            if self.build_missing or not isinstance(exc, (OSError, OutputRunLockTimeout)):
                raise
            return None
        if lease is None:
            return None
        elapsed = time.perf_counter() - opened_at
        if lease.built_view:
            self.view_builds += 1
            self.view_timings["view_build_sec"] += elapsed
        else:
            self.view_opens += 1
            self.verified_view_opens += int(lease.snapshot.content_verified)
            self.view_timings["view_open_sec"] += elapsed
        try:
            self.check_inputs()
        except BaseException:
            lease.close()
            raise
        # RowSpace can outlive a lease. Reserve its detached index once per window,
        # and a detached eligibility mask for each panel the window keeps alive.
        layout_bytes = sum(array.nbytes for array in lease.panel.index.mapped_arrays().values())
        size = lease.snapshot.mapped_size_bytes + layout_bytes + _mapped_mask_copy_bytes(lease.panel)
        window = _RetainedWindow(lease, size, lease.panel)
        if size > self.max_bytes:
            self._temporary.append(lease)
            return window
        if self._before_retention_change is not None:
            self._before_retention_change()
        while self._leases and (len(self._leases) >= self.max_views or self._retained_bytes() + size > self.max_bytes):
            _, old = self._leases.popitem(last=False)
            self._annotations.pop(id(old.projection), None)
            # An earlier load in this run may still be borrowing the mapping.
            self._temporary.append(old.lease)
        self._leases[key] = window
        return window

    def _project_window(self, key, window, cfg, stock_codes, start_date, end_date, requested, daily_st):
        base = window.lease.panel
        ordered = (
            "stock_code",
            "trade_date",
            *(name for name in requested if name not in ("stock_code", "trade_date")),
        )
        projected_names = (*ordered, COL_UNIVERSE_ELIGIBLE) if daily_st else ordered
        if window.projection_uses_daily_st == daily_st and tuple(window.projection.columns) == projected_names:
            return window.projection
        available = {**base.columns, **window.extra_columns}
        missing = [name for name in ordered if name not in available]
        extra = {}
        if missing:
            started = time.perf_counter()
            extra = read_aligned_hot_columns(
                self.panel_path,
                base,
                cfg=cfg,
                stock_codes=stock_codes,
                start_date=start_date,
                end_date=end_date,
                columns=missing,
            )
            self.check_inputs()
            self.view_timings["column_read_sec"] += time.perf_counter() - started
            self.column_reads += 1
            self.columns_loaded += len(extra)
            available.update(extra)
        universe = available.get(COL_UNIVERSE_ELIGIBLE)
        if COL_UNIVERSE_ELIGIBLE in ordered and universe.dtype != np.dtype(bool):
            raise DataValidationError("PIT universe eligibility must use non-null bool dtype")
        extra_bytes = sum(_supplemental_column_bytes(array) for array in extra.values())
        mask = window.daily_st_mask
        if daily_st:
            if mask is None:
                mask = historical_non_st_mask(available["stock_name"])
                extra_bytes += mask.nbytes
            available[COL_UNIVERSE_ELIGIBLE] = mask
        projected = PricePanel(
            index=base.index,
            stock_code_by_row=base.stock_code_by_row,
            columns=MappingProxyType({name: available[name] for name in projected_names}),
        )
        previous = self._annotations.get(id(window.projection))
        released = previous[2] if previous is not None else 0
        if window.projection is not base:
            released += _mapped_mask_copy_bytes(window.projection)
        extra_bytes += _mapped_mask_copy_bytes(projected)
        if self._leases.get(key) is window and self._retained_bytes() + extra_bytes - released <= self.max_bytes:
            if self._before_retention_change is not None:
                self._before_retention_change()
            self._annotations.pop(id(window.projection), None)
            window.size += extra_bytes - released
            window.extra_columns.update(extra)
            window.daily_st_mask = mask
            window.projection_uses_daily_st = daily_st
            window.projection = projected
        return projected

    def _read_uncached(self, cfg, stock_codes, start_date, end_date, columns, daily_st):
        from data.market_panel import read_price_panel

        self.uncached_views += 1
        started = time.perf_counter()
        frame = read_price_panel(stock_codes, cfg=cfg, start_date=start_date, end_date=end_date, columns=columns)
        panel = PricePanel.from_frame(annotate_historical_st(frame) if daily_st else frame)
        self.view_timings["view_fallback_sec"] += time.perf_counter() - started
        return panel

    def stock_basic(self, *, cfg):
        self.check_inputs()
        if self._stock_basic is None:
            from data import get_all_stocks

            self._stock_basic = get_all_stocks(cfg=cfg)
        return self._stock_basic

    def annotate(self, panel, *, cfg, industry_map):
        """Reuse source-catalog annotations; never retain strategy-derived columns."""
        self.check_inputs()
        identity = stable_hash(industry_map)
        cached = self._annotations.get(id(panel))
        if cached is not None and cached[0] == identity:
            self.annotation_hits += 1
            return cached[1]
        self.annotation_misses += 1
        started = time.perf_counter()
        columns = dict(panel.columns)
        codes = pd.Series(panel.index.stock_codes, dtype=object)
        asset_ids = panel.index.stock_id_by_row
        if "stock_name" not in columns:
            catalog = self.stock_basic(cfg=cfg)
            if "stock_name" in catalog.columns:
                names = catalog.assign(stock_code=catalog["stock_code"].map(normalize_price_cache_code))
                lookup = names.drop_duplicates("stock_code").set_index("stock_code")["stock_name"]
                columns["stock_name"] = codes.map(lookup).to_numpy()[asset_ids]
        if industry_map is not None and "industry" not in columns:
            columns["industry"] = codes.map(industry_map).to_numpy()[asset_ids]
        self.annotation_map_sec += time.perf_counter() - started
        started = time.perf_counter()
        annotation_bytes = sum(
            int(pd.Series(columns[name]).memory_usage(deep=True)) for name in set(columns).difference(panel.columns)
        )
        annotation_bytes += _mapped_mask_copy_bytes(panel)
        self.annotation_size_sec += time.perf_counter() - started
        self.annotation_bytes = annotation_bytes
        started = time.perf_counter()
        for name in set(columns).difference(panel.columns):
            columns[name].setflags(write=False)
        result = PricePanel(
            index=panel.index, stock_code_by_row=panel.stock_code_by_row, columns=MappingProxyType(columns)
        )
        self.annotation_panel_sec += time.perf_counter() - started
        # Retain at most one annotation variant per retained raw view. Include
        # object payloads in admission rather than counting only pointer arrays.
        for window in self._leases.values():
            if window.projection is panel:
                previous_bytes = cached[2] if cached is not None else 0
                retained_bytes = self._retained_bytes() - previous_bytes
                if retained_bytes + annotation_bytes <= self.max_bytes:
                    if self._before_retention_change is not None:
                        self._before_retention_change()
                    window.size += annotation_bytes - previous_bytes
                    self._annotations[id(panel)] = (identity, result, annotation_bytes)
                else:
                    self.annotation_admission_rejections += 1
                break
        return result

    @staticmethod
    def frame(panel):
        """Detach only when this strategy needs data alignment or annotations."""
        return _panel_to_frame(panel, list(panel.columns)).copy(deep=True)

    def stats(self) -> dict[str, int | float]:
        return {
            "hits": self.hits,
            "misses": self.misses,
            "views": len(self._leases),
            "mapped_bytes": self._retained_bytes(),
            "uncached_views": self.uncached_views,
            "annotation_hits": self.annotation_hits,
            "annotation_misses": self.annotation_misses,
            "annotation_admission_rejections": self.annotation_admission_rejections,
            "annotation_bytes": self.annotation_bytes,
            "annotation_retained_bytes": sum(item[2] for item in self._annotations.values()),
            "annotation_map_sec": self.annotation_map_sec,
            "annotation_size_sec": self.annotation_size_sec,
            "annotation_panel_sec": self.annotation_panel_sec,
            "view_builds": self.view_builds,
            "view_opens": self.view_opens,
            "verified_view_opens": self.verified_view_opens,
            "column_reads": self.column_reads,
            "columns_loaded": self.columns_loaded,
            **self.view_timings,
        }

    def close(self) -> None:
        if self._active:
            raise RuntimeError("cannot close batch panel inputs during a run")
        if self._before_retention_change is not None:
            self._before_retention_change()
        for window in self._leases.values():
            window.lease.close()
        self._leases.clear()
        self._annotations.clear()
        self._stock_basic = None
        self.store.close()
        self._closed = True
