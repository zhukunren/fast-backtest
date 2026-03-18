from __future__ import annotations

import os
import json
from pathlib import Path
from functools import lru_cache
from typing import Callable, Optional, Set, Tuple
import numpy as np
import pandas as pd
from core.constants import COL_TRADE_DATE, COL_STOCK_CODE
from core.reset_registry import register_reset_callback

try:
    from numba import njit
except Exception:
    njit = None

# Per-process timing result cache to avoid repeated timing computations.
_INDEX_TIMING_CACHE: dict = {}


def clear_timing_cache() -> None:
    """清空择时结果缓存，避免跨回测进程/多轮运行持续累积。"""
    _INDEX_TIMING_CACHE.clear()


register_reset_callback(
    "strategies.strategy_utils.clear_timing_cache",
    clear_timing_cache,
)


def reset_t1_stats() -> None:
    """兼容旧接口，直接复用通用状态机实现。"""
    from core.trade_state_machine import reset_t1_stats as _reset
    return _reset()


def get_t1_stats(*, clear: bool = True) -> dict:
    """兼容旧接口，直接复用通用状态机实现。"""
    from core.trade_state_machine import get_t1_stats as _get
    return _get(clear=clear)


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """统一列名为小写，并规范 ts_code/vol 到 stock_code/volume。"""
    df.columns = df.columns.astype(str).str.lower()
    if "ts_code" in df.columns and COL_STOCK_CODE not in df.columns:
        df = df.rename(columns={"ts_code": COL_STOCK_CODE})
    if "vol" in df.columns and "volume" not in df.columns:
        df = df.rename(columns={"vol": "volume"})
    return df


def parse_trade_date(df: pd.DataFrame) -> pd.DataFrame:
    """解析 trade_date/date/datetime 或索引日期，输出规范化 trade_date。"""
    date_col = None
    for c in (COL_TRADE_DATE, "date", "datetime"):
        if c in df.columns:
            date_col = c
            break

    if date_col is not None:
        df[date_col] = pd.to_datetime(df[date_col], errors="raise").dt.normalize()
        if df[date_col].isna().any():
            bad = df.loc[df[date_col].isna()].head(5).to_dict(orient="records")
            raise ValueError(f"{date_col} has invalid dates: {bad}")
        df[COL_TRADE_DATE] = df[date_col]
    else:
        df = df.reset_index(drop=False)
        idx_col = df.columns[0]
        df[COL_TRADE_DATE] = pd.to_datetime(df[idx_col], errors="raise").dt.normalize()
        if df[COL_TRADE_DATE].isna().any():
            bad = df.loc[df[COL_TRADE_DATE].isna()].head(5).to_dict(orient="records")
            raise ValueError(f"index dates invalid: {bad}")
        df = df.drop(columns=[idx_col])

    return df


def validate_required_columns(df: pd.DataFrame) -> None:
    """校验必需列存在、可转数值，且 stock_code 非空。"""
    required = ["open", "high", "low", "close", "volume", COL_STOCK_CODE]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"missing required columns: {missing}")

    for c in ("open", "high", "low", "close", "volume"):
        df[c] = pd.to_numeric(df[c], errors="raise")
        if df[c].isna().any():
            bad = df.loc[df[c].isna(), [COL_TRADE_DATE, COL_STOCK_CODE]].head(5).to_dict(orient="records")
            raise ValueError(f"{c} contains NaN: {bad}")

    if df[COL_STOCK_CODE].isna().any() or (df[COL_STOCK_CODE].astype(str).str.strip() == "").any():
        bad = df.loc[
            df[COL_STOCK_CODE].isna() | (df[COL_STOCK_CODE].astype(str).str.strip() == ""),
            [COL_TRADE_DATE, COL_STOCK_CODE],
        ].head(5)
        raise ValueError(f"stock_code contains empty values: {bad.to_dict(orient='records')}")


def validate_no_duplicate_dates(df: pd.DataFrame) -> None:
    """检查 trade_date 是否重复，避免滚动/shift 错位。"""
    dup_mask = df[COL_TRADE_DATE].duplicated(keep=False)
    if dup_mask.any():
        sample = df.loc[dup_mask, COL_TRADE_DATE].head(10).astype(str).tolist()
        raise ValueError(f"trade_date has duplicates: {sample}")


def validate_sort_spec_columns(df: pd.DataFrame, sort_spec: object) -> None:
    """解析 sort_spec 并校验涉及列在 df 中存在（sort_spec 必填）。"""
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
        if not col or col.lower() == COL_TRADE_DATE:
            continue
        cols.append(col)

    if not cols:
        raise ValueError("sort_spec 不能为空（需要至少一个排序字段）")

    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise ValueError(f"sort_spec columns missing: {missing}")


def align_timing_signal(timing_ok: pd.Series, df: pd.DataFrame) -> pd.Series:
    """对齐择时信号到 df 索引，输出 bool Series。"""
    if not isinstance(timing_ok, pd.Series):
        timing_ok = pd.Series(timing_ok, index=df.index)

    if not timing_ok.index.equals(df.index):
        if isinstance(timing_ok.index, pd.DatetimeIndex) and COL_TRADE_DATE in df.columns:
            timing_ok = timing_ok[~timing_ok.index.duplicated(keep="last")]
            timing_ok = pd.Series(df[COL_TRADE_DATE].map(timing_ok), index=df.index)
        elif len(timing_ok) == len(df):
            timing_ok = timing_ok.reset_index(drop=True)
            timing_ok.index = df.index
        else:
            raise ValueError(
                "timing_ok must align with df: "
                f"len(timing_ok)={len(timing_ok)} len(df)={len(df)}"
            )

    # 避免 pandas future warning：手动填补缺失值再推断类型
    if timing_ok.isna().any():
        timing_ok = timing_ok.copy()
        timing_ok.loc[timing_ok.isna()] = False
    timing_ok = timing_ok.infer_objects(copy=False)
    return timing_ok.astype(bool)


def _build_timing_cache_key(build_time_ok: Callable[[str], pd.DataFrame], stock_code: str) -> tuple:
    try:
        from config import get_config

        cfg = get_config()
        start_time = str(cfg.backtest.start_time)
        end_time = str(cfg.backtest.end_time)
        offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    except Exception:
        start_time = ""
        end_time = ""
        offset_days = 0
    cache_by_stock = bool(getattr(build_time_ok, "_timing_cache_by_stock", False))
    stock_key = str(stock_code or "") if cache_by_stock else ""
    return (build_time_ok, stock_key, start_time, end_time, offset_days)


def _should_apply_timing_in_trade_func() -> bool:
    """
    决定是否在 trade_function 内直接应用择时过滤。
    默认关闭（将择时移至后处理阶段），可在 config.ini 的 [run] 段通过
    apply_timing_in_trade_function = 1 打开。
    """
    try:
        from config import get_config

        cfg = get_config()
        run_cfg = getattr(cfg, "run", None)
        val = getattr(run_cfg, "apply_timing_in_trade_function", None)
        if val is not None:
            return str(val).strip().lower() in {"1", "true", "yes", "y", "on"}
    except Exception:
        # 配置不可用时保持默认（不在 trade_function 内过滤）
        pass

    return False


@lru_cache(maxsize=1)
def _load_board_member_dict() -> dict:
    """
    固定从 data/ths_index_member_dict.json 读取板块成分映射。
    """
    repo_root = Path(__file__).resolve().parent.parent
    json_path = repo_root / "data" / "ths_index_member_dict.json"
    if not json_path.exists():
        raise FileNotFoundError(f"未找到板块成分文件: {json_path}")
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except Exception as e:
        raise RuntimeError(f"读取板块成分 JSON 失败: {json_path}: {e}") from e
    if not isinstance(data, dict):
        raise TypeError(f"板块成分 JSON 格式错误（需 dict），实际: {type(data).__name__}")
    return data


@lru_cache(maxsize=256)
def get_board_members(ths_index_code: str) -> Set[str]:
    """
    固定从 ths_index_member_dict.json 读取成分股，返回大写 stock_code 集合。
    """
    ths_index_code = str(ths_index_code or "").strip()
    if not ths_index_code:
        return set()

    data = _load_board_member_dict()
    members = data.get(ths_index_code) or data.get(ths_index_code.upper()) or data.get(ths_index_code.lower())
    if members is None:
        import logging as _logging
        _logging.getLogger(__name__).warning(
            "board_members_not_found: %s (not in ths_index_member_dict.json), returning empty set", ths_index_code
        )
        return set()
    if not isinstance(members, (list, tuple)):
        raise TypeError(f"板块成分应为列表，{ths_index_code} 实际为 {type(members).__name__}")
    return {str(c).strip().upper() for c in members if str(c).strip()}


@lru_cache(maxsize=1)
def get_all_board_codes() -> Tuple[str, ...]:
    """
    返回本地板块列表（ths_index_member_dict.json 的全部 key），保持排序。
    """
    data = _load_board_member_dict()
    return tuple(sorted(data.keys(), key=str.casefold))


def read_board_index_cached(
    ths_index_code: str,
    df: pd.DataFrame,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    """
    读取同花顺板块指数行情（不缓存，择时缓存由 apply_timing_filter 负责）。
    """
    from data.data_loader import read_thsindex_daily_from_mysql

    return read_thsindex_daily_from_mysql(
        ths_index_code,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
    )


def apply_timing_filter(
    df: pd.DataFrame,
    *,
    build_time_ok: Callable[[str], pd.DataFrame] | None = None,
    use_index_timing: bool = False,
    apply_filter: Optional[bool] = None,
) -> pd.Series:
    """
    对齐择时信号并返回 timing_ok。

    参数
    ----
    apply_filter:
        - True: 返回真实的 timing_ok（立即生效）
        - False: 始终返回全 True（仅写入 df['time_ok'] 供后续阶段使用）
        - None: 按默认策略决定（默认 False，将择时移到汇总阶段）
    """
    apply_now = _should_apply_timing_in_trade_func() if apply_filter is None else bool(apply_filter)
    timing_ok = pd.Series(True, index=df.index, dtype=bool)

    if use_index_timing and apply_now:
        if build_time_ok is None:
            raise ValueError("build_time_ok is required when use_index_timing=True")

        stock_code = ""
        if "stock_code" in df.columns:
            codes = df["stock_code"].dropna().astype(str).str.strip().unique()
            if len(codes) == 1:
                stock_code = codes[0]

        cache_key = _build_timing_cache_key(build_time_ok, stock_code)
        cached = _INDEX_TIMING_CACHE.get(cache_key)
        if cached is None:
            index_df = build_time_ok(stock_code)
            if index_df is None or index_df.empty:
                raise ValueError("index data empty for timing filter")
            if "trade_date" not in index_df.columns or "time_ok" not in index_df.columns:
                raise ValueError(f"index data missing columns: {index_df.columns.tolist()}")
            index_df = index_df.copy()
            index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
            index_df = index_df.sort_values("trade_date", kind="mergesort")
            cache_df = index_df.loc[:, ["trade_date", "time_ok"]].copy()
            _INDEX_TIMING_CACHE[cache_key] = cache_df
            index_df = cache_df.copy()
        else:
            index_df = cached.copy()
        if index_df is None or index_df.empty:
            raise ValueError("index data empty for timing filter")
        if "trade_date" not in index_df.columns or "time_ok" not in index_df.columns:
            raise ValueError(f"index data missing columns: {index_df.columns.tolist()}")

        idx_series = pd.Series(
            index_df["time_ok"].astype(bool).to_numpy(),
            index=index_df["trade_date"],
        )
        timing_ok = align_timing_signal(idx_series, df)
        df["time_ok"] = timing_ok

        # 立即应用过滤（在 trade_function 阶段）
        return timing_ok.fillna(False).astype(bool)

    # 默认：不在 trade_function 内过滤，交给汇总阶段计算；这里返回全 True，且不写 time_ok 列
    return pd.Series(True, index=df.index, dtype=bool)


def read_index_cached(
    symbol_code: str,
    df: pd.DataFrame,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    """读取指数数据（不缓存，择时结果由 apply_timing_filter 缓存）。"""
    from data import read_daily_from_mysql

    if start_date is None or end_date is None:
        if df.empty:
            raise ValueError("df is empty; cannot infer index date range.")
        start_ts = pd.Timestamp(df["trade_date"].iloc[0]).normalize()
        end_ts = pd.Timestamp(df["trade_date"].iloc[-1]).normalize()
        if start_date is None:
            start_date = start_ts.strftime("%Y%m%d")
        if end_date is None:
            end_date = end_ts.strftime("%Y%m%d")

    out = read_daily_from_mysql(
        str(symbol_code),
        symbol_type="index",
        start_date=start_date,
        end_date=end_date,
        columns=columns,
    )
    return out.copy()


"""
状态机逻辑已迁移至 core.trade_state_machine。
此处仅保持兼容性的导出，避免双实现漂移。
"""
from core.trade_state_machine import apply_trade_state_machine  # noqa: E402,F401
