from __future__ import annotations

from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor, as_completed
import math
import os
import time
from typing import Callable

import pandas as pd

from core.constants import COL_STOCK_CODE, COL_TRADE_DATE
from core.dataframe_utils import normalize_columns, parse_trade_date
from core.exceptions import DataValidationError, StrategyError
from core.logging import log_info, log_warn
from core.strategy_spec import MarketAggregateSpec, MarketRankSpec

from .engine_one_stock_data import _is_expected_missing_data_error, _read_price_df


@dataclass(frozen=True)
class MarketRankStore:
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

    def get(self, stock_code: str) -> pd.DataFrame | None:
        return self.frames_by_stock.get(_normalize_stock_code(stock_code))


def _normalize_stock_code(value: object) -> str:
    return str(value or "").strip().upper()


def market_features_enabled(spec: object | None) -> bool:
    return bool(getattr(spec, "use_market_features", False))


def _normalize_price_frame(df: pd.DataFrame, *, stock_code: str) -> pd.DataFrame:
    out = normalize_columns(df.copy())
    out = parse_trade_date(out)
    if COL_STOCK_CODE not in out.columns:
        out[COL_STOCK_CODE] = stock_code
    out[COL_STOCK_CODE] = out[COL_STOCK_CODE].astype(str).str.strip().str.upper()
    out = out.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    if out[COL_TRADE_DATE].duplicated().any():
        dup = out.loc[out[COL_TRADE_DATE].duplicated(), [COL_TRADE_DATE]].head(5).to_dict(orient="records")
        raise DataValidationError(f"{stock_code}: market rank price frame trade_date 重复: {dup}")
    return out


def _normalize_feature_frame(
    feature_df: pd.DataFrame,
    *,
    stock_code: str,
    feature_cols: tuple[str, ...],
    aggregate_source_cols: tuple[str, ...] = (),
    passthrough_cols: tuple[str, ...] = (),
    preserve_empty_source_rows: bool = False,
) -> pd.DataFrame:
    source_cols = tuple(dict.fromkeys([*feature_cols, *aggregate_source_cols]))
    base_cols = [COL_TRADE_DATE, COL_STOCK_CODE, *source_cols]
    output_cols = base_cols + [col for col in passthrough_cols if col not in base_cols]
    if not isinstance(feature_df, pd.DataFrame) or feature_df.empty:
        return pd.DataFrame(columns=output_cols)
    out = feature_df.copy()
    if "ts_code" in out.columns and COL_STOCK_CODE not in out.columns:
        out = out.rename(columns={"ts_code": COL_STOCK_CODE})
    out = parse_trade_date(out)
    if COL_STOCK_CODE not in out.columns:
        out[COL_STOCK_CODE] = stock_code
    out[COL_STOCK_CODE] = out[COL_STOCK_CODE].astype(str).str.strip().str.upper()
    missing_features = [col for col in feature_cols if col not in out.columns]
    if missing_features:
        raise DataValidationError(f"{stock_code}: build_market_features 缺少 rank 源列 {missing_features!r}。")
    missing_aggregates = [col for col in aggregate_source_cols if col not in out.columns]
    if missing_aggregates:
        raise DataValidationError(
            f"{stock_code}: build_market_features 缺少 market_aggregate_specs 源列 {missing_aggregates!r}。"
        )
    missing_passthrough = [col for col in passthrough_cols if col not in out.columns]
    if missing_passthrough:
        raise DataValidationError(
            f"{stock_code}: build_market_features 缺少 market_feature_passthrough_cols: {missing_passthrough}"
        )
    for feature_col in source_cols:
        out[feature_col] = pd.to_numeric(out[feature_col], errors="coerce")
    if source_cols and not preserve_empty_source_rows:
        out = out.loc[out.loc[:, list(source_cols)].notna().any(axis=1), output_cols].copy()
    else:
        out = out.loc[:, output_cols].copy()
    if out.empty:
        return out
    out = out.sort_values([COL_TRADE_DATE, COL_STOCK_CODE], kind="mergesort").reset_index(drop=True)
    dup_mask = out.duplicated(subset=[COL_TRADE_DATE, COL_STOCK_CODE], keep=False)
    if dup_mask.any():
        sample = out.loc[dup_mask, [COL_TRADE_DATE, COL_STOCK_CODE]].head(5).to_dict(orient="records")
        raise DataValidationError(f"{stock_code}: build_market_features 存在重复 trade_date+stock_code: {sample}")
    return out


def _build_stock_feature_frame(
    stock_code: str,
    *,
    start_time_read: str,
    end_time_read: str,
    cfg,
    price_cache: object | None,
    build_market_features: Callable[[pd.DataFrame], pd.DataFrame],
    feature_cols: tuple[str, ...],
    aggregate_source_cols: tuple[str, ...] = (),
    passthrough_cols: tuple[str, ...] = (),
) -> tuple[pd.DataFrame | None, dict | None, dict[str, object] | None]:
    stock_start = time.perf_counter()
    try:
        price_df, read_sec = _read_price_df(
            stock_code=stock_code,
            start_time_read=start_time_read,
            end_time_read=end_time_read,
            cfg=cfg,
            price_cache=price_cache,
        )
        price_rows = int(len(price_df))

        normalize_price_start = time.perf_counter()
        price_df = _normalize_price_frame(price_df, stock_code=stock_code)
        normalize_price_sec = time.perf_counter() - normalize_price_start

        build_feature_start = time.perf_counter()
        feature_df = build_market_features(price_df)
        build_feature_sec = time.perf_counter() - build_feature_start

        normalize_feature_start = time.perf_counter()
        feature_df = _normalize_feature_frame(
            feature_df,
            stock_code=stock_code,
            feature_cols=feature_cols,
            aggregate_source_cols=aggregate_source_cols,
            passthrough_cols=passthrough_cols,
            preserve_empty_source_rows=bool(aggregate_source_cols),
        )
        normalize_feature_sec = time.perf_counter() - normalize_feature_start
        timing = {
            "stock_code": stock_code,
            "read_sec": float(read_sec),
            "normalize_price_sec": float(normalize_price_sec),
            "build_feature_sec": float(build_feature_sec),
            "normalize_feature_sec": float(normalize_feature_sec),
            "stock_total_sec": float(time.perf_counter() - stock_start),
            "price_rows": price_rows,
            "feature_rows": int(len(feature_df)),
        }
        return feature_df, None, timing
    except Exception as exc:
        if _is_expected_missing_data_error(exc):
            return (
                None,
                {"stock_code": stock_code, "reason": "read_fail", "error": str(exc)},
                {"stock_code": stock_code, "stock_total_sec": float(time.perf_counter() - stock_start)},
            )
        raise StrategyError(f"{stock_code}: build_market_features 执行失败: {exc}") from exc


def _compute_market_ranks(
    feature_panel: pd.DataFrame,
    *,
    rank_specs: tuple[MarketRankSpec, ...],
    aggregate_specs: tuple[MarketAggregateSpec, ...] = (),
    passthrough_cols: tuple[str, ...] = (),
) -> pd.DataFrame:
    feature_cols = tuple(dict.fromkeys(spec.feature_col for spec in rank_specs))
    aggregate_source_cols = tuple(dict.fromkeys(spec.source_col for spec in aggregate_specs))
    rank_output_cols = _rank_output_cols(rank_specs)
    aggregate_output_cols = _aggregate_output_cols(aggregate_specs)
    source_cols = tuple(dict.fromkeys([*feature_cols, *aggregate_source_cols]))
    base_output_cols = [
        COL_TRADE_DATE,
        COL_STOCK_CODE,
        *source_cols,
        *[col for col in passthrough_cols if col not in {COL_TRADE_DATE, COL_STOCK_CODE, *source_cols}],
    ]
    if feature_panel.empty:
        return pd.DataFrame(columns=[*base_output_cols, *rank_output_cols, *aggregate_output_cols])

    base = (
        feature_panel.loc[:, base_output_cols]
        .sort_values([COL_TRADE_DATE, COL_STOCK_CODE], kind="mergesort")
        .drop_duplicates(subset=[COL_TRADE_DATE, COL_STOCK_CODE], keep="last")
        .reset_index(drop=True)
    )
    for spec in rank_specs:
        part = base.loc[
            base[spec.feature_col].notna(),
            [COL_TRADE_DATE, COL_STOCK_CODE, spec.feature_col],
        ].copy()
        if part.empty:
            base[spec.rank_col] = math.nan
            base[spec.pct_col] = math.nan
            base[spec.count_col] = math.nan
            continue
        part = part.sort_values(
            [COL_TRADE_DATE, spec.feature_col, COL_STOCK_CODE],
            ascending=[True, bool(spec.ascending), True],
            kind="mergesort",
        ).reset_index(drop=True)
        grouped = part.groupby(COL_TRADE_DATE, sort=False)
        counts = grouped[COL_STOCK_CODE].transform("size").astype("int64")
        ranks = grouped.cumcount().astype("int64") + 1
        part[spec.rank_col] = ranks
        part[spec.count_col] = counts
        pct = ranks.astype("float64") / counts.astype("float64")
        part[spec.pct_col] = pct.where(counts > 0, math.nan)
        base = base.merge(
            part.loc[:, [COL_TRADE_DATE, COL_STOCK_CODE, spec.rank_col, spec.pct_col, spec.count_col]],
            on=[COL_TRADE_DATE, COL_STOCK_CODE],
            how="left",
            sort=False,
        )
    if aggregate_specs:
        aggregate_map: dict[str, pd.Series] = {}
        grouped = base.groupby(COL_TRADE_DATE, sort=False)
        for spec in aggregate_specs:
            source = pd.to_numeric(base[spec.source_col], errors="coerce")
            source_by_date = source.groupby(base[COL_TRADE_DATE], sort=False)
            if spec.agg == "mean":
                values = source_by_date.transform("mean")
            elif spec.agg == "sum":
                values = source_by_date.transform("sum")
            elif spec.agg == "median":
                values = source_by_date.transform("median")
            elif spec.agg == "count":
                values = source_by_date.transform("count")
            elif spec.agg == "min":
                values = source_by_date.transform("min")
            elif spec.agg == "max":
                values = source_by_date.transform("max")
            elif spec.agg == "std":
                values = source_by_date.transform("std")
            else:
                raise StrategyError(f"unsupported market aggregate agg: {spec.agg!r}")
            aggregate_map[spec.output_col] = values
        for col, values in aggregate_map.items():
            base[col] = values
    return base.loc[:, [*base_output_cols, *rank_output_cols, *aggregate_output_cols]].copy()


def _split_rank_panel_by_stock(
    rank_panel: pd.DataFrame,
    *,
    feature_cols: tuple[str, ...],
    rank_output_cols: tuple[str, ...],
    aggregate_source_cols: tuple[str, ...] = (),
    aggregate_output_cols: tuple[str, ...] = (),
    passthrough_cols: tuple[str, ...] = (),
) -> dict[str, pd.DataFrame]:
    frames: dict[str, pd.DataFrame] = {}
    if rank_panel.empty:
        return frames
    source_cols = tuple(dict.fromkeys([*feature_cols, *aggregate_source_cols]))
    cols = [
        COL_TRADE_DATE,
        *source_cols,
        *[col for col in passthrough_cols if col not in {COL_TRADE_DATE, COL_STOCK_CODE, *source_cols}],
        *rank_output_cols,
        *aggregate_output_cols,
    ]
    for code, group in rank_panel.groupby(COL_STOCK_CODE, sort=False):
        key = _normalize_stock_code(code)
        frames[key] = group.loc[:, cols].sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    return frames


def _round_sec(value: object) -> float:
    return round(float(value or 0.0), 6)


def _resolve_market_rank_n_jobs(cfg, stock_count: int, *, price_cache: object | None = None) -> int:
    raw = os.environ.get("MARKET_RANK_N_JOBS")
    if raw is not None and str(raw).strip():
        token = str(raw).strip().lower()
        if token == "auto":
            resolved = os.cpu_count() or 1
        else:
            try:
                resolved = int(token)
            except Exception:
                resolved = 1
        return max(1, min(int(resolved), max(1, int(stock_count or 1))))

    return 1


def _rank_output_cols(rank_specs: tuple[MarketRankSpec, ...]) -> tuple[str, ...]:
    cols: list[str] = []
    seen: set[str] = set()
    for item in rank_specs:
        for col in (item.rank_col, item.pct_col, item.count_col):
            key = str(col).casefold()
            if key in seen:
                continue
            seen.add(key)
            cols.append(str(col))
    return tuple(cols)


def _aggregate_output_cols(aggregate_specs: tuple[MarketAggregateSpec, ...]) -> tuple[str, ...]:
    cols: list[str] = []
    seen: set[str] = set()
    for item in aggregate_specs:
        key = str(item.output_col).casefold()
        if key in seen:
            continue
        seen.add(key)
        cols.append(str(item.output_col))
    return tuple(cols)


def _feature_cols(rank_specs: tuple[MarketRankSpec, ...]) -> tuple[str, ...]:
    cols: list[str] = []
    seen: set[str] = set()
    for item in rank_specs:
        key = str(item.feature_col).casefold()
        if key in seen:
            continue
        seen.add(key)
        cols.append(str(item.feature_col))
    return tuple(cols)


def _aggregate_source_cols(aggregate_specs: tuple[MarketAggregateSpec, ...]) -> tuple[str, ...]:
    cols: list[str] = []
    seen: set[str] = set()
    for item in aggregate_specs:
        key = str(item.source_col).casefold()
        if key in seen:
            continue
        seen.add(key)
        cols.append(str(item.source_col))
    return tuple(cols)


def _coerce_rank_spec(raw: object, *, index: int) -> MarketRankSpec:
    if isinstance(raw, MarketRankSpec):
        return raw
    if isinstance(raw, dict):
        getter = raw.get
    else:
        def getter(name, default=None):
            return getattr(raw, name, default)
    required = ("feature_col", "rank_col", "pct_col", "count_col", "ascending")
    missing = [name for name in required if getter(name, None) is None or str(getter(name, "")).strip() == ""]
    if missing:
        raise StrategyError(f"market_rank_specs[{index}] 缺少字段: {missing}")
    ascending_raw = getter("ascending")
    if isinstance(ascending_raw, bool):
        ascending = ascending_raw
    else:
        token = str(ascending_raw).strip().lower()
        if token in {"1", "true", "yes", "y", "on"}:
            ascending = True
        elif token in {"0", "false", "no", "n", "off"}:
            ascending = False
        else:
            raise StrategyError(f"market_rank_specs[{index}].ascending 无法解析为 bool: {ascending_raw!r}")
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
    if isinstance(raw, dict):
        getter = raw.get
    else:
        def getter(name, default=None):
            return getattr(raw, name, default)
    required = ("source_col", "output_col", "agg")
    missing = [name for name in required if getter(name, None) is None or str(getter(name, "")).strip() == ""]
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


def _resolve_market_rank_config(
    spec: object,
) -> tuple[
    tuple[MarketRankSpec, ...],
    tuple[MarketAggregateSpec, ...],
    tuple[str, ...],
    tuple[str, ...],
    tuple[str, ...],
    tuple[str, ...],
    tuple[str, ...],
    tuple[str, ...],
]:
    raw_rank_specs = getattr(spec, "market_rank_specs", ()) or ()
    raw_aggregate_specs = getattr(spec, "market_aggregate_specs", ()) or ()
    if not isinstance(raw_rank_specs, (list, tuple)):
        raise StrategyError("use_market_features=True 时，market_rank_specs 必须是 list/tuple。")
    if not isinstance(raw_aggregate_specs, (list, tuple)):
        raise StrategyError("use_market_features=True 时，market_aggregate_specs 必须是 list/tuple。")
    rank_specs = tuple(_coerce_rank_spec(item, index=idx) for idx, item in enumerate(raw_rank_specs))
    aggregate_specs = tuple(_coerce_aggregate_spec(item, index=idx) for idx, item in enumerate(raw_aggregate_specs))
    if not rank_specs and not aggregate_specs:
        raise StrategyError("use_market_features=True 时，market_rank_specs 或 market_aggregate_specs 不能为空。")
    raw_passthrough_cols = getattr(spec, "market_feature_passthrough_cols", ()) or ()
    if isinstance(raw_passthrough_cols, str):
        passthrough_cols = tuple(item.strip() for item in raw_passthrough_cols.split(",") if item.strip())
    else:
        passthrough_cols = tuple(str(item).strip() for item in raw_passthrough_cols if str(item).strip())
    feature_cols = _feature_cols(rank_specs)
    aggregate_source_cols = _aggregate_source_cols(aggregate_specs)
    source_cols = tuple(dict.fromkeys([*feature_cols, *aggregate_source_cols]))
    rank_output_cols = _rank_output_cols(rank_specs)
    aggregate_output_cols = _aggregate_output_cols(aggregate_specs)
    merge_value_cols = tuple(
        dict.fromkeys(
            [
                *source_cols,
                *[col for col in passthrough_cols if col not in {COL_TRADE_DATE, COL_STOCK_CODE, *source_cols}],
                *rank_output_cols,
                *aggregate_output_cols,
            ]
        )
    )
    return (
        rank_specs,
        aggregate_specs,
        feature_cols,
        aggregate_source_cols,
        passthrough_cols,
        rank_output_cols,
        aggregate_output_cols,
        merge_value_cols,
    )


def _normalize_stock_code_list(stock_code_list: list[str] | tuple[str, ...]) -> list[str]:
    out: list[str] = []
    seen_codes: set[str] = set()
    for raw_code in stock_code_list:
        stock_code = _normalize_stock_code(raw_code)
        if not stock_code or stock_code in seen_codes:
            continue
        seen_codes.add(stock_code)
        out.append(stock_code)
    return out


def _iter_market_feature_results(
    stock_codes: list[str],
    *,
    n_jobs: int,
    start_time_read: str,
    end_time_read: str,
    cfg,
    price_cache: object | None,
    build_market_features: Callable[[pd.DataFrame], pd.DataFrame],
    feature_cols: tuple[str, ...],
    aggregate_source_cols: tuple[str, ...] = (),
    passthrough_cols: tuple[str, ...] = (),
) -> list[tuple[str, pd.DataFrame | None, dict | None, dict[str, object] | None]]:
    if n_jobs <= 1 or len(stock_codes) <= 1:
        return [
            (
                stock_code,
                *_build_stock_feature_frame(
                    stock_code,
                    start_time_read=start_time_read,
                    end_time_read=end_time_read,
                    cfg=cfg,
                    price_cache=price_cache,
                    build_market_features=build_market_features,
                    feature_cols=feature_cols,
                    aggregate_source_cols=aggregate_source_cols,
                    passthrough_cols=passthrough_cols,
                ),
            )
            for stock_code in stock_codes
        ]

    results_by_code: dict[str, tuple[pd.DataFrame | None, dict | None, dict[str, object] | None]] = {}
    with ThreadPoolExecutor(max_workers=n_jobs, thread_name_prefix="market_rank") as executor:
        future_map = {
            executor.submit(
                _build_stock_feature_frame,
                stock_code,
                start_time_read=start_time_read,
                end_time_read=end_time_read,
                cfg=cfg,
                price_cache=price_cache,
                build_market_features=build_market_features,
                feature_cols=feature_cols,
                aggregate_source_cols=aggregate_source_cols,
                passthrough_cols=passthrough_cols,
            ): stock_code
            for stock_code in stock_codes
        }
        for future in as_completed(future_map):
            stock_code = future_map[future]
            results_by_code[stock_code] = future.result()
    return [(stock_code, *results_by_code[stock_code]) for stock_code in stock_codes]


def build_market_rank_store_from_feature_panel(
    *,
    feature_panel: pd.DataFrame,
    stock_code_list: list[str] | tuple[str, ...],
    spec: object,
) -> MarketRankStore | None:
    if not market_features_enabled(spec):
        return None
    if feature_panel is None or feature_panel.empty:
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
    source_cols = tuple(dict.fromkeys([*feature_cols, *aggregate_source_cols]))
    required_cols = [COL_TRADE_DATE, COL_STOCK_CODE, *source_cols]
    required_cols.extend(col for col in passthrough_cols if col not in required_cols)
    missing = [col for col in required_cols if col not in feature_panel.columns]
    if missing:
        return None

    start = time.perf_counter()
    normalized_stock_codes = _normalize_stock_code_list(stock_code_list)
    allowed_codes = set(normalized_stock_codes)
    work = feature_panel.loc[:, required_cols].copy()
    work = parse_trade_date(work)
    work[COL_STOCK_CODE] = work[COL_STOCK_CODE].astype(str).str.strip().str.upper()
    if allowed_codes:
        work = work.loc[work[COL_STOCK_CODE].isin(allowed_codes)].copy()
    for feature_col in source_cols:
        work[feature_col] = pd.to_numeric(work[feature_col], errors="coerce")
    if not aggregate_source_cols:
        work = work.loc[work.loc[:, list(source_cols)].notna().any(axis=1)].copy()
    if work.empty:
        return None
    work = work.sort_values([COL_TRADE_DATE, COL_STOCK_CODE], kind="mergesort").reset_index(drop=True)
    dup_mask = work.duplicated(subset=[COL_TRADE_DATE, COL_STOCK_CODE], keep=False)
    if dup_mask.any():
        sample = work.loc[dup_mask, [COL_TRADE_DATE, COL_STOCK_CODE]].head(5).to_dict(orient="records")
        raise DataValidationError(f"market rank panel 存在重复 trade_date+stock_code: {sample}")

    normalize_sec = time.perf_counter() - start
    rank_start = time.perf_counter()
    rank_panel = _compute_market_ranks(
        work,
        rank_specs=rank_specs,
        aggregate_specs=aggregate_specs,
        passthrough_cols=passthrough_cols,
    )
    rank_sec = time.perf_counter() - rank_start
    split_start = time.perf_counter()
    by_stock = _split_rank_panel_by_stock(
        rank_panel,
        feature_cols=feature_cols,
        aggregate_source_cols=aggregate_source_cols,
        rank_output_cols=rank_output_cols,
        aggregate_output_cols=aggregate_output_cols,
        passthrough_cols=passthrough_cols,
    )
    split_sec = time.perf_counter() - split_start
    elapsed = time.perf_counter() - start
    diagnostics = {
        "source": "feature_panel",
        "elapsed_sec": _round_sec(elapsed),
        "read_sec": 0.0,
        "normalize_price_sec": 0.0,
        "build_feature_sec": 0.0,
        "normalize_feature_sec": _round_sec(normalize_sec),
        "stock_loop_sec": 0.0,
        "concat_sec": 0.0,
        "rank_sec": _round_sec(rank_sec),
        "split_sec": _round_sec(split_sec),
        "price_rows": int(len(feature_panel)),
        "feature_rows_before_rank": int(len(work)),
        "rank_rows": int(len(rank_panel)),
        "aggregate_col_count": int(len(aggregate_output_cols)),
        "stock_count": int(len(by_stock)),
        "date_count": int(rank_panel[COL_TRADE_DATE].nunique()),
        "skipped_count": 0,
        "n_jobs": 1,
        "passthrough_col_count": int(len(passthrough_cols)),
    }
    log_info(
        "market_rank_precompute "
        f"source=feature_panel rows={len(rank_panel)} stocks={len(by_stock)} "
        f"dates={rank_panel[COL_TRADE_DATE].nunique()} "
        f"feature_cols={','.join(source_cols)} rank_cols={','.join(rank_output_cols)} "
        f"aggregate_cols={','.join(aggregate_output_cols)} "
        f"elapsed_sec={elapsed:.3f} read_sec=0.000 build_feature_sec=0.000 "
        f"rank_sec={diagnostics['rank_sec']:.3f} split_sec={diagnostics['split_sec']:.3f}"
    )
    return MarketRankStore(
        frames_by_stock=by_stock,
        rank_specs=rank_specs,
        aggregate_specs=aggregate_specs,
        feature_cols=feature_cols,
        aggregate_output_cols=aggregate_output_cols,
        aggregate_source_cols=aggregate_source_cols,
        passthrough_cols=passthrough_cols,
        rank_output_cols=rank_output_cols,
        merge_value_cols=merge_value_cols,
        row_count=int(len(rank_panel)),
        stock_count=int(len(by_stock)),
        date_count=int(rank_panel[COL_TRADE_DATE].nunique()),
        diagnostics=diagnostics,
    )


def build_market_rank_store(
    *,
    stock_code_list: list[str] | tuple[str, ...],
    start_time_read: str,
    end_time_read: str,
    strategy: object,
    spec: object,
    cfg,
    price_cache: object | None = None,
) -> MarketRankStore | None:
    if not market_features_enabled(spec):
        return None

    build_market_features = getattr(strategy, "build_market_features", None)
    if not callable(build_market_features):
        raise StrategyError("use_market_features=True 时，策略必须提供 build_market_features(df)。")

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

    start = time.perf_counter()
    frames: list[pd.DataFrame] = []
    skipped: list[dict] = []
    timing_totals = {
        "read_sec": 0.0,
        "normalize_price_sec": 0.0,
        "build_feature_sec": 0.0,
        "normalize_feature_sec": 0.0,
        "stock_total_sec": 0.0,
    }
    price_rows = 0
    feature_rows_before_rank = 0
    normalized_stock_codes = _normalize_stock_code_list(stock_code_list)

    n_jobs = _resolve_market_rank_n_jobs(cfg, len(normalized_stock_codes), price_cache=price_cache)
    feature_results = _iter_market_feature_results(
        normalized_stock_codes,
        n_jobs=n_jobs,
        start_time_read=start_time_read,
        end_time_read=end_time_read,
        cfg=cfg,
        price_cache=price_cache,
        build_market_features=build_market_features,
        feature_cols=feature_cols,
        aggregate_source_cols=aggregate_source_cols,
        passthrough_cols=passthrough_cols,
    )

    for stock_code, feature_df, skip, stock_timing in feature_results:
        if stock_timing is not None:
            for key in timing_totals:
                timing_totals[key] += float(stock_timing.get(key, 0.0) or 0.0)
            price_rows += int(stock_timing.get("price_rows", 0) or 0)
            feature_rows_before_rank += int(stock_timing.get("feature_rows", 0) or 0)
        if skip is not None:
            skipped.append(skip)
            continue
        if feature_df is not None and not feature_df.empty:
            frames.append(feature_df)

    if not frames:
        raise DataValidationError("market rank 预计算未生成任何有效特征行。")

    concat_start = time.perf_counter()
    feature_panel = pd.concat(frames, ignore_index=True)
    concat_sec = time.perf_counter() - concat_start
    rank_start = time.perf_counter()
    rank_panel = _compute_market_ranks(
        feature_panel,
        rank_specs=rank_specs,
        aggregate_specs=aggregate_specs,
        passthrough_cols=passthrough_cols,
    )
    rank_sec = time.perf_counter() - rank_start
    split_start = time.perf_counter()
    by_stock = _split_rank_panel_by_stock(
        rank_panel,
        feature_cols=feature_cols,
        aggregate_source_cols=aggregate_source_cols,
        rank_output_cols=rank_output_cols,
        aggregate_output_cols=aggregate_output_cols,
        passthrough_cols=passthrough_cols,
    )
    split_sec = time.perf_counter() - split_start
    elapsed = time.perf_counter() - start
    diagnostics = {
        "elapsed_sec": _round_sec(elapsed),
        "read_sec": _round_sec(timing_totals["read_sec"]),
        "normalize_price_sec": _round_sec(timing_totals["normalize_price_sec"]),
        "build_feature_sec": _round_sec(timing_totals["build_feature_sec"]),
        "normalize_feature_sec": _round_sec(timing_totals["normalize_feature_sec"]),
        "stock_loop_sec": _round_sec(timing_totals["stock_total_sec"]),
        "concat_sec": _round_sec(concat_sec),
        "rank_sec": _round_sec(rank_sec),
        "split_sec": _round_sec(split_sec),
        "price_rows": int(price_rows),
        "feature_rows_before_rank": int(feature_rows_before_rank),
        "rank_rows": int(len(rank_panel)),
        "aggregate_col_count": int(len(aggregate_output_cols)),
        "stock_count": int(len(by_stock)),
        "date_count": int(rank_panel[COL_TRADE_DATE].nunique()),
        "skipped_count": int(len(skipped)),
        "n_jobs": int(n_jobs),
        "passthrough_col_count": int(len(passthrough_cols)),
    }
    if skipped:
        sample = ", ".join(str(item.get("stock_code") or "") for item in skipped[:5])
        log_warn(f"market_rank_precompute skipped={len(skipped)} sample={sample}")
    log_info(
        "market_rank_precompute "
        f"rows={len(rank_panel)} stocks={len(by_stock)} dates={rank_panel[COL_TRADE_DATE].nunique()} "
        f"feature_cols={','.join(tuple(dict.fromkeys([*feature_cols, *aggregate_source_cols])))} "
        f"rank_cols={','.join(rank_output_cols)} "
        f"aggregate_cols={','.join(aggregate_output_cols)} "
        f"n_jobs={n_jobs} "
        f"elapsed_sec={elapsed:.3f} read_sec={diagnostics['read_sec']:.3f} "
        f"build_feature_sec={diagnostics['build_feature_sec']:.3f} "
        f"rank_sec={diagnostics['rank_sec']:.3f} split_sec={diagnostics['split_sec']:.3f}"
    )
    return MarketRankStore(
        frames_by_stock=by_stock,
        rank_specs=rank_specs,
        aggregate_specs=aggregate_specs,
        feature_cols=feature_cols,
        aggregate_output_cols=aggregate_output_cols,
        aggregate_source_cols=aggregate_source_cols,
        passthrough_cols=passthrough_cols,
        rank_output_cols=rank_output_cols,
        merge_value_cols=merge_value_cols,
        row_count=int(len(rank_panel)),
        stock_count=int(len(by_stock)),
        date_count=int(rank_panel[COL_TRADE_DATE].nunique()),
        diagnostics=diagnostics,
    )


def attach_market_rank_columns(
    df: pd.DataFrame,
    *,
    stock_code: str,
    rank_store: MarketRankStore | None,
) -> pd.DataFrame:
    if rank_store is None or df is None or df.empty:
        return df
    rank_df = rank_store.get(stock_code)
    if rank_df is None or rank_df.empty:
        return df

    out = parse_trade_date(df.copy())
    keep_existing_features = str((rank_store.diagnostics or {}).get("source") or "") == "feature_panel"
    feature_cols_to_attach = [
        col for col in rank_store.feature_cols if not (keep_existing_features and col in out.columns)
    ]
    aggregate_source_cols = tuple(getattr(rank_store, "aggregate_source_cols", ()) or ())
    aggregate_output_cols = tuple(getattr(rank_store, "aggregate_output_cols", ()) or ())
    aggregate_sources_to_attach = [
        col for col in aggregate_source_cols if not (keep_existing_features and col in out.columns)
    ]
    replace_cols = [*feature_cols_to_attach, *aggregate_sources_to_attach, *rank_store.rank_output_cols, *aggregate_output_cols]
    drop_cols = [col for col in replace_cols if col in out.columns]
    if drop_cols:
        out = out.drop(columns=drop_cols)

    merge_cols = [COL_TRADE_DATE]
    passthrough_cols = tuple(getattr(rank_store, "passthrough_cols", ()) or ())
    for col in (
        *feature_cols_to_attach,
        *aggregate_sources_to_attach,
        *[item for item in passthrough_cols if item not in out.columns],
        *rank_store.rank_output_cols,
        *aggregate_output_cols,
    ):
        if col != COL_TRADE_DATE and col in rank_df.columns and col not in merge_cols:
            merge_cols.append(col)

    out["__market_rank_row_order__"] = range(len(out))
    merged = out.merge(rank_df.loc[:, merge_cols], on=COL_TRADE_DATE, how="left", sort=False)
    merged = merged.sort_values("__market_rank_row_order__", kind="mergesort").reset_index(drop=True)
    return merged.drop(columns=["__market_rank_row_order__"])


def _market_rank_store_to_panel(rank_store: MarketRankStore) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for stock_code in sorted(rank_store.frames_by_stock, key=str.casefold):
        rank_df = rank_store.frames_by_stock.get(stock_code)
        if rank_df is None or rank_df.empty:
            continue
        part = rank_df.copy()
        part[COL_STOCK_CODE] = _normalize_stock_code(stock_code)
        frames.append(part)
    if not frames:
        return pd.DataFrame(columns=[COL_TRADE_DATE, COL_STOCK_CODE])
    out = pd.concat(frames, ignore_index=True)
    out = parse_trade_date(out)
    out[COL_STOCK_CODE] = out[COL_STOCK_CODE].astype(str).str.strip().str.upper()
    return out


def attach_market_rank_columns_to_panel(
    panel: pd.DataFrame,
    *,
    rank_store: MarketRankStore | None,
) -> pd.DataFrame:
    if rank_store is None or panel is None or panel.empty:
        return panel
    rank_panel = _market_rank_store_to_panel(rank_store)
    if rank_panel.empty:
        return panel

    out = parse_trade_date(panel.copy())
    if COL_STOCK_CODE not in out.columns:
        raise DataValidationError("market rank panel attach 需要 stock_code 列")
    out[COL_STOCK_CODE] = out[COL_STOCK_CODE].astype(str).str.strip().str.upper()
    keep_existing_features = str((rank_store.diagnostics or {}).get("source") or "") == "feature_panel"
    feature_cols_to_attach = [
        col for col in rank_store.feature_cols if not (keep_existing_features and col in out.columns)
    ]
    aggregate_source_cols = tuple(getattr(rank_store, "aggregate_source_cols", ()) or ())
    aggregate_output_cols = tuple(getattr(rank_store, "aggregate_output_cols", ()) or ())
    aggregate_sources_to_attach = [
        col for col in aggregate_source_cols if not (keep_existing_features and col in out.columns)
    ]
    replace_cols = [*feature_cols_to_attach, *aggregate_sources_to_attach, *rank_store.rank_output_cols, *aggregate_output_cols]
    drop_cols = [col for col in replace_cols if col in out.columns]
    if drop_cols:
        out = out.drop(columns=drop_cols)

    merge_cols = [COL_TRADE_DATE, COL_STOCK_CODE]
    passthrough_cols = tuple(getattr(rank_store, "passthrough_cols", ()) or ())
    for col in (
        *feature_cols_to_attach,
        *aggregate_sources_to_attach,
        *[item for item in passthrough_cols if item not in out.columns],
        *rank_store.rank_output_cols,
        *aggregate_output_cols,
    ):
        if col not in {COL_TRADE_DATE, COL_STOCK_CODE} and col in rank_panel.columns and col not in merge_cols:
            merge_cols.append(col)

    out["__market_rank_row_order__"] = range(len(out))
    merged = out.merge(rank_panel.loc[:, merge_cols], on=[COL_TRADE_DATE, COL_STOCK_CODE], how="left", sort=False)
    merged = merged.sort_values("__market_rank_row_order__", kind="mergesort").reset_index(drop=True)
    return merged.drop(columns=["__market_rank_row_order__"])


__all__ = [
    "MarketRankStore",
    "attach_market_rank_columns",
    "attach_market_rank_columns_to_panel",
    "build_market_rank_store_from_feature_panel",
    "build_market_rank_store",
    "market_features_enabled",
]
