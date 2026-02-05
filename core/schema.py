from __future__ import annotations

import pandas as pd

from core.validation import maybe_validate_signal_frame, maybe_validate_price_frame


def _extract_sort_columns(sort_spec: object) -> list[str]:
    if sort_spec is None:
        raise ValueError("sort_spec 不能为空（需要至少一个排序字段）")
    if isinstance(sort_spec, str):
        tokens = [x.strip() for x in sort_spec.split(",")]
    elif isinstance(sort_spec, (list, tuple)):
        tokens = list(sort_spec)
    else:
        raise ValueError(f"sort_spec type not supported: {type(sort_spec).__name__}")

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
        if not col or col.lower() == "trade_date":
            continue
        cols.append(col)
    if not cols:
        raise ValueError("sort_spec 不能为空（需要至少一个排序字段）")
    return cols


def normalize_signal_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize a signal frame (trade_date/stock_code/direction)."""
    if df is None or df.empty:
        raise ValueError("signal_df is empty")

    required = {"trade_date", "stock_code", "direction"}
    missing = required - set(df.columns)
    if missing:
        raise KeyError(f"signal_df missing columns: {sorted(missing)}")

    out = df.copy()
    out["trade_date"] = pd.to_datetime(out["trade_date"], errors="raise").dt.normalize()
    if out["trade_date"].isna().any():
        bad = out.loc[out["trade_date"].isna()].head(5).to_dict(orient="records")
        raise ValueError(f"signal_df trade_date has NaT (sample): {bad}")

    out["stock_code"] = out["stock_code"].astype(str).str.strip()
    if (out["stock_code"] == "").any():
        bad = out.loc[out["stock_code"] == "", ["trade_date", "stock_code"]].head(5).to_dict(orient="records")
        raise ValueError(f"signal_df stock_code empty (sample): {bad}")

    out["direction"] = out["direction"].fillna("").astype(str).str.strip().str.lower()
    invalid = set(out["direction"].unique()) - {"", "buy", "sell"}
    if invalid:
        raise ValueError(f"signal_df direction invalid values: {sorted(invalid)}")

    maybe_validate_signal_frame(out, source="normalize_signal_frame")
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
        raise ValueError(f"{prefix}stock_data 为空（source={source}）。")

    out = df.copy()
    out.columns = out.columns.astype(str).str.lower()

    required_cols = {"trade_date", "stock_code", "open", "close", "high", "low", "direction"}
    missing = required_cols - set(out.columns)
    if missing:
        prefix = f"{stock_code}: " if stock_code else ""
        raise KeyError(f"{prefix}stock_data 缺少列 {sorted(missing)}（source={source}）。")

    out["trade_date"] = pd.to_datetime(out["trade_date"], errors="raise").dt.normalize()
    if out["trade_date"].isna().any():
        prefix = f"{stock_code}: " if stock_code else ""
        raise ValueError(f"{prefix}stock_data 存在无法解析的 trade_date（source={source}）。")

    for c in ("open", "close", "high", "low"):
        out[c] = pd.to_numeric(out[c], errors="raise")
        if out[c].isna().any():
            prefix = f"{stock_code}: " if stock_code else ""
            bad = out.loc[out[c].isna(), ["trade_date", "stock_code"]].head(5).to_dict(orient="records")
            raise ValueError(f"{prefix}stock_data 列 {c} 存在 NaN（示例：{bad}）：{source}")

    out = out.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    if isinstance(out["direction"].dtype, pd.CategoricalDtype):
        out["direction"] = out["direction"].astype(object)
    out["direction"] = out["direction"].fillna("")
    base_cols = ["trade_date", "stock_code", "open", "close", "high", "low", "direction"]
    if "volume" in out.columns:
        base_cols.append("volume")
    out = out[base_cols]
    if out.empty:
        prefix = f"{stock_code}: " if stock_code else ""
        raise ValueError(f"{prefix}stock_data 为空（标准化后为空，source={source}）。")
    maybe_validate_price_frame(out, source=f"normalize_price_frame:{source or 'unknown'}")
    return out


def normalize_trade_output(df: pd.DataFrame, *, sort_spec: object) -> pd.DataFrame:
    """Normalize trade_function output and validate required columns."""
    out = normalize_signal_frame(df)

    signal_cols = {"buy_signal_raw", "sell_signal_raw", "buy_signal", "sell_signal"}
    for col in list(out.columns):
        low = str(col).lower()
        if low in signal_cols and col != low:
            if low in out.columns:
                out = out.drop(columns=[col])
            else:
                out = out.rename(columns={col: low})

    raw_missing = {"buy_signal_raw", "sell_signal_raw"} - set(out.columns)
    if raw_missing:
        raise KeyError("trade_function output missing buy_signal_raw/sell_signal_raw")

    cols = _extract_sort_columns(sort_spec)
    missing = [c for c in cols if c not in out.columns]
    if missing:
        raise KeyError(f"trade_function output missing sort_spec columns: {missing}")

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
                print(f"[WARN] {msg}")
    except Exception:
        # 配置或元信息不可用时忽略
        pass

    return out
