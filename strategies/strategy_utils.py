from __future__ import annotations

import os
import json
from pathlib import Path
from functools import lru_cache
from typing import Callable, Optional, Set, Tuple
import numpy as np
import pandas as pd

try:
    from numba import njit
except Exception:
    njit = None

# Per-process timing result cache to avoid repeated timing computations.
_INDEX_TIMING_CACHE: dict = {}
_T1_SHIFT_TOTAL = 0
_T1_SHIFT_FAIL_TOTAL = 0


def clear_timing_cache() -> None:
    """清空择时结果缓存，避免跨回测进程/多轮运行持续累积。"""
    _INDEX_TIMING_CACHE.clear()


def _t1_log_aggregate_enabled() -> bool:
    """读取 T1_LOG_AGG 开关，判断是否聚合日志。"""
    val = os.environ.get("T1_LOG_AGG", "")
    return str(val).strip().lower() in {"1", "true", "yes", "y", "on"}


def _add_t1_stats(shift_cnt: int, shift_fail_cnt: int) -> None:
    """累计 T+1 顺延统计。"""
    global _T1_SHIFT_TOTAL, _T1_SHIFT_FAIL_TOTAL
    if shift_cnt:
        _T1_SHIFT_TOTAL += int(shift_cnt)
    if shift_fail_cnt:
        _T1_SHIFT_FAIL_TOTAL += int(shift_fail_cnt)


def reset_t1_stats() -> None:
    """重置 T+1 统计计数。"""
    global _T1_SHIFT_TOTAL, _T1_SHIFT_FAIL_TOTAL
    _T1_SHIFT_TOTAL = 0
    _T1_SHIFT_FAIL_TOTAL = 0


def get_t1_stats(*, clear: bool = True) -> dict:
    """返回 T+1 统计，可选清空。"""
    global _T1_SHIFT_TOTAL, _T1_SHIFT_FAIL_TOTAL
    out = {"shift": int(_T1_SHIFT_TOTAL), "shift_fail": int(_T1_SHIFT_FAIL_TOTAL)}
    if clear:
        _T1_SHIFT_TOTAL = 0
        _T1_SHIFT_FAIL_TOTAL = 0
    return out


def _count_t1_shifts(buy_raw: np.ndarray, sell_raw: np.ndarray) -> tuple[int, int]:
    """统计买入次日卖出信号导致的顺延/失败次数。"""
    n = len(buy_raw)
    in_trade = False
    buy_pos = -1
    pending_sell_pos = -1
    shift_cnt = 0
    shift_fail_cnt = 0

    for i in range(n):
        if not in_trade:
            if buy_raw[i] and i < n - 1:
                in_trade = True
                buy_pos = i
                pending_sell_pos = -1
            continue

        if buy_pos < 0:
            in_trade = False
            pending_sell_pos = -1
            continue

        if pending_sell_pos >= 0:
            if i >= pending_sell_pos:
                in_trade = False
                buy_pos = -1
                pending_sell_pos = -1
            continue

        if sell_raw[i] and (i > buy_pos):
            if i == buy_pos + 1:
                pending_sell_pos = i + 1
                if pending_sell_pos < n:
                    shift_cnt += 1
                    continue
                shift_fail_cnt += 1
                in_trade = False
                buy_pos = -1
                pending_sell_pos = -1
                continue

            in_trade = False
            buy_pos = -1
            continue

    return shift_cnt, shift_fail_cnt


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """统一列名为小写，并规范 ts_code/vol 到 stock_code/volume。"""
    df.columns = df.columns.astype(str).str.lower()
    if "ts_code" in df.columns and "stock_code" not in df.columns:
        df = df.rename(columns={"ts_code": "stock_code"})
    if "vol" in df.columns and "volume" not in df.columns:
        df = df.rename(columns={"vol": "volume"})
    return df


def parse_trade_date(df: pd.DataFrame) -> pd.DataFrame:
    """解析 trade_date/date/datetime 或索引日期，输出规范化 trade_date。"""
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
    """校验必需列存在、可转数值，且 stock_code 非空。"""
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
    """检查 trade_date 是否重复，避免滚动/shift 错位。"""
    dup_mask = df["trade_date"].duplicated(keep=False)
    if dup_mask.any():
        sample = df.loc[dup_mask, "trade_date"].head(10).astype(str).tolist()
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
        if not col or col.lower() == "trade_date":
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
        raise KeyError(f"板块成分未找到: {ths_index_code}，请确认 ths_index_member_dict.json 是否包含该代码")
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


def _apply_trade_state_machine_py(
    buy_raw: np.ndarray,
    sell_raw: np.ndarray,
    trade_dates: np.ndarray | None = None,
    stock_code: str | None = None,
    print_on_shift: bool = True,
    *,
    shift_t1_sell: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """状态机（A股 T+1）：买入次日开盘成交，卖出当日收盘成交；若买入后次日触发卖出则顺延一天。"""
    n = len(buy_raw)
    buy_trade = np.zeros(n, dtype=bool)
    sell_trade = np.zeros(n, dtype=bool)

    in_trade = False
    buy_pos: int | None = None
    pending_sell_pos: int | None = None

    if trade_dates is None:
        trade_dates = np.array([""] * n)
    code_val = str(stock_code or "")
    shift_cnt = 0
    shift_fail_cnt = 0

    for i in range(n):
        if not in_trade:
            if buy_raw[i] and i < n - 1:
                buy_trade[i] = True
                in_trade = True
                buy_pos = i
                pending_sell_pos = None
            continue

        if buy_pos is None:
            in_trade = False
            pending_sell_pos = None
            continue

        if pending_sell_pos is not None:
            if i >= pending_sell_pos:
                sell_trade[i] = True
                in_trade = False
                buy_pos = None
                pending_sell_pos = None
            continue

        if sell_raw[i] and (i > buy_pos):
            if i == buy_pos + 1 and shift_t1_sell:
                pending_sell_pos = i + 1
                if pending_sell_pos < n:
                    shift_cnt += 1
                    continue

                shift_fail_cnt += 1
                sell_trade[i] = True
                in_trade = False
                buy_pos = None
                pending_sell_pos = None
                continue

            sell_trade[i] = True
            in_trade = False
            buy_pos = None
            continue

    if shift_t1_sell:
        _add_t1_stats(shift_cnt, shift_fail_cnt)

        if print_on_shift and (not _t1_log_aggregate_enabled()) and (shift_cnt or shift_fail_cnt):
            code_label = code_val if code_val else "UNKNOWN"
            parts = []
            if shift_cnt:
                parts.append(f"顺延{shift_cnt}次")
            if shift_fail_cnt:
                parts.append(f"无法顺延{shift_fail_cnt}次")
            summary = "，".join(parts)
            print(f"[T+1] {code_label} 买入后次日卖出信号汇总：{summary}")

    return buy_trade, sell_trade


def _should_use_state_machine_jit() -> bool:
    """Return True if JIT is enabled and available."""
    use_jit = True
    try:
        from config import get_config

        cfg = get_config()
        if hasattr(cfg, "state_machine_jit"):
            use_jit = bool(getattr(cfg, "state_machine_jit"))
        else:
            use_jit = bool(getattr(cfg.performance, "state_machine_jit", True))
    except Exception:
        use_jit = True
    return bool(use_jit) and (njit is not None)


def _should_shift_t1_sell() -> bool:
    try:
        from core.execution_policy import get_execution_policy

        return bool(get_execution_policy().shift_t1_sell)
    except Exception:
        return True


if njit is not None:

    @njit(cache=True)
    def _apply_trade_state_machine_jit(
        buy_raw: np.ndarray,
        sell_raw: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Numba JIT version of the state machine (no printing, no trade_dates)."""
        n = len(buy_raw)
        buy_trade = np.zeros(n, dtype=np.bool_)
        sell_trade = np.zeros(n, dtype=np.bool_)

        in_trade = False
        buy_pos = -1
        pending_sell_pos = -1

        for i in range(n):
            if not in_trade:
                if buy_raw[i] and i < n - 1:
                    buy_trade[i] = True
                    in_trade = True
                    buy_pos = i
                    pending_sell_pos = -1
                continue

            if buy_pos < 0:
                in_trade = False
                pending_sell_pos = -1
                continue

            if pending_sell_pos >= 0:
                if i >= pending_sell_pos:
                    sell_trade[i] = True
                    in_trade = False
                    buy_pos = -1
                    pending_sell_pos = -1
                continue

            if sell_raw[i] and (i > buy_pos):
                if i == buy_pos + 1:
                    pending_sell_pos = i + 1
                    if pending_sell_pos < n:
                        continue
                    sell_trade[i] = True
                    in_trade = False
                    buy_pos = -1
                    pending_sell_pos = -1
                    continue

                sell_trade[i] = True
                in_trade = False
                buy_pos = -1
                continue

        return buy_trade, sell_trade
else:
    _apply_trade_state_machine_jit = None


def apply_trade_state_machine(
    buy_raw: np.ndarray,
    sell_raw: np.ndarray,
    trade_dates: np.ndarray | None = None,
    stock_code: str | None = None,
    print_on_shift: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """按状态机生成最终买卖信号（优先 JIT，失败回退）。"""
    shift_t1_sell = _should_shift_t1_sell()
    if shift_t1_sell and _should_use_state_machine_jit() and _apply_trade_state_machine_jit is not None:
        try:
            out = _apply_trade_state_machine_jit(buy_raw, sell_raw)
            if _t1_log_aggregate_enabled():
                shift_cnt, shift_fail_cnt = _count_t1_shifts(buy_raw, sell_raw)
                _add_t1_stats(shift_cnt, shift_fail_cnt)
            return out
        except Exception:
            pass
    return _apply_trade_state_machine_py(
        buy_raw,
        sell_raw,
        trade_dates=trade_dates,
        stock_code=stock_code,
        print_on_shift=print_on_shift,
        shift_t1_sell=shift_t1_sell,
    )
