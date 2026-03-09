from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Tuple

import pandas as pd

from core.invariants import ensure_trade_date_normalized, assert_sorted_unique
from core.validation import maybe_validate_signal_frame, maybe_validate_price_frame
from core.constants import (
    COL_TRADE_DATE,
    COL_STOCK_CODE,
    SIGNAL_COL_DIRECTION,
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_SELL_RAW,
    SIGNAL_COL_BUY,
    SIGNAL_COL_SELL,
    VALID_DIRECTIONS,
)
from core.normalizers import normalize_direction_series
from core.logging_utils import log_warn
from core.exceptions import DataValidationError

SIGNAL_NORMALIZED_ATTR = "_normalized_signal_frame"
SIGNAL_SORTED_DATE_CODE_ATTR = "_sorted_date_code"


def _extract_sort_columns(sort_spec: object) -> list[str]:
    if sort_spec is None:
        raise DataValidationError("sort_spec 不能为空（需要至少一个排序字段）")
    if isinstance(sort_spec, str):
        tokens = [x.strip() for x in sort_spec.split(",")]
    elif isinstance(sort_spec, (list, tuple)):
        tokens = list(sort_spec)
    else:
        raise DataValidationError(f"sort_spec type not supported: {type(sort_spec).__name__}")

    cols: list[str] = []
    for tok in tokens:
        if tok is None:
            continue
        if isinstance(tok, (list, tuple)) and len(tok) == 2:
            col = str(tok[0]).strip()
        else:
            s = str(tok).strip()
            if s.startswith("-") or s.startswith("+"):
                s = s[1:].strip()
            col = s
        if not col or col.lower() == COL_TRADE_DATE:
            continue
        cols.append(col)
    if not cols:
        raise DataValidationError("sort_spec 不能为空（需要至少一个排序字段）")
    return cols


def normalize_signal_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize a signal frame (trade_date/stock_code/direction)."""
    if df is None or df.empty:
        raise DataValidationError("signal_df is empty")
    if bool(df.attrs.get(SIGNAL_NORMALIZED_ATTR, False)):
        return df

    required = {COL_TRADE_DATE, COL_STOCK_CODE, SIGNAL_COL_DIRECTION}
    missing = required - set(df.columns)
    if missing:
        raise DataValidationError(f"signal_df missing columns: {sorted(missing)}")

    out = ensure_trade_date_normalized(df, col=COL_TRADE_DATE)
    # ensure_trade_date_normalized returns df unchanged if already datetime64,
    # so only copy if we need to modify other columns on the original
    if out is df:
        out = df.copy()

    out[COL_STOCK_CODE] = out[COL_STOCK_CODE].astype(str).str.strip()
    if (out[COL_STOCK_CODE] == "").any():
        bad = out.loc[out[COL_STOCK_CODE] == "", [COL_TRADE_DATE, COL_STOCK_CODE]].head(5).to_dict(orient="records")
        raise DataValidationError(f"signal_df stock_code empty (sample): {bad}")

    out[SIGNAL_COL_DIRECTION] = normalize_direction_series(out[SIGNAL_COL_DIRECTION])
    invalid = set(out[SIGNAL_COL_DIRECTION].unique()) - VALID_DIRECTIONS
    if invalid:
        raise DataValidationError(f"signal_df direction invalid values: {sorted(invalid)}")

    out.attrs[SIGNAL_NORMALIZED_ATTR] = True
    maybe_validate_signal_frame(out, source="normalize_signal_frame")
    return out


def normalize_signal_frame_strict(
    df: pd.DataFrame,
    *,
    require_unique: bool = True,
) -> pd.DataFrame:
    """
    规范化 + 严格验证（可选唯一性）。
    """
    out = normalize_signal_frame(df)
    if require_unique and {COL_TRADE_DATE, COL_STOCK_CODE}.issubset(out.columns):
        assert_sorted_unique(out, [COL_TRADE_DATE, COL_STOCK_CODE], name="signal_df trade_date+stock_code")
    return out


def normalize_price_frame(
    df: pd.DataFrame,
    *,
    stock_code: str | None = None,
    source: str = "",
) -> pd.DataFrame:
    """Normalize a price frame (trade_date/stock_code/open/high/low/close/direction)."""
    if df is None or df.empty:
        prefix = f"{stock_code}: " if stock_code else ""
        raise DataValidationError(f"{prefix}stock_data 为空（source={source}）。")

    if bool(df.attrs.get("_normalized_price_frame", False)):
        return df

    out = df.copy()
    out.columns = out.columns.astype(str).str.lower()

    required_cols = {COL_TRADE_DATE, COL_STOCK_CODE, "open", "close", "high", "low", SIGNAL_COL_DIRECTION}
    missing = required_cols - set(out.columns)
    if missing:
        prefix = f"{stock_code}: " if stock_code else ""
        raise DataValidationError(f"{prefix}stock_data 缺少列 {sorted(missing)}（source={source}）。")

    out = ensure_trade_date_normalized(out, col=COL_TRADE_DATE)

    for c in ("open", "close", "high", "low"):
        out[c] = pd.to_numeric(out[c], errors="raise")
        if out[c].isna().any():
            prefix = f"{stock_code}: " if stock_code else ""
            bad = out.loc[out[c].isna(), [COL_TRADE_DATE, COL_STOCK_CODE]].head(5).to_dict(orient="records")
            raise DataValidationError(f"{prefix}stock_data 列 {c} 存在 NaN（示例：{bad}）：{source}")

    out = out.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    if isinstance(out[SIGNAL_COL_DIRECTION].dtype, pd.CategoricalDtype):
        out[SIGNAL_COL_DIRECTION] = out[SIGNAL_COL_DIRECTION].astype(object)
    out[SIGNAL_COL_DIRECTION] = normalize_direction_series(out[SIGNAL_COL_DIRECTION])
    base_cols = [COL_TRADE_DATE, COL_STOCK_CODE, "open", "close", "high", "low", SIGNAL_COL_DIRECTION]
    if "volume" in out.columns:
        base_cols.append("volume")
    extra_cols = [c for c in out.columns if c not in base_cols]
    out = out[base_cols + extra_cols]
    if out.empty:
        prefix = f"{stock_code}: " if stock_code else ""
        raise DataValidationError(f"{prefix}stock_data 为空（标准化后为空，source={source}）。")
    out.attrs["_normalized_price_frame"] = True
    maybe_validate_price_frame(out, source=f"normalize_price_frame:{source or 'unknown'}")
    return out


def normalize_trade_output(
    df: pd.DataFrame,
    *,
    sort_spec: object,
    assume_signal_normalized: bool = False,
) -> pd.DataFrame:
    """Normalize trade_function output and validate required columns."""
    out = df if assume_signal_normalized else normalize_signal_frame(df)

    signal_cols = {SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW, SIGNAL_COL_BUY, SIGNAL_COL_SELL}
    for col in list(out.columns):
        low = str(col).lower()
        if low in signal_cols and col != low:
            if low in out.columns:
                out = out.drop(columns=[col])
            else:
                out = out.rename(columns={col: low})

    raw_missing = {SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW} - set(out.columns)
    if raw_missing:
        raise DataValidationError("trade_function output missing buy_signal_raw/sell_signal_raw")

    cols = _extract_sort_columns(sort_spec)
    missing = [c for c in cols if c not in out.columns]
    if missing:
        raise DataValidationError(f"trade_function output missing sort_spec columns: {missing}")

    # 择时缺失警告（仅在策略内应当应用择时时提示）
    try:
        from config import get_config
        from core import get_strategy_spec

        cfg = get_config()
        spec = get_strategy_spec()
        if bool(getattr(cfg.run, "apply_timing_in_trade_function", False)) and bool(spec.use_index_timing):
            if "time_ok" not in out.columns:
                msg = (
                    "trade_function 未输出 time_ok，但配置 apply_timing_in_trade_function=1 且策略启用 use_index_timing；"
                    "择时将被跳过，请在策略内调用 apply_timing_filter 或写入 time_ok。"
                )
                import warnings

                warnings.warn(msg)
                log_warn(msg)
    except Exception:
        # 配置或元信息不可用时忽略
        pass

    out.attrs[SIGNAL_NORMALIZED_ATTR] = True
    return out


# ---------------------------------------------------------------------------
# Signal schema contract  (originally core/signal_schema.py)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SignalSchema:
    """
    统一的信号列契约。

    required_cols: 必须存在的列
    sort_spec: [(col, asc)] 形式，不含 trade_date
    """

    required_cols: Tuple[str, ...] = (
        COL_TRADE_DATE,
        COL_STOCK_CODE,
        "open",
        "high",
        "low",
        "close",
        SIGNAL_COL_DIRECTION,
    )
    sort_spec: Tuple[Tuple[str, bool], ...] = ()


def ensure_required_columns(df, schema: SignalSchema) -> None:
    missing = [c for c in schema.required_cols if c not in df.columns]
    if missing:
        raise DataValidationError(f"信号缺少必需列: {missing}")


def normalize_sort_spec(spec: Iterable, allow_empty: bool = False) -> List[Tuple[str, bool]]:
    out: List[Tuple[str, bool]] = []
    for item in spec:
        if not item:
            continue
        if isinstance(item, (list, tuple)) and len(item) == 2:
            col, asc = item
            col = str(col).strip()
            if col and col.lower() != COL_TRADE_DATE:
                out.append((col, bool(asc)))
        else:
            s = str(item).strip()
            if not s or s.lower() == COL_TRADE_DATE:
                continue
            if s.startswith("-"):
                out.append((s[1:].strip(), False))
            elif s.startswith("+"):
                out.append((s[1:].strip(), True))
            else:
                out.append((s, True))
    if not out and not allow_empty:
        raise DataValidationError("sort_spec 不能为空（需要至少一个排序字段，且不含 trade_date）")
    return out
