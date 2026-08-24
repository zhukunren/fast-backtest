"""Normalized AkShare readers used by runtime index consumers."""
from __future__ import annotations

import re
from typing import Iterable

import pandas as pd

from core.exceptions import DataSourceError, DataValidationError


_INDEX_CODE_RE = re.compile(r"^(?P<code>\d{6})(?:\.(?P<market>SZ|SH|BJ|CSI))?$", re.IGNORECASE)
_BOARD_CODE_RE = re.compile(
    r"^(?P<code>\d{6})(?:\.(?:TI|THS))?$",
    re.IGNORECASE,
)
_COLUMN_ALIASES = {
    "日期": "trade_date",
    "date": "trade_date",
    "trade_date": "trade_date",
    "交易日期": "trade_date",
    "开盘": "open",
    "开盘价": "open",
    "open": "open",
    "最高": "high",
    "最高价": "high",
    "high": "high",
    "最低": "low",
    "最低价": "low",
    "low": "low",
    "收盘": "close",
    "收盘价": "close",
    "close": "close",
    "成交量": "volume",
    "成交量(手)": "volume",
    "成交量(股)": "volume",
    "volume": "volume",
    "vol": "volume",
    "成交额": "amount",
    "成交额(元)": "amount",
    "amount": "amount",
    "ts_code": "stock_code",
    "stock_code": "stock_code",
}
_NUMERIC_COLUMNS = ("open", "high", "low", "close", "volume", "amount")


def _akshare_symbol(symbol_code: str) -> str:
    text = str(symbol_code or "").strip()
    lowered = text.casefold()
    if re.fullmatch(r"(?:sh|sz|bj|csi)\d{6}", lowered):
        code = lowered[3:] if lowered.startswith("csi") else lowered[2:]
        # 399xxx is the Shenzhen index namespace. Some legacy catalogs carry
        # a .SH suffix (for example 399006.SH), but AkShare serves it as
        # sz399006.
        if code.startswith("399"):
            return f"sz{code}"
        if lowered.startswith("csi"):
            # AkShare's daily index endpoints use the exchange prefix even
            # for CSI indices (for example CSI300 is ``sh000300``).
            return f"sh{code}"
        return lowered
    match = _INDEX_CODE_RE.fullmatch(text)
    if match is None:
        raise DataValidationError(f"AkShare 指数代码无效: {symbol_code!r}")
    code = match.group("code")
    market = str(match.group("market") or "").upper()
    if code.startswith("399"):
        prefix = "sz"
    elif market:
        prefix = {"SH": "sh", "SZ": "sz", "BJ": "bj", "CSI": "sh"}[market]
    else:
        prefix = "sh"
    return f"{prefix}{code}"


def _normalize_akshare_date(value: object, *, name: str) -> str:
    """Return an AkShare-compatible ``YYYYMMDD`` date string."""
    try:
        parsed = pd.to_datetime(value, errors="raise")
    except Exception as exc:
        raise DataValidationError(f"{name} 日期无效: {value!r}") from exc
    if pd.isna(parsed):
        raise DataValidationError(f"{name} 日期无效: {value!r}")
    return pd.Timestamp(parsed).normalize().strftime("%Y%m%d")


def _load_akshare():
    try:
        import akshare as ak
    except ImportError as exc:
        raise DataSourceError(f"akshare 未安装，无法读取指数行情: {exc}") from exc
    return ak


def _fetch_index_frame(
    symbol: str,
    *,
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    ak = _load_akshare()
    attempts: list[str] = []
    readers = (
        (
            "stock_zh_index_daily_em",
            lambda: ak.stock_zh_index_daily_em(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
            ),
        ),
        ("stock_zh_index_daily", lambda: ak.stock_zh_index_daily(symbol=symbol)),
    )
    for name, reader in readers:
        try:
            frame = reader()
        except Exception as exc:
            attempts.append(f"{name}: {type(exc).__name__}: {exc}")
            continue
        if frame is None or frame.empty:
            attempts.append(f"{name}: empty")
            continue
        # A transient vendor/schema change should not prevent the Sina
        # fallback from serving a valid frame.
        normalized_names = {
            str(column).strip().casefold()
            for column in frame.columns
        }
        if not (
            normalized_names & {"trade_date", "date", "日期", "交易日期"}
            and normalized_names & {"close", "收盘", "收盘价"}
        ):
            attempts.append(f"{name}: missing trade_date/close columns")
            continue
        return frame.copy()
    detail = "; ".join(attempts)
    raise DataSourceError(f"AkShare 指数行情获取失败: symbol={symbol!r}; {detail}")


def _normalize_requested_columns(columns: Iterable[str] | None) -> list[str] | None:
    if columns is None:
        return None
    output = ["trade_date"]
    seen = {"trade_date"}
    for raw in columns:
        raw_text = str(raw or "").strip()
        column = _COLUMN_ALIASES.get(raw_text, _COLUMN_ALIASES.get(raw_text.casefold(), raw_text))
        if not column or column in seen:
            continue
        seen.add(column)
        output.append(column)
    return output


def _normalize_index_frame(
    frame: pd.DataFrame,
    *,
    symbol_code: str,
    start_date: str,
    end_date: str,
    columns: Iterable[str] | None,
) -> pd.DataFrame:
    work = frame.copy()
    renamed: dict[object, str] = {}
    for column in work.columns:
        key = str(column).strip()
        normalized = _COLUMN_ALIASES.get(key, _COLUMN_ALIASES.get(key.casefold()))
        if normalized and normalized not in renamed.values():
            renamed[column] = normalized
    work = work.rename(columns=renamed)
    missing = [column for column in ("trade_date", "close") if column not in work.columns]
    if missing:
        raise DataValidationError(
            f"AkShare 指数行情缺少列: {missing}; columns={list(frame.columns)}"
        )

    work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce").dt.normalize()
    for column in _NUMERIC_COLUMNS:
        if column in work.columns:
            work[column] = pd.to_numeric(work[column], errors="coerce")
    work = work.dropna(subset=["trade_date", "close"])
    start_ts = pd.to_datetime(str(start_date), format="%Y%m%d", errors="raise")
    end_ts = pd.to_datetime(str(end_date), format="%Y%m%d", errors="raise")
    work = work.loc[work["trade_date"].between(start_ts, end_ts)].copy()
    work["stock_code"] = str(symbol_code).strip().upper()
    work = work.drop_duplicates(subset=["trade_date"], keep="last")
    work = work.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    if work.empty:
        raise DataSourceError(
            f"AkShare 指数行情在请求区间内为空: symbol={symbol_code!r} "
            f"start_date={start_date} end_date={end_date}"
        )

    requested = _normalize_requested_columns(columns)
    if requested is None:
        requested = [
            column
            for column in ("trade_date", "stock_code", *_NUMERIC_COLUMNS)
            if column in work.columns
        ]
    missing_requested = [column for column in requested if column not in work.columns]
    if missing_requested:
        raise DataValidationError(f"AkShare 指数行情缺少请求列: {missing_requested}")
    return work.loc[:, requested].copy()


def read_index_daily_from_akshare(
    symbol_code: str,
    *,
    start_date: str,
    end_date: str,
    columns: Iterable[str] | None = None,
) -> pd.DataFrame:
    symbol = _akshare_symbol(symbol_code)
    normalized_start = _normalize_akshare_date(start_date, name="start_date")
    normalized_end = _normalize_akshare_date(end_date, name="end_date")
    if normalized_start > normalized_end:
        raise DataValidationError(
            f"start_date 不能晚于 end_date: {start_date!r} > {end_date!r}"
        )
    frame = _fetch_index_frame(
        symbol,
        start_date=normalized_start,
        end_date=normalized_end,
    )
    return _normalize_index_frame(
        frame,
        symbol_code=symbol_code,
        start_date=normalized_start,
        end_date=normalized_end,
        columns=columns,
    )


def _normalize_board_code(board_code: str) -> str:
    text = str(board_code or "").strip()
    match = _BOARD_CODE_RE.fullmatch(text)
    if match is not None:
        return match.group("code")
    return text


def _board_name_candidates(ak, board_code: str) -> list[tuple[str, str]]:
    """Resolve a THS board code to names accepted by AkShare's board APIs."""
    text = _normalize_board_code(board_code)
    numeric_code = text if re.fullmatch(r"\d{6}", text) else ""
    if not numeric_code:
        # AkShare accepts the human-readable board name directly. Trying both
        # families keeps the reader independent of a separate board metadata
        # file when callers configure names instead of ``*.TI`` codes.
        return [("industry", text), ("concept", text)] if text else []

    candidates: list[tuple[str, str]] = []
    readers = (
        ("industry", "stock_board_industry_name_ths"),
        ("concept", "stock_board_concept_name_ths"),
    )
    for kind, reader_name in readers:
        reader = getattr(ak, reader_name, None)
        if not callable(reader):
            continue
        try:
            names = reader()
        except Exception:
            continue
        if names is None or names.empty:
            continue
        code_column = next(
            (
                column
                for column in names.columns
                if str(column).strip().casefold() in {"code", "symbol", "代码", "板块代码"}
            ),
            None,
        )
        name_column = next(
            (
                column
                for column in names.columns
                if str(column).strip().casefold() in {"name", "名称", "板块名称"}
            ),
            None,
        )
        if code_column is None or name_column is None:
            continue
        for raw_code, raw_name in names[[code_column, name_column]].itertuples(index=False, name=None):
            code_text = re.sub(r"\D", "", str(raw_code or ""))
            name_text = str(raw_name or "").strip()
            if code_text == numeric_code and name_text:
                candidates.append((kind, name_text))
                break
    return candidates


def _fetch_board_index_frame(
    board_code: str,
    *,
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    ak = _load_akshare()
    candidates = _board_name_candidates(ak, board_code)
    attempts: list[str] = []
    readers = {
        "industry": "stock_board_industry_index_ths",
        "concept": "stock_board_concept_index_ths",
    }
    for kind, name in candidates:
        reader_name = readers[kind]
        reader = getattr(ak, reader_name, None)
        if not callable(reader):
            attempts.append(f"{reader_name}: unavailable")
            continue
        try:
            frame = reader(symbol=name, start_date=start_date, end_date=end_date)
        except Exception as exc:
            attempts.append(f"{reader_name}({name!r}): {type(exc).__name__}: {exc}")
            continue
        if frame is None or frame.empty:
            attempts.append(f"{reader_name}({name!r}): empty")
            continue
        return frame.copy()
    detail = "; ".join(attempts) or "board code was not found in AkShare THS catalogs"
    raise DataSourceError(
        f"AkShare 板块指数行情获取失败: board_code={board_code!r}; {detail}"
    )


def read_board_index_daily_from_akshare(
    board_code: str,
    *,
    start_date: str,
    end_date: str,
    columns: Iterable[str] | None = None,
) -> pd.DataFrame:
    """Read THS industry/concept index daily bars through AkShare."""
    normalized_start = _normalize_akshare_date(start_date, name="start_date")
    normalized_end = _normalize_akshare_date(end_date, name="end_date")
    if normalized_start > normalized_end:
        raise DataValidationError(
            f"start_date 不能晚于 end_date: {start_date!r} > {end_date!r}"
        )
    frame = _fetch_board_index_frame(
        board_code,
        start_date=normalized_start,
        end_date=normalized_end,
    )
    return _normalize_index_frame(
        frame,
        symbol_code=board_code,
        start_date=normalized_start,
        end_date=normalized_end,
        columns=columns,
    )


__all__ = [
    "read_board_index_daily_from_akshare",
    "read_index_daily_from_akshare",
]
