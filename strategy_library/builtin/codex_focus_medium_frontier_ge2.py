from __future__ import annotations

from strategies.api import resolve_backtest_window

from data.timing_readers import (
    create_board_member_cache,
    get_all_board_codes,
    get_board_members,
    read_board_index_for_timing,
    read_index_for_timing,
)

from strategies.api import create_strategy_class

from functools import lru_cache
import numpy as np
import pandas as pd
from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
    validate_required_columns,
)
from core.market_timing import (
    apply_timing_filter,
    align_timing_signal,
    create_index_timing_cache,
)
from strategies.api import apply_guardrails
from strategies.api import PANEL_SORTED_ATTR

# ==========================================================
# AI 策略元信息（允许 AI 修改）
# 作用：
# - 滚动组合维度：paper_trading_data.py 会生成 df_1_1, df_1_2, df_2_1... 共 num_j * num_i 个仓位
# 约束：
# - sort_spec 必填；必须在 trade_function 返回的 df 中存在，且尽量为数值型（越大越优先用 '-' 降序）
# - 系统会自动使用 stock_code 作为稳定排序的最后一层（无需配置）
# - sort_spec 支持三种写法：
#     1) "-a, b"（逗号分隔字符串）
#     2) ["-a", "b"]（列表）
#     3) [("a", False), ("b", True)]（二元组列表，False=降序）
# ==========================================================
STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_index_timing": True,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
        "nv_warn": 0.9,
        "nv_danger": 0.8,
        "nv_clear": 0.5,
        "warn_dd": -0.05,
        "danger_dd": -0.08,
        "lock_dd": -0.12,
        "nv_ratio_normal": 1.0,
        "nv_ratio_warning": 0.8,
        "nv_ratio_danger": 0.5,
        "nv_ratio_clear": 0.3,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.8,
        "dd_ratio_danger": 0.5,
        "dd_ratio_lock": 0.3,
    },
}

# ==========================================================
# AI 修改提示（务必遵守）
# - 择时逻辑通过公共函数 apply_timing_filter 调用 build_time_ok
# - 是否启用择时通过 STRATEGY_META["use_index_timing"] 控制
# - 风控通过 STRATEGY_META["risk_control"] 控制（enable_nv/enable_dd）
# - time_ok: bool，True=允许买入；仅影响 buy_cond
# - score: sort_spec 必填时，必须提供对应字段，必须数值型，NaN 建议填极小值
# - direction: 只能在信号生成区写入 buy/sell/""
# ==========================================================

# ==========================================================
# AI 择时函数（固定名称，AI 决策择时逻辑）
# - 仅修改 build_time_ok中的<editable> 区域
# 约定：返回带 time_ok 列的指数 df
# ==========================================================
def build_time_ok(stock_code: str) -> pd.DataFrame:
    """计算择时信号并返回指数 df（需包含 trade_date/time_ok）。"""
    cfg, start_date, end_date = resolve_backtest_window(stock_code)
    # 约定：time_ok 按 trade_date 对齐，避免未来函数。
    stock_code = str(stock_code or "").strip().upper()
    if not stock_code:
        stock_code = "UNKNOWN"
    #<editable id="index_code">
    index_code = "399006.SZ"
    #</editable>
    index_df = read_index_for_timing(
        index_code,
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "amount", "high", "low", "open"],
        cfg=cfg,
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")
    if "trade_date" not in index_df.columns or "close" not in index_df.columns:
        raise ValueError(f"index data missing columns: {index_df.columns.tolist()}")

    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    #<editable id="timing_filter">
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["ret10"] = index_df["close"].pct_change(10)
    index_df["ret20"] = index_df["close"].pct_change(20)
    idx_signal = (index_df["ret10"] > -0.0800) & (index_df["ret20"] > -0.1200)
    index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
    #</editable>
    return index_df


# ==========================================================
# 板块择时函数（可选）
# - 返回带 board_time_ok 的板块指数 df
# ==========================================================
def build_board_time_ok(board_code: str) -> pd.DataFrame:
    """
    计算板块择时信号并返回指数 df（包含 trade_date/board_time_ok）。
    默认示例：5 日均线在 60 日均线上方视为 time_ok。
    """
    board_code = str(board_code or "").strip()
    if not board_code:
        raise ValueError("board_code 不能为空，请在 STRATEGY_META['board_index_code'] 配置。")

    cfg, start_date, end_date = resolve_backtest_window(board_code)

    idx_df = read_board_index_for_timing(
        board_code,
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "open", "high", "low"],
        cfg=cfg,
    )
    if idx_df is None or idx_df.empty:
        raise ValueError(f"板块指数数据为空: {board_code}")
    if "trade_date" not in idx_df.columns or "close" not in idx_df.columns:
        raise ValueError(f"板块指数缺少必要列: {idx_df.columns.tolist()}")

    idx_df = idx_df.copy()
    idx_df["trade_date"] = pd.to_datetime(idx_df["trade_date"], errors="raise").dt.normalize()
    idx_df = idx_df.sort_values("trade_date", kind="mergesort")

    idx_df["close"] = pd.to_numeric(idx_df["close"], errors="raise")
    idx_df["ma5"] = idx_df["close"].rolling(5, min_periods=5).mean()
    idx_df["ma60"] = idx_df["close"].rolling(60, min_periods=60).mean()
    idx_df["board_time_ok"] = (idx_df["ma5"] > idx_df["ma60"]).fillna(False).astype(bool)
    # apply_timing_filter 期望列名 time_ok
    idx_df["time_ok"] = idx_df["board_time_ok"]
    return idx_df[["trade_date", "time_ok", "board_time_ok"]]


@lru_cache(maxsize=16)
def _board_timing_builder(board_code: str):
    """
    返回可用于 apply_timing_filter 的板块择时函数，带缓存以避免重复读取日线。
    """

    def _fn(_ignored_stock_code: str) -> pd.DataFrame:
        return build_board_time_ok(board_code)

    # 告诉 _build_timing_cache_key 按板块级别缓存（不含个股）
    _fn._timing_cache_by_stock = False  # type: ignore[attr-defined]
    return _fn


_PANEL_ROW_ORDER = "__panel_row_order__"
_PANEL_FEATURE_COLUMNS = (
    "ma_fast",
    "ma_mid",
    "ma_slow",
    "ret_1",
    "ret_3",
    "ret_5",
    "ret_20",
    "ret_60",
    "vol_ma_30",
    "vol_ratio",
    "ma_fast_slope",
    "range_pct",
    "body_pct",
    "lower_shadow_pct",
    "upper_shadow_pct",
    "close_pos",
    "rsi_6",
)


def _prepare_panel_frame(panel: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
    source_marked_sorted = panel.attrs.get(PANEL_SORTED_ATTR) is True
    out = normalize_columns(panel.copy())
    out = parse_trade_date(out)
    validate_required_columns(out)
    if _PANEL_ROW_ORDER in out.columns:
        raise ValueError(f"panel column is reserved: {_PANEL_ROW_ORDER}")
    duplicate_mask = out.duplicated(["stock_code", "trade_date"], keep=False)
    if bool(duplicate_mask.any()):
        sample = (
            out.loc[duplicate_mask, ["stock_code", "trade_date"]]
            .head(10)
            .to_dict(orient="records")
        )
        raise ValueError(f"panel has duplicate stock_code+trade_date rows: {sample}")
    out[_PANEL_ROW_ORDER] = np.arange(len(out), dtype="int64")
    out = out.sort_values(
        ["stock_code", "trade_date", _PANEL_ROW_ORDER],
        kind="mergesort",
    ).reset_index(drop=True)
    return out, source_marked_sorted


def _restore_panel_order(out: pd.DataFrame, *, source_marked_sorted: bool) -> pd.DataFrame:
    out = (
        out.sort_values(_PANEL_ROW_ORDER, kind="mergesort")
        .drop(columns=[_PANEL_ROW_ORDER])
        .reset_index(drop=True)
    )
    if source_marked_sorted:
        out.attrs[PANEL_SORTED_ATTR] = True
    else:
        out.attrs.pop(PANEL_SORTED_ATTR, None)
    return out


def _group_rolling_mean(grouped, column: str, window: int) -> pd.Series:
    return (
        grouped[column]
        .rolling(window, min_periods=window)
        .mean()
        .reset_index(level=0, drop=True)
    )


def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    out, source_marked_sorted = _prepare_panel_frame(panel)
    grouped = out.groupby("stock_code", sort=False)
    close = out["close"]
    out["ma_fast"] = _group_rolling_mean(grouped, "close", 20)
    out["ma_mid"] = _group_rolling_mean(grouped, "close", 60)
    out["ma_slow"] = _group_rolling_mean(grouped, "close", 120)
    for window in (1, 3, 5, 20, 60):
        out[f"ret_{window}"] = close / grouped["close"].shift(window) - 1.0
    out["vol_ma_30"] = _group_rolling_mean(grouped, "volume", 30)
    out["vol_ratio"] = (out["volume"] / out["vol_ma_30"]).replace(
        [np.inf, -np.inf], np.nan
    )
    out["ma_fast_slope"] = out["ma_fast"] - grouped["ma_fast"].shift(3)
    out["range_pct"] = (out["high"] - out["low"]) / out["close"]
    candle_range = (out["high"] - out["low"]).replace(0, np.nan)
    body = (out["close"] - out["open"]).abs()
    lower_shadow = (out[["open", "close"]].min(axis=1) - out["low"]).clip(lower=0)
    upper_shadow = (out["high"] - out[["open", "close"]].max(axis=1)).clip(lower=0)
    out["body_pct"] = body / candle_range
    out["lower_shadow_pct"] = lower_shadow / candle_range
    out["upper_shadow_pct"] = upper_shadow / candle_range
    out["close_pos"] = (out["close"] - out["low"]) / candle_range
    delta = grouped["close"].diff()
    gain = (
        delta.clip(lower=0)
        .groupby(out["stock_code"], sort=False)
        .rolling(6, min_periods=6)
        .mean()
        .reset_index(level=0, drop=True)
    )
    loss = (
        (-delta.clip(upper=0))
        .groupby(out["stock_code"], sort=False)
        .rolling(6, min_periods=6)
        .mean()
        .reset_index(level=0, drop=True)
    )
    rs = gain / loss
    out["rsi_6"] = 100 - (100 / (1 + rs))
    return _restore_panel_order(out, source_marked_sorted=source_marked_sorted)


def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
    if not all(column in panel.columns for column in _PANEL_FEATURE_COLUMNS):
        panel = build_panel_features(panel)
    out, source_marked_sorted = _prepare_panel_frame(panel)
    codes = out["stock_code"]

    drop_score = (-out["ret_1"]).clip(lower=0.0, upper=0.08)
    vol_score = (out["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
    trend_score = (out["ma_fast"] / out["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
    body_score = out["body_pct"].clip(lower=0.0, upper=1.0)
    close_score = out["close_pos"].clip(lower=0.0, upper=1.0)
    upper_penalty = out["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    raw_score = (
        0.7 * drop_score
        + 0.6 * vol_score
        + 0.8 * trend_score
        + 0.5 * body_score
        + 1.0 * close_score
        - 0.8 * upper_penalty
    )
    out["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    trend_ok = (
        (out["ma_fast"] > out["ma_mid"])
        & (out["ma_mid"] > out["ma_slow"])
        & (out["ret_60"] > 0.0500)
    )
    drop_ok = (out["ret_1"] <= -0.0280) & (out["ret_1"] >= -0.0460)
    range_ok = out["range_pct"] >= 0.06
    shape_ok = (
        (out["body_pct"] >= 0.2850)
        & (out["lower_shadow_pct"] <= 0.20)
        & (out["upper_shadow_pct"] <= 0.2600)
        & (out["close_pos"] >= 0.0200)
    )
    buy_cond = (
        trend_ok & drop_ok & range_ok & shape_ok & (out["vol_ratio"] >= 1.6250)
    ).fillna(False)
    time_exit = buy_cond.groupby(codes, sort=False).shift(4)
    take_profit = (out["ret_1"] >= 0.0120) | (out["ret_3"] >= 0.0260)
    stop_loss = (
        (out["ret_1"] <= -0.0430)
        | (out["ret_3"] <= -0.0520)
        | (out["close"] < out["ma_fast"])
    )
    sell_cond = (time_exit | take_profit | stop_loss).fillna(False)
    out = apply_guardrails(out, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    return _restore_panel_order(out, source_marked_sorted=source_marked_sorted)


# ==========================================================
# 主策略函数
# ==========================================================
def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    """
    【AI 策略模板：trade_function(df)】
    <generated_trade_function>
    - 严格禁止使用未来数据。
    - AI 每轮只允许修改：
      1) 指标计算区（新增/修改指标列）
      1.2) TopN 排名特征计算区（使用 STRATEGY_META["sort_spec"]）
      1.5) 择时计算区（可选：读取指数行情做择时过滤）
      2) 条件计算区（定义 buy_cond / sell_cond；可选定义 score 用于同日 TopN 排序）
    - 3) 信号生成区（状态机/字段名）禁止修改，确保回测口径一致：
      信号在 t 日收盘产生，订单在 t+1 日开盘成交（next bar open）。
      4) 严格禁止在指标/条件计算区修改 df 的 direction/buy_signal_raw/sell_signal_raw 列，必须在信号生成区统一处理。
      5)尽量使用向量化计算保证效率。
    """

    # ==========================================================
    # 0) 数据预处理（不要在此写策略逻辑）
    # ==========================================================
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)

    # 确保 trade_date 排序稳定，避免 shift/rolling 对齐错误
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)

    validate_no_duplicate_dates(df)
    validate_required_columns(df)

    # ==========================================================
    # 1) 指标计算区（ONLY indicators）需AI自主决策，禁止使用未来数据
    # ==========================================================
    # <editable id="indicators">
    df["ma_fast"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma_mid"] = df["close"].rolling(60, min_periods=60).mean()
    df["ma_slow"] = df["close"].rolling(120, min_periods=120).mean()
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["vol_ma_30"] = df["volume"].rolling(30, min_periods=30).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma_30"]).replace([np.inf, -np.inf], np.nan)
    df["ma_fast_slope"] = df["ma_fast"] - df["ma_fast"].shift(3)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    body = (df["close"] - df["open"]).abs()
    lower_shadow = (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0)
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)
    df["body_pct"] = body / candle_range
    df["lower_shadow_pct"] = lower_shadow / candle_range
    df["upper_shadow_pct"] = upper_shadow / candle_range
    df["close_pos"] = (df["close"] - df["low"]) / candle_range
    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(6, min_periods=6).mean()
    loss = (-delta.clip(upper=0)).rolling(6, min_periods=6).mean()
    rs = gain / loss
    df["rsi_6"] = 100 - (100 / (1 + rs))
    # </editable>

    # ==========================================================
    # 1.2) TopN 排名特征计算区（ONLY topn-rank features）需AI自主决策，禁止使用未来数据
    # ==========================================================
    # <editable id="topn_features">
    drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
    vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
    trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
    body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
    close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
    upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    raw_score = (
        0.7 * drop_score
        + 0.6 * vol_score
        + 0.8 * trend_score
        + 0.5 * body_score
        + 1.0 * close_score
        - 0.8 * upper_penalty
    )
    df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    # </editable>

    # ==========================================================
    # 1.5) 择时计算区（ONLY timing），需AI自主决策是否启用及如何计算，禁止使用未来数据
    # ==========================================================
    # <editable id="timing">
    use_index_timing = bool(STRATEGY_META.get("use_index_timing", False))
    use_board_timing = bool(STRATEGY_META.get("use_board_timing", False))
    require_board_member = bool(STRATEGY_META.get("require_board_member", False))
    apply_now = False

    raw_board = STRATEGY_META.get("board_index_codes", STRATEGY_META.get("board_index_code", ""))
    if isinstance(raw_board, str):
        board_codes = [s.strip() for s in raw_board.split(",") if s.strip()]
    elif isinstance(raw_board, (list, tuple)):
        board_codes = [str(s).strip() for s in raw_board if str(s).strip()]
    else:
        board_codes = []
    board_codes = list(dict.fromkeys(board_codes))

    if not board_codes and (use_board_timing or require_board_member):

        board_codes = list(get_all_board_codes(cache=create_board_member_cache()))
    if "require_board_member" not in STRATEGY_META:
        require_board_member = bool(board_codes)
    # </editable>

    timing_ok = apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=use_index_timing,
        apply_filter=apply_now,
        timing_cache=create_index_timing_cache(),
        cache_key_scope=("trade_function", "trade_function", 0),
    )

    if apply_now and board_codes:
        board_member_ok = pd.Series(False, index=df.index)
        board_time_ok = pd.Series(False, index=df.index)
        for code in board_codes:
            try:

                members = get_board_members(code, cache=create_board_member_cache())
            except Exception as e:
                raise RuntimeError(f"读取板块成分失败: {code}: {e}") from e
            if require_board_member:
                member_mask = df["stock_code"].astype(str).str.upper().isin(members)
            else:
                member_mask = pd.Series(True, index=df.index)

            if use_board_timing:
                board_df = build_board_time_ok(code)
                idx_series = pd.Series(
                    board_df["board_time_ok"].astype(bool).to_numpy(),
                    index=board_df["trade_date"],
                )
                time_mask = align_timing_signal(idx_series, df)
            else:
                time_mask = pd.Series(True, index=df.index)

            board_member_ok |= member_mask
            board_time_ok |= time_mask

        df["board_member_ok"] = board_member_ok
        df["board_time_ok"] = board_time_ok

    # ==========================================================
    # 2) 条件计算区（ONLY conditions）需AI自主决策，禁止使用未来数据
    # ==========================================================
    # <editable id="conditions">
    trend_ok = (
        (df["ma_fast"] > df["ma_mid"])
        & (df["ma_mid"] > df["ma_slow"])
        & (df["ret_60"] > 0.0500)
    )
    drop_ok = (df["ret_1"] <= -0.0280) & (df["ret_1"] >= -0.0460)
    range_ok = df["range_pct"] >= 0.06
    shape_ok = (
        (df["body_pct"] >= 0.2850)
        & (df["lower_shadow_pct"] <= 0.20)
        & (df["upper_shadow_pct"] <= 0.2600)
        & (df["close_pos"] >= 0.0200)
    )
    buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.6250)

    time_exit = buy_cond.shift(4)
    take_profit = (df["ret_1"] >= 0.0120) | (df["ret_3"] >= 0.0260)
    stop_loss = (df["ret_1"] <= -0.0430) | (df["ret_3"] <= -0.0520) | (df["close"] < df["ma_fast"])
    sell_cond = time_exit | take_profit | stop_loss

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    # </editable>

    # timing_ok / board_* 在汇总阶段再过滤，这里不拦截买入
    _ = timing_ok

    # ==========================================================
    # === SIGNAL BLOCK BEGIN (DO NOT EDIT) ===
    # 3) 信号生成区（固定函数，AI 不可修改）
    # 作用:
    #   - 涨停过滤 + 标准信号列写入
    #   - 校验 sort_spec 需要的列
    # ==========================================================
    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    # === SIGNAL BLOCK END ===

    return df

Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_panel_features=build_panel_features,
    build_panel_signals=build_panel_signals,
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)
