"""
Signal processing façade and TopN merge pipeline.
"""
from __future__ import annotations

import math
import os

import pandas as pd

from core.constants import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    DIRECTION_BUY,
    SIGNAL_COL_DIRECTION,
)
from core.exceptions import DataValidationError, SignalExtractionError
from core.logging import log_info, log_warn
from core.normalizers import dedup_by_date_code
from core.output_utils import is_fast_pipeline
from core.schema import SIGNAL_NORMALIZED_ATTR, SIGNAL_SORTED_DATE_CODE_ATTR, normalize_sort_spec
from core.strategy_spec import validate_board_timing_config
from core.strategy_runtime import resolve_strategy
from core.timing_flags import coerce_timing_flag_series
from data.timing_readers import get_all_board_codes, get_board_members

from .board_cache import build_board_time_cache_scope, get_board_time_series_cached
from ..context import BacktestContext
from ..pipeline_result import SignalSelectionResult
from .inputs import (
    get_trade_days as _get_trade_days_impl,
    read_and_concat_signal_dict as _read_and_concat_signal_dict_impl,
    read_and_concat_signal_files as _read_and_concat_signal_files_impl,
)
from .precheck import precheck_tradable as _precheck_tradable_impl


def _get_candidate_factor(cfg) -> float:
    candidate_factor = float(cfg.run.topn_candidate_factor)
    if candidate_factor < 1.0:
        raise DataValidationError(f"topn_candidate_factor={candidate_factor} 非法，必须 >= 1.0。")
    return candidate_factor


def get_trade_days(
    start_date: str,
    end_date: str,
    exchange: str = "",
    *,
    cfg=None,
    calendar_cache=None,
) -> list[pd.Timestamp]:
    return _get_trade_days_impl(
        start_date,
        end_date,
        exchange=exchange,
        cfg=cfg,
        calendar_cache=calendar_cache,
    )


def read_and_concat_signal_files(
    folder_path: str | os.PathLike,
    *,
    allowed_stock_codes: set[str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    return _read_and_concat_signal_files_impl(
        folder_path,
        allowed_stock_codes=allowed_stock_codes,
    )


def read_and_concat_signal_dict(
    stock_df_dict: dict[str, pd.DataFrame],
    *,
    allowed_stock_codes: set[str] | None = None,
    build_report: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    return _read_and_concat_signal_dict_impl(
        stock_df_dict,
        allowed_stock_codes=allowed_stock_codes,
        build_report=build_report,
    )


def _precheck_tradable(
    df: pd.DataFrame,
    *,
    cfg=None,
    price_frames: dict[str, pd.DataFrame] | None = None,
    execution_policy=None,
    runtime_cache=None,
) -> pd.DataFrame:
    return _precheck_tradable_impl(
        df,
        cfg=cfg,
        price_frames=price_frames,
        execution_policy=execution_policy,
        runtime_cache=runtime_cache,
    )


def _resolve_strategy_for_signal_filters(
    *,
    strategy=None,
    trade_func=None,
    cfg=None,
):
    strategy_obj = resolve_strategy(strategy=strategy, trade_func=trade_func, cfg=cfg)
    if strategy_obj is None:
        raise AttributeError("无法解析策略对象，无法在汇总后应用时序过滤。")
    return strategy_obj


def _coerce_precomputed_flag_mask(
    series: pd.Series,
    *,
    column_name: str,
) -> pd.Series:
    return coerce_timing_flag_series(
        series,
        column_name=column_name,
        error_cls=DataValidationError,
    )


def _resolve_index_timing_mask(
    df_temp: pd.DataFrame,
    *,
    strategy=None,
    trade_func=None,
    cfg=None,
    timing_cache=None,
) -> tuple[pd.Series, object | None]:
    if "time_ok" in df_temp.columns:
        return (
            _coerce_precomputed_flag_mask(
                df_temp["time_ok"],
                column_name="time_ok",
            ),
            strategy,
        )

    strategy_obj = _resolve_strategy_for_signal_filters(
        strategy=strategy,
        trade_func=trade_func,
        cfg=cfg,
    )
    build_time_ok = getattr(strategy_obj, "build_time_ok", None)
    if build_time_ok is None:
        raise AttributeError("策略模块缺少 build_time_ok，无法在汇总后应用择时过滤。")
    from core.market_timing import apply_timing_filter, build_timing_cache_scope

    if cfg is None:
        raise DataValidationError("指数择时过滤需要显式传入 cfg。")
    if timing_cache is None:
        raise DataValidationError("指数择时过滤需要显式传入 timing_cache。")
    cache_key_scope = build_timing_cache_scope(cfg)

    return (
        apply_timing_filter(
            df_temp,
            build_time_ok=build_time_ok,
            use_index_timing=True,
            apply_filter=True,
            timing_cache=timing_cache,
            cache_key_scope=cache_key_scope,
        ),
        strategy_obj,
    )


def _resolve_board_timing_runtime(
    df_temp: pd.DataFrame,
    *,
    board_codes: list[str],
    spec,
    strategy=None,
    trade_func=None,
    cfg=None,
    logger=None,
) -> tuple[bool, object | None, object | None]:
    has_precomputed_board_time = "board_time_ok" in df_temp.columns
    reuse_precomputed_board_time = has_precomputed_board_time and len(board_codes) <= 1
    strategy_obj = strategy
    build_board_time_ok = None
    if spec.use_board_timing and not reuse_precomputed_board_time:
        strategy_obj = _resolve_strategy_for_signal_filters(
            strategy=strategy,
            trade_func=trade_func,
            cfg=cfg,
        )
        build_board_time_ok = getattr(strategy_obj, "build_board_time_ok", None)
        if has_precomputed_board_time and build_board_time_ok is None:
            raise DataValidationError(
                "检测到多板块配置但输入信号仅提供单列 board_time_ok，且策略缺少 build_board_time_ok；"
                "该列无法表达各板块独立时序，请显式提供 build_board_time_ok。"
            )
    return reuse_precomputed_board_time, strategy_obj, build_board_time_ok


def _validate_board_timing_runtime_contract(spec) -> None:
    validate_board_timing_config(
        use_board_timing=bool(getattr(spec, "use_board_timing", False)),
        board_index_codes=tuple(getattr(spec, "board_index_codes", ()) or ()),
        require_board_member=bool(getattr(spec, "require_board_member", False)),
    )


def _apply_board_filters(
    df_temp: pd.DataFrame,
    *,
    spec,
    strategy=None,
    trade_func=None,
    cfg=None,
    board_time_cache=None,
    board_member_cache=None,
    logger=None,
) -> pd.DataFrame:
    _validate_board_timing_runtime_contract(spec)
    # 多板块择时 & 成分过滤（按日 OR：当日通过的板块，其成分股保留；未通过的板块成分剔除）
    board_keep_mask = pd.Series(False, index=df_temp.index)
    board_filter_succeeded = False
    board_failures: list[str] = []
    board_codes = list(spec.board_index_codes)
    if not board_codes and (spec.use_board_timing or spec.require_board_member):
        if board_member_cache is None:
            raise DataValidationError("板块过滤需要显式传入 board_member_cache。")
        board_codes = list(get_all_board_codes(cache=board_member_cache))
    if not board_codes:
        return df_temp

    date_series = df_temp[COL_TRADE_DATE]
    if cfg is None:
        raise DataValidationError("板块过滤需要显式传入 cfg。")
    board_cache_scope = build_board_time_cache_scope(cfg)
    reuse_precomputed_board_time, strategy_obj, build_board_time_ok = _resolve_board_timing_runtime(
        df_temp,
        board_codes=board_codes,
        spec=spec,
        strategy=strategy,
        trade_func=trade_func,
        cfg=cfg,
        logger=logger,
    )

    # require_board_member=False 时，最终过滤只与“日期是否至少一个板块 time_ok=True”有关。
    # 先在日维度聚合可显著降低 395*行数 的布尔运算。
    if (not spec.require_board_member) and spec.use_board_timing:
        if reuse_precomputed_board_time:
            board_filter_succeeded = True
            board_keep_mask = _coerce_precomputed_flag_mask(
                df_temp["board_time_ok"],
                column_name="board_time_ok",
            )
        else:
            if build_board_time_ok is None:
                raise AttributeError("策略模块缺少 build_board_time_ok，无法在汇总后应用板块择时。")
            unique_days = pd.DatetimeIndex(date_series.drop_duplicates().sort_values())
            day_keep = pd.Series(False, index=unique_days)
            for code in board_codes:
                try:
                    if board_time_cache is None:
                        raise DataValidationError("板块择时过滤需要显式传入 board_time_cache。")
                    board_series = get_board_time_series_cached(
                        build_board_time_ok,
                        code,
                        cache=board_time_cache,
                        cache_key_scope=board_cache_scope,
                    )
                except Exception as _e:
                    board_failures.append(f"{code}: {_e}")
                    log_warn(f"board_timing_skip: {code}: {_e}", logger)
                    continue
                board_filter_succeeded = True
                day_keep |= board_series.reindex(unique_days, fill_value=False)
                if bool(day_keep.all()):
                    break
            board_keep_mask = pd.Series(
                day_keep.reindex(date_series, fill_value=False).to_numpy(dtype=bool),
                index=df_temp.index,
            )
    else:
        if spec.require_board_member:
            if board_member_cache is None:
                raise DataValidationError("板块成分过滤需要显式传入 board_member_cache。")
            stock_codes_upper = df_temp[COL_STOCK_CODE].astype(str).str.upper()
        true_mask = pd.Series(True, index=df_temp.index)

        for code in board_codes:
            try:
                if spec.require_board_member:
                    members = get_board_members(code, cache=board_member_cache)
                    member_mask = stock_codes_upper.isin(members)
                else:
                    member_mask = true_mask

                if spec.use_board_timing:
                    if reuse_precomputed_board_time:
                        time_mask = _coerce_precomputed_flag_mask(
                            df_temp["board_time_ok"],
                            column_name="board_time_ok",
                        )
                    else:
                        if build_board_time_ok is None:
                            raise AttributeError("策略模块缺少 build_board_time_ok，无法在汇总后应用板块择时。")
                        if board_time_cache is None:
                            raise DataValidationError("板块择时过滤需要显式传入 board_time_cache。")
                        board_series = get_board_time_series_cached(
                            build_board_time_ok,
                            code,
                            cache=board_time_cache,
                            cache_key_scope=board_cache_scope,
                        )
                        time_mask = board_series.reindex(date_series, fill_value=False).astype(bool)
                        time_mask.index = df_temp.index
                else:
                    time_mask = true_mask

                board_filter_succeeded = True
                per_board_keep = member_mask & time_mask
                board_keep_mask = board_keep_mask | per_board_keep
                if bool(board_keep_mask.all()):
                    break
            except Exception as _e:
                board_failures.append(f"{code}: {_e}")
                log_warn(f"board_filter_skip: {code}: {_e}", logger)
                continue

    if not board_filter_succeeded:
        sample = board_failures[:3]
        raise DataValidationError(
            "所有板块代码均无法生成有效的板块择时/成分过滤结果；"
            f"共尝试 {len(board_codes)} 个板块，失败示例：{sample}"
        )
    if board_failures:
        log_warn(
            f"板块过滤部分失败：成功 {len(board_codes) - len(board_failures)} / {len(board_codes)}；"
            f"失败示例：{board_failures[:3]}",
            logger,
        )

    df_temp["board_time_ok"] = board_keep_mask
    if not board_keep_mask.all():
        removed = len(board_keep_mask) - int(board_keep_mask.sum())
        df_temp = df_temp.loc[board_keep_mask]
        log_info(f"板块过滤：移除 {removed} 条不满足板块条件的买入信号，剩余 {len(df_temp)} 条。", logger)
    return df_temp


def _describe_signal_input_report(
    *,
    read_report: pd.DataFrame,
    signal_dir: str,
    logger=None,
) -> str:
    report_path = os.path.join(signal_dir, "signal_input_report.csv")
    report_loc = f"结果对象(signal_input_report_df) -> {report_path}"
    if read_report is not None and not read_report.empty and "status" in read_report.columns:
        summary = read_report["status"].value_counts(dropna=False).to_dict()
        log_info(f"信号文件读取：{summary}（详情：{report_loc}）", logger)
    else:
        log_info(f"信号文件读取：无文件或无报告（{report_loc}）", logger)
    return report_loc


def _validate_signal_input_report(
    read_report: pd.DataFrame,
    *,
    report_loc: str,
    cfg,
    logger=None,
) -> None:
    if read_report is None or read_report.empty or "status" not in read_report.columns:
        return
    bad = read_report[read_report["status"].isin(["failed", "empty"])].copy()
    if bad.empty:
        return

    total = len(read_report)
    fail_ratio = len(bad) / total if total else 1.0
    allow_ratio = float(getattr(cfg.run, "signal_read_fail_ratio", 0.0) or 0.0)
    if fail_ratio > allow_ratio:
        raise SignalExtractionError(
            f"信号文件读取失败/空表：{len(bad)} 个文件（详情：{report_loc}）。"
            f"失败占比 {fail_ratio:.2%} 超过阈值 {allow_ratio:.2%}。"
            f"示例：{bad.head(5).to_dict(orient='records')}"
        )
    log_warn(
        f"信号文件读取失败/空表：{len(bad)} 个文件（详情：{report_loc}）。"
        f"失败占比 {fail_ratio:.2%} 未超过阈值 {allow_ratio:.2%}，已放行。"
        f"示例：{bad.head(5).to_dict(orient='records')}",
        logger,
    )


def _prepare_buy_signal_pool(
    df: pd.DataFrame,
    *,
    trade_days: list[pd.Timestamp],
    cfg,
    spec,
    strategy,
    price_frames: dict[str, pd.DataFrame] | None = None,
    execution_policy=None,
    runtime_cache=None,
    trade_func=None,
    timing_cache=None,
    board_time_cache=None,
    board_member_cache=None,
    logger=None,
) -> pd.DataFrame:
    if df is None or df.empty:
        raise SignalExtractionError("合并后的信号为空：请检查 signal_data/*_signal.csv 是否生成成功。")
    if not {COL_TRADE_DATE, COL_STOCK_CODE, SIGNAL_COL_DIRECTION}.issubset(df.columns):
        raise DataValidationError(f"合并后的信号缺少必要列（trade_date/stock_code/{SIGNAL_COL_DIRECTION}）。")
    if not trade_days:
        raise DataValidationError("交易日历为空，无法生成 TopN。")

    df = df[df[SIGNAL_COL_DIRECTION] == DIRECTION_BUY]
    merged_cnt = len(df)
    trade_day_cnt = len(trade_days)
    log_info(f"merged_signals rows={merged_cnt} buy_rows={merged_cnt} trade_days={trade_day_cnt}", logger)
    log_info(
        "平均每个交易日买入信号数量："
        f"{merged_cnt / trade_day_cnt:.4f}",
        logger,
    )

    df = df.sort_values([COL_TRADE_DATE, COL_STOCK_CODE], kind="mergesort").reset_index(drop=True)
    trade_days_set = set(trade_days)
    df_temp = df[df[COL_TRADE_DATE].isin(trade_days_set)]

    before_precheck = len(df_temp)
    df_temp = _precheck_tradable(
        df_temp,
        cfg=cfg,
        price_frames=price_frames,
        execution_policy=execution_policy,
        runtime_cache=runtime_cache,
    )
    after_precheck = len(df_temp)
    if before_precheck != after_precheck:
        precheck_removed = before_precheck - after_precheck
        log_info(f"precheck_filtered={precheck_removed} remaining={after_precheck}", logger)
        log_info(
            f"信号预检：移除 {precheck_removed} 条不可成交买入信号，剩余 {after_precheck} 条。",
            logger,
        )

    strategy_obj = strategy
    if spec.use_index_timing:
        timing_ok, strategy_obj = _resolve_index_timing_mask(
            df_temp,
            strategy=strategy_obj,
            trade_func=trade_func,
            cfg=cfg,
            timing_cache=timing_cache,
        )
        removed = len(df_temp) - int(timing_ok.sum())
        df_temp = df_temp.loc[timing_ok]
        log_info(f"指数择时过滤：移除 {removed} 条 time_ok=False 的买入信号，剩余 {len(df_temp)} 条。", logger)

    return _apply_board_filters(
        df_temp,
        spec=spec,
        strategy=strategy_obj,
        trade_func=trade_func,
        cfg=cfg,
        board_time_cache=board_time_cache,
        board_member_cache=board_member_cache,
        logger=logger,
    )


def _sort_and_select_topn(
    df_temp: pd.DataFrame,
    *,
    spec,
    cfg,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, list[str], list[bool], int]:
    df_temp = df_temp.copy()
    sort_spec_list = normalize_sort_spec(spec.sort_spec, allow_empty=False)
    sort_cols = [COL_TRADE_DATE]
    sort_asc = [True]
    for col, asc in sort_spec_list:
        if not col:
            continue
        if str(col).lower() == COL_TRADE_DATE:
            continue
        if col not in df_temp.columns:
            raise DataValidationError(f"TopN 排序列缺失：{col!r}（请在策略中计算并写入信号文件）。")
        if col not in {"stock_code", "direction"}:
            df_temp[col] = pd.to_numeric(df_temp[col], errors="raise")
            if df_temp[col].isna().any():
                bad_rows = df_temp.loc[df_temp[col].isna(), [COL_TRADE_DATE, COL_STOCK_CODE]].head(5)
                raise DataValidationError(f"TopN 排序列 {col!r} 存在 NaN（示例：{bad_rows.to_dict(orient='records')}）。")
        sort_cols.append(col)
        sort_asc.append(bool(asc))

    if COL_STOCK_CODE in df_temp.columns and COL_STOCK_CODE not in sort_cols:
        sort_cols.append(COL_STOCK_CODE)
        sort_asc.append(True)
    elif COL_STOCK_CODE not in df_temp.columns:
        raise DataValidationError("信号缺少 stock_code 列，无法做稳定排序。")

    df_sorted = df_temp.sort_values(sort_cols, ascending=sort_asc, kind="mergesort")
    if {COL_TRADE_DATE, COL_STOCK_CODE}.issubset(df_sorted.columns):
        df_sorted = dedup_by_date_code(
            df_sorted,
            date_col=COL_TRADE_DATE,
            code_col=COL_STOCK_CODE,
            keep="first",
            sort_cols=sort_cols,
            sort_asc=sort_asc,
            presorted=True,
            assume_normalized=True,
        )

    candidate_factor = _get_candidate_factor(cfg)
    candidate_n = max(int(math.ceil(float(spec.top_n) * candidate_factor)), int(spec.top_n))
    df_candidates = (
        df_sorted
        .groupby(COL_TRADE_DATE, sort=False)
        .head(candidate_n)
        .reset_index(drop=True)
    )
    if candidate_n > int(spec.top_n):
        df_topn = (
            df_candidates
            .groupby(COL_TRADE_DATE, sort=False)
            .head(int(spec.top_n))
            .reset_index(drop=True)
        )
    else:
        df_topn = df_candidates
    return df_sorted, df_candidates, df_topn, sort_cols, sort_asc, candidate_n


def _build_daily_signal_summary(
    *,
    df_sorted: pd.DataFrame,
    df_candidates: pd.DataFrame,
    df_topn: pd.DataFrame,
) -> pd.DataFrame:
    daily_all = df_sorted.groupby(COL_TRADE_DATE, sort=False).size().rename("signal_cnt")
    daily_candidate = df_candidates.groupby(COL_TRADE_DATE, sort=False).size().rename("candidate_cnt")
    daily_top = df_topn.groupby(COL_TRADE_DATE, sort=False).size().rename("top_cnt")
    return (
        pd.concat([daily_all, daily_candidate, daily_top], axis=1)
        .fillna(0)
        .astype(int)
        .reset_index()
        .sort_values(COL_TRADE_DATE, kind="mergesort")
    )


def _fill_topn_shortage(
    df_topn: pd.DataFrame,
    *,
    df_candidates: pd.DataFrame,
    sort_cols: list[str],
    sort_asc: list[bool],
    top_n: int,
    candidate_n: int,
) -> pd.DataFrame:
    if candidate_n <= top_n or df_topn.empty:
        return df_topn

    filled = []
    existing_map: dict[pd.Timestamp, set[str]] = {}
    count_map: dict[pd.Timestamp, int] = {}
    for day, g_top in df_topn.groupby(COL_TRADE_DATE, sort=False):
        codes = g_top[COL_STOCK_CODE].astype(str).tolist()
        existing_map[day] = set(codes)
        count_map[day] = len(codes)
    for day, g in df_candidates.groupby(COL_TRADE_DATE, sort=False):
        if len(g) <= top_n:
            continue
        existing = existing_map.get(day, set())
        extra = g.loc[~g[COL_STOCK_CODE].astype(str).isin(existing)]
        if extra.empty:
            continue
        need = top_n - int(count_map.get(day, 0))
        if need > 0:
            filled.append(extra.head(need))
    if not filled:
        return df_topn

    return (
        pd.concat([df_topn] + filled, ignore_index=True)
        .sort_values([COL_TRADE_DATE] + sort_cols[1:], ascending=[True] + sort_asc[1:], kind="mergesort")
        .groupby(COL_TRADE_DATE, sort=False)
        .head(top_n)
        .reset_index(drop=True)
    )


def _assert_unique_date_code(df: pd.DataFrame, *, name: str) -> None:
    if df is None or df.empty:
        return
    dup_mask = df.duplicated(subset=[COL_TRADE_DATE, COL_STOCK_CODE], keep=False)
    if not dup_mask.any():
        return
    sample = df.loc[dup_mask, [COL_TRADE_DATE, COL_STOCK_CODE]].head(5).to_dict(orient="records")
    raise DataValidationError(f"{name} 存在重复 trade_date+stock_code（示例：{sample}）。")


def run_signal_pipeline(
    *,
    signal_frames: dict[str, pd.DataFrame] | None = None,
    price_frames: dict[str, pd.DataFrame] | None = None,
    return_data: bool = False,
    start_time: str | None = None,
    end_time: str | None = None,
    trade_func=None,
    allowed_stock_codes: set[str] | None = None,
    ctx: BacktestContext | None = None,
    cfg=None,
    spec=None,
    strategy=None,
    logger=None,
) -> SignalSelectionResult:
    """
    合并信号并执行 TopN 选择流水线。
    """
    cfg = cfg or getattr(ctx, "cfg", None)
    spec = spec or getattr(ctx, "spec", None)
    if cfg is None or spec is None:
        raise DataValidationError("run_signal_pipeline 需要显式传入 cfg/spec（或提供包含 cfg/spec 的 ctx）。")
    strategy = strategy or getattr(ctx, "strategy", None)
    timing_cache = getattr(ctx, "timing_cache", None)
    board_time_cache = getattr(ctx, "board_time_cache", None)
    board_member_cache = getattr(ctx, "board_member_cache", None)
    trade_calendar_cache = getattr(ctx, "trade_calendar_cache", None)
    if timing_cache is None and bool(getattr(spec, "use_index_timing", False)):
        from core.market_timing import create_index_timing_cache

        timing_cache = create_index_timing_cache()
    if board_time_cache is None and bool(getattr(spec, "use_board_timing", False)):
        from .board_cache import create_board_time_cache

        board_time_cache = create_board_time_cache()
    if board_member_cache is None and (
        bool(getattr(spec, "use_board_timing", False)) or bool(getattr(spec, "require_board_member", False))
    ):
        from data.timing_readers import create_board_member_cache

        board_member_cache = create_board_member_cache()
    fast_pipeline = is_fast_pipeline(cfg)
    cal_start = str(start_time or cfg.tushare.trade_cal_start or cfg.backtest.start_time)
    cal_end = str(end_time or cfg.tushare.trade_cal_end or cfg.backtest.end_time)
    trade_days = get_trade_days(
        cal_start,
        cal_end,
        exchange=cfg.tushare.exchange or "",
        cfg=cfg,
        calendar_cache=trade_calendar_cache,
    )
    log_info(f"Tushare 返回 {len(trade_days)} 个交易日", logger)

    signal_dir = str(cfg.paths.signal_data)
    if signal_frames:
        df, read_report = read_and_concat_signal_dict(
            signal_frames,
            allowed_stock_codes=allowed_stock_codes,
            build_report=(not bool(cfg.run.quiet)),
        )
    elif fast_pipeline:
        raise SignalExtractionError(
            "fast_pipeline=1 但未提供 signal_frames。"
            "主链现已改为显式透传信号帧，不再回退读取历史运行时缓存中的 signal_data_dict。"
        )
    else:
        df, read_report = read_and_concat_signal_files(signal_dir, allowed_stock_codes=allowed_stock_codes)

    report_loc = _describe_signal_input_report(
        read_report=read_report,
        signal_dir=signal_dir,
        logger=logger,
    )
    _validate_signal_input_report(read_report, report_loc=report_loc, cfg=cfg, logger=logger)

    df_temp = _prepare_buy_signal_pool(
        df,
        trade_days=trade_days,
        cfg=cfg,
        spec=spec,
        strategy=strategy,
        price_frames=price_frames,
        execution_policy=getattr(ctx, "execution_policy", None),
        runtime_cache=getattr(ctx, "runtime_cache", None),
        trade_func=trade_func,
        timing_cache=timing_cache,
        board_time_cache=board_time_cache,
        board_member_cache=board_member_cache,
        logger=logger,
    )
    df_sorted, df_candidates, df_top10_per_day, sort_cols, sort_asc, candidate_n = _sort_and_select_topn(
        df_temp,
        spec=spec,
        cfg=cfg,
    )
    daily_summary = _build_daily_signal_summary(
        df_sorted=df_sorted,
        df_candidates=df_candidates,
        df_topn=df_top10_per_day,
    )
    if not daily_summary.empty:
        summary_loc = f"结果对象(signal_daily_summary_df) -> {os.path.join(signal_dir, 'signal_daily_summary.csv')}"
        log_info(
            f"每日信号统计：天数 {len(daily_summary)}，"
            f"signal_cnt(min/mean/max)={daily_summary['signal_cnt'].min()}/"
            f"{daily_summary['signal_cnt'].mean():.2f}/"
            f"{daily_summary['signal_cnt'].max()}；"
            f"候补<= {candidate_n}；TopN<= {int(spec.top_n)}（详情：{summary_loc}）",
            logger,
        )
        shortage = daily_summary[daily_summary["top_cnt"] < int(spec.top_n)]
        if not shortage.empty:
            log_warn(
                f"{len(shortage)} 天 TopN 不足：示例 {shortage.head(3).to_dict(orient='records')}",
                logger,
            )
            df_top10_per_day = _fill_topn_shortage(
                df_top10_per_day,
                df_candidates=df_candidates,
                sort_cols=sort_cols,
                sort_asc=sort_asc,
                top_n=int(spec.top_n),
                candidate_n=candidate_n,
            )

    if not df_top10_per_day.empty:
        _assert_unique_date_code(df_top10_per_day, name="TopN 结果")
        df_top10_per_day.attrs[SIGNAL_NORMALIZED_ATTR] = True
        df_top10_per_day.attrs[SIGNAL_SORTED_DATE_CODE_ATTR] = True

    if return_data:
        return SignalSelectionResult(
            topn_df=df_top10_per_day,
            trade_days=trade_days,
            input_report_df=read_report,
            candidate_df=df_candidates,
            daily_summary_df=daily_summary,
        )
    return SignalSelectionResult(
        topn_df=None,
        trade_days=None,
        input_report_df=read_report,
        candidate_df=df_candidates,
        daily_summary_df=daily_summary,
    )


__all__ = [
    "_precheck_tradable",
    "get_trade_days",
    "read_and_concat_signal_dict",
    "read_and_concat_signal_files",
    "run_signal_pipeline",
]
