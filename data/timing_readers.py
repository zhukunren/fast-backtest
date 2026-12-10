from __future__ import annotations

import json
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

import pandas as pd

from core.constants import COL_TRADE_DATE
from core.exceptions import DataValidationError
from core.market.timing import BoardMemberCache

from .local_source import _get_local_data_dir, _read_local_daily, _read_local_daily_path, _resolve_local_price_path

_FROZEN_REFERENCE_FILES: ContextVar[frozenset[Path] | None] = ContextVar("frozen_reference_files", default=None)


@contextmanager
def frozen_reference_inputs(paths):
    """Restrict this serial execution scope to explicitly frozen local inputs."""
    token = _FROZEN_REFERENCE_FILES.set(frozenset(Path(path).resolve() for path in paths))
    try:
        yield
    finally:
        _FROZEN_REFERENCE_FILES.reset(token)


def board_member_input_path(path: str | Path | None = None) -> Path:
    root = Path(__file__).resolve().parent.parent
    return (Path(path) if path is not None else root / "data" / "ths_index_member_dict.json").resolve()


def _require_frozen_reference(path: Path | None, *, label: str) -> Path:
    allowed = _FROZEN_REFERENCE_FILES.get()
    if path is None or (allowed is not None and path.resolve() not in allowed):
        raise DataValidationError(
            f"frozen reference input unavailable: {label}; materialize it in the configured local data directory"
        )
    return path.resolve()


def _akshare_index_timing_columns(columns: list[str] | None) -> list[str] | None:
    """Drop index fields that AkShare does not provide consistently."""
    if columns is None:
        return None
    unsupported = {"amount", "成交额", "成交额(元)"}
    return [column for column in columns if str(column or "").strip().casefold() not in unsupported]


def _read_timing_frame(code, df, *, start_date, end_date, columns, remote_reader, label, cfg):
    if start_date is None or end_date is None:
        if df.empty:
            raise ValueError(f"df is empty; cannot infer {label} date range.")
        start_ts = pd.Timestamp(df[COL_TRADE_DATE].iloc[0]).normalize()
        end_ts = pd.Timestamp(df[COL_TRADE_DATE].iloc[-1]).normalize()
        if start_date is None:
            start_date = start_ts.strftime("%Y%m%d")
        if end_date is None:
            end_date = end_ts.strftime("%Y%m%d")
    local_dir = _get_local_data_dir(cfg)
    if _FROZEN_REFERENCE_FILES.get() is not None:
        path = _resolve_local_price_path(local_dir, str(code)) if local_dir is not None else None
        path = _require_frozen_reference(path, label=f"{label} {code}")
        return _read_local_daily_path(path, str(code), start_date=start_date, end_date=end_date, columns=columns).copy()
    if local_dir is not None and _resolve_local_price_path(local_dir, str(code)) is not None:
        return _read_local_daily(local_dir, str(code), start_date=start_date, end_date=end_date, columns=columns).copy()
    return remote_reader(str(code), start_date=str(start_date), end_date=str(end_date), columns=columns)


def read_index_for_timing(
    symbol_code: str,
    df: pd.DataFrame,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    columns: list[str] | None = None,
    cfg,
) -> pd.DataFrame:
    """Read index data for strategy timing builders."""
    from .akshare_source import read_index_daily_from_akshare

    return _read_timing_frame(
        symbol_code,
        df,
        start_date=start_date,
        end_date=end_date,
        columns=_akshare_index_timing_columns(columns),
        remote_reader=read_index_daily_from_akshare,
        label="index",
        cfg=cfg,
    )


def read_board_index_for_timing(
    ths_index_code: str,
    _df: pd.DataFrame,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    columns: list[str] | None = None,
    cfg,
) -> pd.DataFrame:
    """Read THS board index data from local fixtures or AkShare."""
    from .akshare_source import read_board_index_daily_from_akshare

    return _read_timing_frame(
        ths_index_code,
        _df,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
        remote_reader=read_board_index_daily_from_akshare,
        label="board index",
        cfg=cfg,
    )


def read_board_member_dict(path: str | Path | None = None) -> dict:
    json_path = board_member_input_path(path)
    if _FROZEN_REFERENCE_FILES.get() is not None:
        _require_frozen_reference(json_path, label="board membership")
    if not json_path.exists():
        raise FileNotFoundError(f"未找到板块成分文件: {json_path}")
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"读取板块成分 JSON 失败: {json_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise TypeError(f"板块成分 JSON 格式错误（需 dict），实际: {type(data).__name__}")
    return data


def create_board_member_cache(
    *, member_dict: dict | None = None, member_path: str | Path | None = None
) -> BoardMemberCache:
    return BoardMemberCache(dict(member_dict) if member_dict is not None else read_board_member_dict(member_path))


def get_board_members(ths_index_code: str, *, cache: BoardMemberCache) -> set[str]:
    return cache.get_members(ths_index_code)


def get_all_board_codes(*, cache: BoardMemberCache) -> tuple[str, ...]:
    return cache.get_all_codes()


__all__ = [
    "board_member_input_path",
    "create_board_member_cache",
    "frozen_reference_inputs",
    "get_all_board_codes",
    "get_board_members",
    "read_board_index_for_timing",
    "read_board_member_dict",
    "read_index_for_timing",
]
