"""Panel-only cross-sectional market feature transforms.

The batch engine computes feature columns on one complete panel, then applies
declared ranks and date-level aggregates in this module. There is deliberately
no per-stock feature builder or signal attachment API here.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import time

import pandas as pd

from core.constants import COL_STOCK_CODE, COL_TRADE_DATE
from core.dataframe_utils import parse_trade_date
from core.exceptions import DataValidationError, StrategyError
from core.logging import log_info
from strategies.spec import MarketAggregateSpec, MarketRankSpec


@dataclass(frozen=True)
class MarketRankStore:
    """Panel rank values split by stock for the final panel merge."""

    frames_by_stock: dict[str, pd.DataFrame]
    rank_specs: tuple[MarketRankSpec, ...]
    feature_cols: tuple[str, ...]
    rank_output_cols: tuple[str, ...]
    merge_value_cols: tuple[str, ...]
    row_count: int
    stock_count: int
    date_count: int
    aggregate_specs: tuple[MarketAggregateSpec, ...] = ()
    aggregate_output_cols: tuple[str, ...] = ()
    passthrough_cols: tuple[str, ...] = ()
    aggregate_source_cols: tuple[str, ...] = ()
    diagnostics: dict[str, object] = field(default_factory=dict)


def _normalize_stock_code(value: object) -> str:
    return str(value or "").strip().upper()


def _normalize_stock_code_list(values: list[str] | tuple[str, ...]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        code = _normalize_stock_code(value)
        if code and code not in seen:
            seen.add(code)
            result.append(code)
    return result


def market_features_enabled(spec: object | None) -> bool:
    return bool(getattr(spec, "use_market_features", False))


def _rank_output_cols(specs: tuple[MarketRankSpec, ...]) -> tuple[str, ...]:
    result: list[str] = []
    seen: set[str] = set()
    for item in specs:
        for name in (item.rank_col, item.pct_col, item.count_col):
            key = str(name).casefold()
            if key not in seen:
                seen.add(key)
                result.append(str(name))
    return tuple(result)


def _aggregate_output_cols(specs: tuple[MarketAggregateSpec, ...]) -> tuple[str, ...]:
    result: list[str] = []
    seen: set[str] = set()
    for item in specs:
        name = str(item.output_col)
        key = name.casefold()
        if key not in seen:
            seen.add(key)
            result.append(name)
    return tuple(result)


def _unique_columns(values) -> tuple[str, ...]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        name = str(value).strip()
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            result.append(name)
    return tuple(result)


def _coerce_rank_spec(raw: object, *, index: int) -> MarketRankSpec:
    if isinstance(raw, MarketRankSpec):
        return raw
    getter = raw.get if isinstance(raw, dict) else lambda name, default=None: getattr(raw, name, default)
    required = ("feature_col", "rank_col", "pct_col", "count_col", "ascending")
    missing = [
        name
        for name in required
        if getter(name, None) is None or not str(getter(name, "")).strip()
    ]
    if missing:
        raise StrategyError(f"market_rank_specs[{index}] 缺少字段: {missing}")
    ascending_raw = getter("ascending")
    if isinstance(ascending_raw, bool):
        ascending = ascending_raw
    else:
        token = str(ascending_raw).strip().casefold()
        if token in {"1", "true", "yes", "y", "on"}:
            ascending = True
        elif token in {"0", "false", "no", "n", "off"}:
            ascending = False
        else:
            raise StrategyError(
                f"market_rank_specs[{index}].ascending 无法解析为 bool: {ascending_raw!r}"
            )
    return MarketRankSpec(
        feature_col=str(getter("feature_col")).strip(),
        rank_col=str(getter("rank_col")).strip(),
        pct_col=str(getter("pct_col")).strip(),
        count_col=str(getter("count_col")).strip(),
        ascending=ascending,
    )


def _coerce_aggregate_spec(raw: object, *, index: int) -> MarketAggregateSpec:
    if isinstance(raw, MarketAggregateSpec):
        return raw
    getter = raw.get if isinstance(raw, dict) else lambda name, default=None: getattr(raw, name, default)
    required = ("source_col", "output_col", "agg")
    missing = [
        name
        for name in required
        if getter(name, None) is None or not str(getter(name, "")).strip()
    ]
    if missing:
        raise StrategyError(f"market_aggregate_specs[{index}] 缺少字段: {missing}")
    agg = str(getter("agg")).strip().casefold()
    if agg not in {"mean", "sum", "median", "count", "min", "max", "std"}:
        raise StrategyError(f"market_aggregate_specs[{index}].agg 不支持: {agg!r}")
    return MarketAggregateSpec(
        source_col=str(getter("source_col")).strip(),
        output_col=str(getter("output_col")).strip(),
        agg=agg,
    )


def _resolve_market_rank_config(spec: object):
    raw_ranks = getattr(spec, "market_rank_specs", ()) or ()
    raw_aggregates = getattr(spec, "market_aggregate_specs", ()) or ()
    if not isinstance(raw_ranks, (list, tuple)):
        raise StrategyError("panel market features require market_rank_specs to be a list/tuple")
    if not isinstance(raw_aggregates, (list, tuple)):
        raise StrategyError("panel market features require market_aggregate_specs to be a list/tuple")
    ranks = tuple(_coerce_rank_spec(item, index=i) for i, item in enumerate(raw_ranks))
    aggregates = tuple(
        _coerce_aggregate_spec(item, index=i) for i, item in enumerate(raw_aggregates)
    )
    if not ranks and not aggregates:
        raise StrategyError(
            "use_market_features=True requires market_rank_specs or market_aggregate_specs"
        )
    raw_passthrough = getattr(spec, "market_feature_passthrough_cols", ()) or ()
    if isinstance(raw_passthrough, str):
        passthrough = _unique_columns(raw_passthrough.split(","))
    else:
        passthrough = _unique_columns(raw_passthrough)
    feature_cols = _unique_columns(item.feature_col for item in ranks)
    aggregate_source_cols = _unique_columns(item.source_col for item in aggregates)
    source_cols = _unique_columns((*feature_cols, *aggregate_source_cols))
    rank_outputs = _rank_output_cols(ranks)
    aggregate_outputs = _aggregate_output_cols(aggregates)
    merge_values = _unique_columns(
        (
            *source_cols,
            *(name for name in passthrough if name not in {COL_TRADE_DATE, COL_STOCK_CODE}),
            *rank_outputs,
            *aggregate_outputs,
        )
    )
    return (
        ranks,
        aggregates,
        feature_cols,
        aggregate_source_cols,
        passthrough,
        rank_outputs,
        aggregate_outputs,
        merge_values,
    )


def _compute_market_ranks(
    feature_panel: pd.DataFrame,
    *,
    rank_specs: tuple[MarketRankSpec, ...],
    aggregate_specs: tuple[MarketAggregateSpec, ...],
    passthrough_cols: tuple[str, ...],
) -> pd.DataFrame:
    feature_cols = _unique_columns(item.feature_col for item in rank_specs)
    aggregate_source_cols = _unique_columns(item.source_col for item in aggregate_specs)
    rank_outputs = _rank_output_cols(rank_specs)
    aggregate_outputs = _aggregate_output_cols(aggregate_specs)
    source_cols = _unique_columns((*feature_cols, *aggregate_source_cols))
    passthrough = tuple(
        name
        for name in passthrough_cols
        if name not in {COL_TRADE_DATE, COL_STOCK_CODE, *source_cols}
    )
    base_cols = [COL_TRADE_DATE, COL_STOCK_CODE, *source_cols, *passthrough]
    if feature_panel.empty:
        return pd.DataFrame(columns=[*base_cols, *rank_outputs, *aggregate_outputs])

    base = (
        feature_panel.loc[:, base_cols]
        .sort_values([COL_TRADE_DATE, COL_STOCK_CODE], kind="mergesort")
        .drop_duplicates([COL_TRADE_DATE, COL_STOCK_CODE], keep="last")
        .reset_index(drop=True)
    )
    for item in rank_specs:
        part = base.loc[
            base[item.feature_col].notna(),
            [COL_TRADE_DATE, COL_STOCK_CODE, item.feature_col],
        ].copy()
        if part.empty:
            base[item.rank_col] = math.nan
            base[item.pct_col] = math.nan
            base[item.count_col] = math.nan
            continue
        part = part.sort_values(
            [COL_TRADE_DATE, item.feature_col, COL_STOCK_CODE],
            ascending=[True, bool(item.ascending), True],
            kind="mergesort",
        ).reset_index(drop=True)
        grouped = part.groupby(COL_TRADE_DATE, sort=False)
        counts = grouped[COL_STOCK_CODE].transform("size").astype("int64")
        ranks = grouped.cumcount().astype("int64") + 1
        part[item.rank_col] = ranks
        part[item.count_col] = counts
        part[item.pct_col] = (ranks / counts).where(counts > 0, math.nan)
        base = base.merge(
            part.loc[:, [COL_TRADE_DATE, COL_STOCK_CODE, item.rank_col, item.pct_col, item.count_col]],
            on=[COL_TRADE_DATE, COL_STOCK_CODE],
            how="left",
            sort=False,
            validate="one_to_one",
        )

    for item in aggregate_specs:
        source = pd.to_numeric(base[item.source_col], errors="coerce")
        grouped = source.groupby(base[COL_TRADE_DATE], sort=False)
        if item.agg == "mean":
            values = grouped.transform("mean")
        elif item.agg == "sum":
            values = grouped.transform("sum")
        elif item.agg == "median":
            values = grouped.transform("median")
        elif item.agg == "count":
            values = grouped.transform("count")
        elif item.agg == "min":
            values = grouped.transform("min")
        elif item.agg == "max":
            values = grouped.transform("max")
        else:
            values = grouped.transform("std")
        base[item.output_col] = values
    return base.loc[:, [*base_cols, *rank_outputs, *aggregate_outputs]].copy()


def _split_by_stock(
    rank_panel: pd.DataFrame,
    *,
    merge_value_cols: tuple[str, ...],
) -> dict[str, pd.DataFrame]:
    frames: dict[str, pd.DataFrame] = {}
    for code, group in rank_panel.groupby(COL_STOCK_CODE, sort=False):
        normalized = _normalize_stock_code(code)
        frames[normalized] = group.loc[
            :, [COL_TRADE_DATE, COL_STOCK_CODE, *merge_value_cols]
        ].sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    return frames


def build_market_rank_store_from_feature_panel(
    *,
    feature_panel: pd.DataFrame,
    stock_code_list: list[str] | tuple[str, ...],
    spec: object,
) -> MarketRankStore | None:
    """Compute all declared cross-sectional values from one feature panel."""
    if not market_features_enabled(spec) or feature_panel is None or feature_panel.empty:
        return None
    (
        rank_specs,
        aggregate_specs,
        feature_cols,
        aggregate_source_cols,
        passthrough_cols,
        rank_output_cols,
        aggregate_output_cols,
        merge_value_cols,
    ) = _resolve_market_rank_config(spec)
    source_cols = _unique_columns((*feature_cols, *aggregate_source_cols))
    required = [COL_TRADE_DATE, COL_STOCK_CODE, *source_cols]
    required.extend(
        name for name in passthrough_cols if name not in {COL_TRADE_DATE, COL_STOCK_CODE, *source_cols}
    )
    missing = [name for name in required if name not in feature_panel.columns]
    if missing:
        raise DataValidationError(
            f"build_panel_features(panel) 缺少市场特征列: {missing}"
        )

    started = time.perf_counter()
    allowed = set(_normalize_stock_code_list(stock_code_list))
    work = feature_panel.loc[:, required].copy()
    work = parse_trade_date(work)
    work[COL_STOCK_CODE] = work[COL_STOCK_CODE].map(_normalize_stock_code)
    if allowed:
        work = work.loc[work[COL_STOCK_CODE].isin(allowed)].copy()
    for name in source_cols:
        work[name] = pd.to_numeric(work[name], errors="coerce")
    if not aggregate_source_cols:
        work = work.loc[work.loc[:, list(source_cols)].notna().any(axis=1)].copy()
    if work.empty:
        return None
    work = work.sort_values([COL_TRADE_DATE, COL_STOCK_CODE], kind="mergesort").reset_index(drop=True)
    duplicate = work.duplicated([COL_TRADE_DATE, COL_STOCK_CODE], keep=False)
    if bool(duplicate.any()):
        sample = work.loc[duplicate, [COL_TRADE_DATE, COL_STOCK_CODE]].head(5)
        raise DataValidationError(
            f"panel market features contain duplicate keys: {sample.to_dict(orient='records')}"
        )

    rank_panel = _compute_market_ranks(
        work,
        rank_specs=rank_specs,
        aggregate_specs=aggregate_specs,
        passthrough_cols=passthrough_cols,
    )
    frames = _split_by_stock(rank_panel, merge_value_cols=merge_value_cols)
    elapsed = time.perf_counter() - started
    log_info(
        "panel_market_features "
        f"rows={len(rank_panel)} stocks={len(frames)} "
        f"dates={rank_panel[COL_TRADE_DATE].nunique()} elapsed_sec={elapsed:.3f}"
    )
    return MarketRankStore(
        frames_by_stock=frames,
        rank_specs=rank_specs,
        aggregate_specs=aggregate_specs,
        feature_cols=feature_cols,
        aggregate_source_cols=aggregate_source_cols,
        passthrough_cols=passthrough_cols,
        rank_output_cols=rank_output_cols,
        aggregate_output_cols=aggregate_output_cols,
        merge_value_cols=merge_value_cols,
        row_count=int(len(rank_panel)),
        stock_count=int(len(frames)),
        date_count=int(rank_panel[COL_TRADE_DATE].nunique()),
        diagnostics={"source": "feature_panel", "elapsed_sec": round(elapsed, 6)},
    )


def attach_market_rank_columns_to_panel(
    panel: pd.DataFrame,
    *,
    rank_store: MarketRankStore | None,
) -> pd.DataFrame:
    """Merge computed values back without changing panel row order or prices."""
    if rank_store is None or panel is None or panel.empty:
        return panel
    rank_frames = [
        frame
        for code in sorted(rank_store.frames_by_stock, key=str.casefold)
        if isinstance((frame := rank_store.frames_by_stock.get(code)), pd.DataFrame)
        and not frame.empty
    ]
    if not rank_frames:
        return panel
    rank_panel = pd.concat(rank_frames, ignore_index=True)
    rank_panel = parse_trade_date(rank_panel)
    rank_panel[COL_STOCK_CODE] = rank_panel[COL_STOCK_CODE].map(_normalize_stock_code)

    out = parse_trade_date(panel.copy())
    if COL_STOCK_CODE not in out.columns:
        raise DataValidationError("panel market feature merge requires stock_code")
    out[COL_STOCK_CODE] = out[COL_STOCK_CODE].map(_normalize_stock_code)
    value_cols = [
        name
        for name in rank_store.merge_value_cols
        if name not in {COL_TRADE_DATE, COL_STOCK_CODE} and name in rank_panel.columns
    ]
    drop_cols = [name for name in value_cols if name in out.columns]
    if drop_cols:
        out = out.drop(columns=drop_cols)
    out["__panel_market_row_order__"] = range(len(out))
    merged = out.merge(
        rank_panel.loc[:, [COL_TRADE_DATE, COL_STOCK_CODE, *value_cols]],
        on=[COL_TRADE_DATE, COL_STOCK_CODE],
        how="left",
        sort=False,
        validate="one_to_one",
    )
    return merged.sort_values("__panel_market_row_order__", kind="mergesort").drop(
        columns=["__panel_market_row_order__"]
    ).reset_index(drop=True)


__all__ = [
    "MarketRankStore",
    "attach_market_rank_columns_to_panel",
    "build_market_rank_store_from_feature_panel",
    "market_features_enabled",
]
