"""Market-data readers backed by local files, Parquet panels and index feeds."""

from __future__ import annotations

from typing import Callable, Iterable, Optional, TypeVar

import pandas as pd

from core.exceptions import ConfigurationError, DataValidationError, PriceDataError

from .incomplete_ohlcv import configured_incomplete_ohlcv_policy
from .local_source import (
    _get_local_data_dir,
    _probe_local_ohlcv_availability,
    _read_local_daily,
    _resolve_local_price_path,
)
from .market_data_frames import _finalize_ohlcv_frame, _finalize_ths_index_daily_frame, _resolve_ohlcv_base_columns
from .market_data_l2 import _build_local_l2_cache_bundle, _try_read_local_ohlcv_from_l2, _write_local_ohlcv_to_l2
from .price_adjustment import adjustment_read_columns, apply_price_adjustment, price_adjustment_mode

ConfigLoader = Callable[[], object]
_ItemT = TypeVar("_ItemT")


def _resolve_cfg(*, cfg, config_loader: ConfigLoader | None = None):
    if cfg is not None:
        return cfg
    if config_loader is not None:
        return config_loader()
    raise ConfigurationError("data.market_data 需要显式传入 cfg。")


def _try_read_local_market_daily(
    symbol_code: str, *, start_date: Optional[str], end_date: Optional[str], columns: Optional[list[str]], cfg=None
) -> pd.DataFrame | None:
    local_dir = _get_local_data_dir(cfg)
    if local_dir is None:
        return None
    return _read_local_daily(local_dir, symbol_code, start_date=start_date, end_date=end_date, columns=columns)


def _try_read_local_thsindex_daily(
    ths_index_code: str, *, start_date: Optional[str], end_date: Optional[str], columns: Optional[list[str]], cfg=None
) -> pd.DataFrame | None:
    local_df = _try_read_local_market_daily(
        ths_index_code, start_date=start_date, end_date=end_date, columns=None, cfg=cfg
    )
    if local_df is None:
        return None
    return _finalize_ths_index_daily_frame(local_df, columns)


def _try_read_local_ohlcv_frame(
    symbol_code: str,
    *,
    start_date: Optional[str],
    end_date: Optional[str],
    base_cols: list[str],
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame | None:
    incomplete_ohlcv_policy = configured_incomplete_ohlcv_policy(cfg)
    local_dir = _get_local_data_dir(cfg)
    if local_dir is None:
        return None
    source_path = _resolve_local_price_path(local_dir, symbol_code)
    l2_cache, use_l2, write_l2 = _build_local_l2_cache_bundle(cfg, config_loader=config_loader)
    if use_l2:
        l2_df = _try_read_local_ohlcv_from_l2(
            symbol_code,
            l2_cache=l2_cache,
            source_path=source_path,
            start_date=start_date,
            end_date=end_date,
            base_cols=base_cols,
            incomplete_ohlcv_policy=incomplete_ohlcv_policy,
        )
        if l2_df is not None:
            return l2_df

    local_df = _read_local_daily(local_dir, symbol_code, start_date=start_date, end_date=end_date, columns=None)
    if local_df is None:
        return None
    if write_l2:
        _write_local_ohlcv_to_l2(symbol_code, local_dir=local_dir, l2_cache=l2_cache, source_path=source_path)
    return _finalize_ohlcv_frame(local_df, base_cols, incomplete_ohlcv_policy=incomplete_ohlcv_policy)


def _iter_unique_nonempty_symbol_codes(symbol_codes: Iterable[object]) -> Iterable[str]:
    seen: set[str] = set()
    for raw_code in symbol_codes:
        code = str(raw_code or "").strip()
        if not code or code in seen:
            continue
        seen.add(code)
        yield code


def _build_preload_ohlcv_iterator(
    symbol_codes: Iterable[_ItemT], *, progress_desc: str | None, show_progress: bool
) -> Iterable[_ItemT]:
    if not show_progress:
        return symbol_codes

    from tqdm import tqdm

    return tqdm(symbol_codes, desc=progress_desc or "Preload", unit="stock", dynamic_ncols=True)


def _normalize_symbol_type(symbol_type: str) -> str:
    value = str(symbol_type or "stock").strip().lower()
    if value not in {"stock", "index", "etf"}:
        raise DataValidationError(f"symbol_type must be stock/index/etf, got {symbol_type!r}")
    return value


def read_daily(
    symbol_code: str,
    symbol_type: str = "stock",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Optional[list[str]] = None,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    """Read explicit local fixtures first, then the stock panel or index feed."""
    symbol_type = _normalize_symbol_type(symbol_type)
    if cfg is None and config_loader is not None:
        cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    use_adjustment = symbol_type in {"stock", "etf"} and price_adjustment_mode(cfg) != "none"
    local_columns = adjustment_read_columns(columns, cfg=cfg) if use_adjustment and columns is not None else columns
    local_df = _try_read_local_market_daily(
        symbol_code, start_date=start_date, end_date=end_date, columns=local_columns, cfg=cfg
    )
    if local_df is not None:
        return apply_price_adjustment(local_df, cfg=cfg) if use_adjustment else local_df
    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    if symbol_type in {"stock", "etf"}:
        from .market_panel import read_price_panel, resolve_panel_path
        from .panel_contract import PANEL_CONTRACT

        requested = list(columns or ())
        manifest = PANEL_CONTRACT.load_manifest(resolve_panel_path(None, cfg=cfg))
        available = manifest.get("columns", ()) if manifest is not None else ()
        if isinstance(available, (list, tuple)) and "stock_name" in available and "stock_name" not in requested:
            requested.append("stock_name")
        frame = read_price_panel([symbol_code], start_date=start_date, end_date=end_date, columns=requested, cfg=cfg)
        if frame.empty:
            raise PriceDataError(f"Parquet panel 没有请求区间的行情: {symbol_code}")
        return frame
    if symbol_type == "index":
        from .akshare_source import read_index_daily_from_akshare

        return read_index_daily_from_akshare(
            symbol_code,
            start_date=start_date or cfg.backtest.start_time,
            end_date=end_date or cfg.backtest.end_time,
            columns=columns,
        )
    raise DataValidationError(f"Unsupported symbol type: {symbol_type!r}")


def read_thsindex_daily(
    ths_index_code: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Optional[list[str]] = None,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    """Read a board index from local fixtures or the existing AkShare feed."""
    if cfg is None and config_loader is not None:
        cfg = config_loader()
    local_df = _try_read_local_thsindex_daily(
        ths_index_code, start_date=start_date, end_date=end_date, columns=columns, cfg=cfg
    )
    if local_df is not None:
        return local_df
    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    from .akshare_source import read_board_index_daily_from_akshare

    return read_board_index_daily_from_akshare(
        ths_index_code,
        start_date=start_date or cfg.backtest.start_time,
        end_date=end_date or cfg.backtest.end_time,
        columns=columns,
    )


def read_ohlcv(
    symbol_code: str,
    symbol_type: str = "stock",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    """Read canonical OHLCV and configured panel.daily_fields."""
    symbol_type = _normalize_symbol_type(symbol_type)
    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    base_cols = _resolve_ohlcv_base_columns(cfg)
    if symbol_type != "index":
        base_cols = adjustment_read_columns(base_cols, cfg=cfg)
    local_df = _try_read_local_ohlcv_frame(
        symbol_code, start_date=start_date, end_date=end_date, base_cols=base_cols, cfg=cfg, config_loader=config_loader
    )
    if local_df is not None:
        return apply_price_adjustment(local_df, cfg=cfg) if symbol_type != "index" else local_df
    frame = read_daily(
        symbol_code, symbol_type=symbol_type, start_date=start_date, end_date=end_date, columns=base_cols, cfg=cfg
    )
    return _finalize_ohlcv_frame(frame, base_cols, incomplete_ohlcv_policy=configured_incomplete_ohlcv_policy(cfg))


def probe_ohlcv_availability(
    symbol_codes: Iterable[str],
    symbol_type: str = "stock",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> dict[str, bool]:
    """Probe a stock panel in one read, or explicit local price files."""
    symbol_type = _normalize_symbol_type(symbol_type)
    symbols = tuple(_iter_unique_nonempty_symbol_codes(symbol_codes))
    if not symbols:
        return {}
    if cfg is None and config_loader is not None:
        cfg = config_loader()
    local_dir = _get_local_data_dir(cfg)
    if local_dir is not None:
        return _probe_local_ohlcv_availability(symbols, start_date=start_date, end_date=end_date, local_dir=local_dir)
    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    if symbol_type == "stock":
        from .market_panel import read_price_panel

        frame = read_price_panel(symbols, start_date=start_date, end_date=end_date, cfg=cfg)
        present = set(frame["stock_code"].astype(str))
        return {code: code.strip().upper() in present for code in symbols}
    result = {}
    for code in symbols:
        try:
            frame = read_daily(code, symbol_type, start_date, end_date, cfg=cfg)
            result[code] = not frame.empty
        except (FileNotFoundError, PriceDataError):
            result[code] = False
    return result


def preload_ohlcv_frames(
    symbol_codes: Iterable[str],
    symbol_type: str = "stock",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
    allow_missing: bool = True,
    progress_desc: str | None = None,
    show_progress: bool = False,
) -> dict[str, pd.DataFrame]:
    """Preload de-duplicated OHLCV frames for a batch session."""
    requested = tuple(_iter_unique_nonempty_symbol_codes(symbol_codes))
    normalized_symbol_type = str(symbol_type or "stock").strip().lower()
    if cfg is None and config_loader is not None:
        cfg = config_loader()
    if normalized_symbol_type == "stock" and _get_local_data_dir(cfg) is None:
        from .market_panel import preload_panel_ohlcv_frames

        resolved_cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
        frames = preload_panel_ohlcv_frames(
            requested,
            start_date=start_date,
            end_date=end_date,
            columns=_resolve_ohlcv_base_columns(resolved_cfg),
            cfg=resolved_cfg,
        )
        if not allow_missing:
            missing = sorted({code.upper() for code in requested} - set(frames), key=str.casefold)
            if missing:
                raise PriceDataError(f"行情缺少请求区间的证券: {missing[:5]}")
        return frames
    cache: dict[str, pd.DataFrame] = {}
    iterator = _build_preload_ohlcv_iterator(requested, progress_desc=progress_desc, show_progress=show_progress)
    for code in _iter_unique_nonempty_symbol_codes(iterator):
        frame = _read_preload_ohlcv_frame(
            code,
            symbol_type=symbol_type,
            start_date=start_date,
            end_date=end_date,
            cfg=cfg,
            config_loader=config_loader,
            allow_missing=allow_missing,
        )
        if frame is not None:
            cache[code] = frame
    return cache


def _read_preload_ohlcv_frame(
    symbol_code: str,
    *,
    symbol_type: str,
    start_date: Optional[str],
    end_date: Optional[str],
    cfg,
    config_loader: ConfigLoader | None = None,
    allow_missing: bool,
) -> pd.DataFrame | None:
    try:
        return read_ohlcv(
            symbol_code,
            symbol_type=symbol_type,
            start_date=start_date,
            end_date=end_date,
            cfg=cfg,
            config_loader=config_loader,
        )
    except (FileNotFoundError, PriceDataError):
        if not allow_missing:
            raise
        return None


__all__ = ["preload_ohlcv_frames", "probe_ohlcv_availability", "read_daily", "read_ohlcv", "read_thsindex_daily"]
