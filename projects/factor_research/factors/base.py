from __future__ import annotations

from dataclasses import dataclass
from types import ModuleType

import pandas as pd

from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
)

_ALLOWED_DIRECTIONS = {"higher_better", "lower_better"}


@dataclass(frozen=True)
class FactorMeta:
    name: str
    direction: str = "higher_better"
    horizons: tuple[int, ...] = (1, 5, 10, 20)
    universe: str = "a_share"
    tags: tuple[str, ...] = ()
    description: str = ""


def normalize_factor_meta(raw_meta: object, module_name: str) -> FactorMeta:
    if not isinstance(raw_meta, dict):
        raise ValueError(f"{module_name} 的 FACTOR_META 必须是 dict")

    name = str(raw_meta.get("name") or module_name).strip()
    if not name:
        raise ValueError("FACTOR_META.name 不能为空")

    direction = str(raw_meta.get("direction") or "higher_better").strip().lower()
    if direction not in _ALLOWED_DIRECTIONS:
        raise ValueError(f"FACTOR_META.direction 非法: {direction!r}")

    raw_horizons = raw_meta.get("horizons") or (1, 5, 10, 20)
    horizons: list[int] = []
    if isinstance(raw_horizons, (list, tuple)):
        for item in raw_horizons:
            try:
                value = int(item)
            except Exception:
                continue
            if value > 0:
                horizons.append(value)
    if not horizons:
        horizons = [1, 5, 10, 20]

    universe = str(raw_meta.get("universe") or "a_share").strip() or "a_share"
    raw_tags = raw_meta.get("tags") or ()
    tags: list[str] = []
    if isinstance(raw_tags, (list, tuple)):
        for item in raw_tags:
            text = str(item or "").strip()
            if text and text not in tags:
                tags.append(text)
    description = str(raw_meta.get("description") or "").strip()

    return FactorMeta(
        name=name,
        direction=direction,
        horizons=tuple(sorted(set(horizons))),
        universe=universe,
        tags=tuple(tags),
        description=description,
    )


def ensure_factor_frame(
    df: pd.DataFrame,
    *,
    factor_col: str = "factor_score",
    input_df: pd.DataFrame | None = None,
) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame):
        raise ValueError("build_factor 必须返回 pandas.DataFrame")

    out = df.copy()
    out = normalize_columns(out)
    out = parse_trade_date(out)
    out = out.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    if input_df is not None and "stock_code" not in out.columns and "stock_code" in input_df.columns:
        out["stock_code"] = input_df["stock_code"].astype(str).to_numpy()
    validate_no_duplicate_dates(out)

    if factor_col not in out.columns:
        raise ValueError(f"因子输出缺少列: {factor_col}")
    out[factor_col] = pd.to_numeric(out[factor_col], errors="coerce")
    if int(out[factor_col].notna().sum()) <= 0:
        raise ValueError(f"因子输出列 {factor_col} 全为 NaN")
    return out


def apply_factor_module(
    module: ModuleType,
    df: pd.DataFrame,
    *,
    factor_col: str = "factor_score",
) -> pd.DataFrame:
    build_factor = getattr(module, "build_factor", None)
    if not callable(build_factor):
        raise ValueError(f"{getattr(module, '__name__', '<factor>')} 缺少 build_factor(df)")
    out = build_factor(df.copy())
    return ensure_factor_frame(out, factor_col=factor_col, input_df=df)
