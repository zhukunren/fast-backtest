from __future__ import annotations

import pandas as pd


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    df.columns = df.columns.astype(str).str.lower()
    if "ts_code" in df.columns and "stock_code" not in df.columns:
        df = df.rename(columns={"ts_code": "stock_code"})
    if "vol" in df.columns and "volume" not in df.columns:
        df = df.rename(columns={"vol": "volume"})
    return df


def parse_trade_date(df: pd.DataFrame) -> pd.DataFrame:
    date_col = None
    for c in ("trade_date", "date", "datetime"):
        if c in df.columns:
            date_col = c
            break

    if date_col is not None:
        df[date_col] = pd.to_datetime(df[date_col], errors="raise").dt.normalize()
        if df[date_col].isna().any():
            bad = df.loc[df[date_col].isna()].head(5).to_dict(orient="records")
            raise ValueError(f"{date_col} has invalid dates: {bad}")
        df["trade_date"] = df[date_col]
    else:
        df = df.reset_index(drop=False)
        idx_col = df.columns[0]
        df["trade_date"] = pd.to_datetime(df[idx_col], errors="raise").dt.normalize()
        if df["trade_date"].isna().any():
            bad = df.loc[df["trade_date"].isna()].head(5).to_dict(orient="records")
            raise ValueError(f"index dates invalid: {bad}")
        df = df.drop(columns=[idx_col])

    return df


def validate_required_columns(df: pd.DataFrame) -> None:
    required = ["open", "high", "low", "close", "volume", "stock_code"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"missing required columns: {missing}")

    for c in ("open", "high", "low", "close", "volume"):
        df[c] = pd.to_numeric(df[c], errors="raise")
        if df[c].isna().any():
            bad = df.loc[df[c].isna(), ["trade_date", "stock_code"]].head(5).to_dict(orient="records")
            raise ValueError(f"{c} contains NaN: {bad}")

    if df["stock_code"].isna().any() or (df["stock_code"].astype(str).str.strip() == "").any():
        bad = df.loc[
            df["stock_code"].isna() | (df["stock_code"].astype(str).str.strip() == ""),
            ["trade_date", "stock_code"],
        ].head(5)
        raise ValueError(f"stock_code contains empty values: {bad.to_dict(orient='records')}")


def validate_no_duplicate_dates(df: pd.DataFrame) -> None:
    dup_mask = df["trade_date"].duplicated(keep=False)
    if dup_mask.any():
        sample = df.loc[dup_mask, "trade_date"].head(10).astype(str).tolist()
        raise ValueError(f"trade_date has duplicates: {sample}")


def validate_sort_spec_columns(df: pd.DataFrame, sort_spec: object) -> None:
    if sort_spec is None:
        raise ValueError("sort_spec is required")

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
        raise ValueError("sort_spec resolves to empty columns")

    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise ValueError(f"sort_spec columns missing: {missing}")


def align_timing_signal(timing_ok: pd.Series, df: pd.DataFrame) -> pd.Series:
    if not isinstance(timing_ok, pd.Series):
        timing_ok = pd.Series(timing_ok, index=df.index)

    if not timing_ok.index.equals(df.index):
        if isinstance(timing_ok.index, pd.DatetimeIndex) and "trade_date" in df.columns:
            timing_ok = timing_ok[~timing_ok.index.duplicated(keep="last")]
            timing_ok = pd.Series(df["trade_date"].map(timing_ok), index=df.index)
        elif len(timing_ok) == len(df):
            timing_ok = timing_ok.reset_index(drop=True)
            timing_ok.index = df.index
        else:
            raise ValueError(
                "timing_ok must align with df: "
                f"len(timing_ok)={len(timing_ok)} len(df)={len(df)}"
            )

    return timing_ok.fillna(False).astype(bool)
