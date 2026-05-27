from __future__ import annotations

import importlib
import re
from functools import lru_cache
from types import ModuleType
from typing import Iterable

import pandas as pd

from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
)

from .registry import FactorRegistry


@lru_cache(maxsize=1)
def _load_factors_module():
    return importlib.import_module("projects.factor_research.factors")


@lru_cache(maxsize=None)
def _load_factors_attr(name: str):
    attr = getattr(_load_factors_module(), name, None)
    if not callable(attr):
        raise RuntimeError(f"projects.factor_research.factors.{name} 不可用。")
    return attr


def _sanitize_factor_column_name(raw_name: str) -> str:
    cleaned = re.sub(r"[^0-9a-zA-Z_]+", "_", str(raw_name or "").strip()).strip("_").lower()
    return cleaned or "factor_score"


def _resolve_factor_module(factor_ref: str | ModuleType) -> ModuleType:
    if isinstance(factor_ref, ModuleType):
        return factor_ref
    load_factor = _load_factors_attr("load_factor")
    return load_factor(str(factor_ref))


def _normalize_base_frame(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out = normalize_columns(out)
    out = parse_trade_date(out)
    out = out.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    if "stock_code" in out.columns:
        out["stock_code"] = out["stock_code"].astype(str).str.strip().str.upper()
    return out


def attach_factor_module(
    df: pd.DataFrame,
    factor_ref: str | ModuleType,
    *,
    output_col: str | None = None,
    factor_col: str = "factor_score",
    overwrite: bool = False,
) -> pd.DataFrame:
    get_factor_meta = _load_factors_attr("get_factor_meta")
    apply_factor_module = _load_factors_attr("apply_factor_module")
    base_df = _normalize_base_frame(df)
    module = _resolve_factor_module(factor_ref)
    meta = get_factor_meta(module)
    target_col = str(output_col or _sanitize_factor_column_name(meta.name)).strip() or factor_col
    if not overwrite and target_col in base_df.columns:
        raise ValueError(f"目标因子列已存在: {target_col}")

    factor_df = apply_factor_module(module, base_df, factor_col=factor_col)
    merge_keys = ["trade_date"]
    if "stock_code" in base_df.columns and "stock_code" in factor_df.columns:
        merge_keys.append("stock_code")

    attach_cols: list[str] = []
    for col in factor_df.columns:
        if col in merge_keys:
            continue
        if col == factor_col or col not in base_df.columns:
            attach_cols.append(col)
    if factor_col not in attach_cols:
        attach_cols.insert(0, factor_col)

    merged_factor_df = factor_df.loc[:, [*merge_keys, *attach_cols]].copy()
    merged_factor_df.rename(columns={factor_col: target_col}, inplace=True)

    base_df["__factor_row_order__"] = range(len(base_df))
    merged = base_df.merge(
        merged_factor_df,
        on=merge_keys,
        how="left",
        sort=False,
    )
    merged = merged.sort_values("__factor_row_order__", kind="mergesort").reset_index(drop=True)
    return merged.drop(columns=["__factor_row_order__"])


def attach_factor_modules(
    df: pd.DataFrame,
    factor_refs: Iterable[str | ModuleType | tuple[str, str | ModuleType]],
    *,
    factor_col: str = "factor_score",
    overwrite: bool = False,
) -> pd.DataFrame:
    out = df.copy()
    for item in factor_refs:
        output_col = None
        factor_ref = item
        if isinstance(item, tuple) and len(item) == 2:
            output_col = str(item[0])
            factor_ref = item[1]
        out = attach_factor_module(
            out,
            factor_ref,
            output_col=output_col,
            factor_col=factor_col,
            overwrite=overwrite,
        )
    return out


def attach_registered_factors(
    df: pd.DataFrame,
    *,
    registry: FactorRegistry | None = None,
    factor_refs: Iterable[str] | None = None,
    limit: int = 0,
    prefix: str = "approved_factor_",
    factor_col: str = "factor_score",
    overwrite: bool = False,
) -> pd.DataFrame:
    registry = registry or FactorRegistry.from_config()
    refs = [str(item).strip() for item in (factor_refs or registry.load_approved_factor_refs()) if str(item).strip()]
    if int(limit) > 0:
        refs = refs[: int(limit)]
    if not refs:
        return _normalize_base_frame(df)

    if prefix:
        attach_specs = [(f"{prefix}{idx + 1}", ref) for idx, ref in enumerate(refs)]
    else:
        attach_specs = refs
    return attach_factor_modules(
        df,
        attach_specs,
        factor_col=factor_col,
        overwrite=overwrite,
    )

