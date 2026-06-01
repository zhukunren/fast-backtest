from __future__ import annotations

from data.timing_readers import (
    create_board_member_cache,
    get_all_board_codes,
    get_board_members,
    read_board_index_for_timing,
    read_index_for_timing,
)

from strategies.factory import create_strategy_class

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
from core.timing_flags import coerce_timing_flag_series
from strategies.templates.guardrails import apply_guardrails

# ==========================================================
# AI 策略元信息（允许 AI 修改）
# 作用：
# - 滚动组合维度：paper_trading_data.py 会生成 df_1_1, df_1_2, df_2_1... 共 num_j * num_i 个仓位
# 约束：
# - sort_spec 必填；必须在 trade_function 返回的 df 中存在，且尽量为数值型（越大越优先用 '-' 降序）
# - 系统会自动使用 stock_code 作为稳定排序的最后一层（无需配置）
# - 若需要全市场横截面排名，设置 use_market_rank=True，并把 sort_spec 改为 ["+market_rank"]
# - sort_spec 支持三种写法：
#     1) "-a, b"（逗号分隔字符串）
#     2) ["-a", "b"]（列表）
#     3) [("a", False), ("b", True)]（二元组列表，False=降序）
# ==========================================================
STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_market_rank": False,  # True=先全市场计算每日排名，再注入 market_rank 给 trade_function/TopN 使用
    "market_rank_feature_col": "score",  # build_market_features 返回的特征列名
    "market_rank_ascending": False,  # False=特征值越大排名越靠前；True=特征值越小排名越靠前
    "use_index_timing": True,  # 是否启用择时
    "use_board_timing": True,  # 是否启用板块指数择时
    "board_index_codes": [],    # 支持多个板块代码，逗号分隔或列表，空值则使用所有板块
    "require_board_member": True,  # True=仅放行目标板块成分股；False=仅做显式板块集合的日级开关
    "portfolio_num_j": 5,  # 滚动仓位，资金分为j个仓位,>=2
    "portfolio_num_i": 2,  # 每个仓位分平均分i个子仓位,>=2
    "risk_control": {
        "enable_nv": False,   # 净值风控开关
        "enable_dd": False,   # 回撤风控开关
        # 净值触发阈值（净值 < 阈值触发对应状态）
        "nv_warn": 0.9,
        "nv_danger": 0.8,
        "nv_clear": 0.5,
        # 回撤阈值（负值）：warning/danger/lock
        "warn_dd": -0.05,
        "danger_dd": -0.08,
        "lock_dd": -0.12,
        # 风控仓位比例（净值风控）
        "nv_ratio_normal": 1.0,
        "nv_ratio_warning": 0.8,
        "nv_ratio_danger": 0.5,
        "nv_ratio_clear": 0.3,
        # 风控仓位比例（回撤风控）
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
# - 横截面排名通过 STRATEGY_META["use_market_rank"] 控制；启用后只修改 build_market_features 的 market_features 区
# - time_ok: bool，True=允许买入；仅影响 buy_cond
# - score: sort_spec 必填时，必须提供对应字段，必须数值型，NaN 建议填极小值
# - direction: 只能在信号生成区写入 buy/sell/""
# ==========================================================

# ==========================================================
# AI 指数择时函数（固定名称，AI 决策择时逻辑）
# - 仅修改 build_time_ok中的<editable> 区域
# - 约定：返回带 time_ok 列的指数 df,示例供参考，AI 可根据策略需要修改指标、指数和逻辑，禁止使用未来数据。
# - 板块代码通过 STRATEGY_META["board_index_codes"] 配置，支持多个板块，逗号分隔或列表
# - require_board_member=False 仅表示“显式板块集合的日级择时开关”，不会校验个股是否属于该板块
# - 若 use_board_timing=True 且 require_board_member=False，则必须显式配置 board_index_codes，不能留空后回退到全部板块
# - 以下是指数择时的示例
# ==========================================================
def build_time_ok(stock_code: str) -> pd.DataFrame:
    """计算择时信号并返回指数 df（需包含 trade_date/time_ok）。"""
    from config import get_config
    from data import compute_trade_date_offset
    cfg = get_config()
    start_date = str(cfg.backtest.start_time)
    end_date = str(cfg.backtest.end_time)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    if offset_days > 0:
        start_date, end_date = compute_trade_date_offset(
            start_date,
            end_date,
            offset_days,
            exchange=cfg.tushare.exchange,
            cal_start=cfg.tushare.trade_cal_start,
            cal_end=cfg.tushare.trade_cal_end,
            allow_clamp=True,
            stock_code=stock_code,
        )
    # 约定：time_ok 按 trade_date 对齐，避免未来函数。
    stock_code = str(stock_code or "").strip().upper()
    if not stock_code:
        stock_code = "UNKNOWN"
    #<editable id="index_code">
    index_code = "399006.SZ" #可选指数：000300.SH(沪深300) 000001.SH(上证指数) 399001.SZ(深证成指) 000016.SH(上证50) 000905.SH(中证500) 399006.SZ(创业板指)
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
    # =======================示例：指数 5D 均线在60D 均线上升时允许买入============================
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["ma5"] = index_df["close"].rolling(5, min_periods=5).mean()
    index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
    idx_signal = index_df["ma5"] > index_df["ma60"]
    index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
    #</editable>
    return index_df


# ==========================================================
# 板块择时函数（可选）
# - 返回带 board_time_ok 的板块指数 df，示例供参考，AI 可根据策略需要修改指标和逻辑，禁止使用未来数据。
# - 约定：板块择时按 trade_date 对齐，禁止使用未来数据。
# ==========================================================
def build_board_time_ok(board_code: str) -> pd.DataFrame:
    """
    计算板块择时信号并返回指数 df（包含 trade_date/board_time_ok）。
    默认示例：5 日均线在 60 日均线上方视为 time_ok。
    """
    from config import get_config
    from data import compute_trade_date_offset

    board_code = str(board_code or "").strip()
    if not board_code:
        raise ValueError("board_code 不能为空，请在 STRATEGY_META['board_index_code'] 配置。")

    cfg = get_config()
    start_date = str(cfg.backtest.start_time)
    end_date = str(cfg.backtest.end_time)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    if offset_days > 0:
        start_date, end_date = compute_trade_date_offset(
            start_date,
            end_date,
            offset_days,
            exchange=cfg.tushare.exchange,
            cal_start=cfg.tushare.trade_cal_start,
            cal_end=cfg.tushare.trade_cal_end,
            allow_clamp=True,
            stock_code=board_code,
        )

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


# ==========================================================
# 全市场横截面排名特征（可选）
# - 默认不启用；启用方式：
#   STRATEGY_META["use_market_rank"] = True
#   STRATEGY_META["sort_spec"] = ["+market_rank"]
# - 本函数只返回窄表：trade_date / stock_code / market_rank_feature_col
# - 禁止使用未来数据；shift/rolling 前必须按 trade_date 排序
# ==========================================================
def build_market_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)
    validate_required_columns(df)

    feature_col = str(STRATEGY_META.get("market_rank_feature_col", "score") or "score")

    # <editable id="market_features">
    df["ma_fast"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma_mid"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma_slow"] = df["close"].rolling(60, min_periods=60).mean()
    df["ret_1"] = df["close"].pct_change(1)
    df["mom_20"] = df["close"].pct_change(20)
    df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma_20"]).replace([np.inf, -np.inf], np.nan)

    trend = (df["ma_fast"] / df["ma_mid"] - 1.0) + (df["ma_mid"] / df["ma_slow"] - 1.0)
    mom = df["mom_20"].clip(lower=-0.5, upper=0.8)
    vol_boost = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=2.0)
    vol_penalty = df["vol_20"].clip(lower=0.0, upper=0.15)
    raw_score = 1.0 * trend + 1.5 * mom + 0.5 * vol_boost - 1.0 * vol_penalty
    df[feature_col] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    # </editable>

    return df.loc[:, ["trade_date", "stock_code", feature_col]].copy()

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
      1.3) 全市场横截面排名特征区（build_market_features；仅 use_market_rank=True 时使用）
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
    # ======示例： 趋势 + 动量 + 波动（无未来函数）======

    # 均线（趋势）
    df["ma_fast"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma_mid"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma_slow"] = df["close"].rolling(60, min_periods=60).mean()

    # 收益率/动量
    df["ret_1"] = df["close"].pct_change(1)
    df["mom_20"] = df["close"].pct_change(20)  # 20日动量

    # 波动率（收益率滚动标准差）
    df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()

    # 量能（与20日均量比）
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    df["vol_ratio"] = df["vol_ratio"].replace([np.inf, -np.inf], np.nan)
    # </editable>
    
    # ==========================================================
    # 1.2) TopN 排名特征计算区（ONLY topn-rank features）需AI自主决策，禁止使用未来数据
    # ==========================================================
    # <editable id="topn_features">
    # ======示例： TopN 评分：趋势 + 动量 + 量能 - 波动惩罚 ======

    market_feature_col = str(STRATEGY_META.get("market_rank_feature_col", "score") or "score")
    if bool(STRATEGY_META.get("use_market_rank", False)) and market_feature_col in df.columns:
        df[market_feature_col] = pd.to_numeric(df[market_feature_col], errors="coerce").fillna(-1e9).astype(float)
        if market_feature_col != "score":
            df["score"] = df[market_feature_col]
    else:
        # 趋势强度：短中长均线多头程度
        trend = (df["ma_fast"] / df["ma_mid"] - 1.0) + (df["ma_mid"] / df["ma_slow"] - 1.0)

        # 动量：20日涨幅（截断极端）
        mom = df["mom_20"].clip(lower=-0.5, upper=0.8)

        # 量能加分：放量确认（截断）
        vol_boost = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=2.0)

        # 波动惩罚：波动越大分越低（截断）
        vol_penalty = df["vol_20"].clip(lower=0.0, upper=0.15)

        # 综合评分（权重保持简单稳健）
        raw_score = 1.0 * trend + 1.5 * mom + 0.5 * vol_boost - 1.0 * vol_penalty

        # 关键：避免 NaN 导致排序退化
        df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    # </editable>

    # ==========================================================
    # 1.5) 择时计算区（ONLY timing），需AI自主决策是否启用及如何计算，禁止使用未来数据
    # ==========================================================
    # <editable id="timing">
    # ======示例： 指数择时：指数在60日均线之上才允许买入 ======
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
    board_codes = list(dict.fromkeys(board_codes))  # 去重保持顺序

    if not board_codes and (use_board_timing or require_board_member):

        board_codes = list(get_all_board_codes(cache=create_board_member_cache()))
    # 若未显式指定 require_board_member，则随板块配置自动开启成分约束
    if "require_board_member" not in STRATEGY_META:
        require_board_member = bool(board_codes)
    # </editable>

    timing_ok = apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=use_index_timing,
        apply_filter=apply_now,  # 仅在需要时于 trade_function 内计算
        timing_cache=create_index_timing_cache(),
        cache_key_scope=("trade_function", "trade_function", 0),
    )

    # 板块择时与成分标记（多板块，按日 OR：通过的板块成分标为 True）
    # 板块择时与成分标记：仅在需要在 trade_function 内过滤时才计算，默认交给汇总阶段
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
                    coerce_timing_flag_series(
                        board_df["board_time_ok"],
                        column_name="board_time_ok",
                    ).to_numpy(dtype=bool),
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
    # ======示例： 入场：趋势转强 + 动量为正 + 量能确认 ======
    trend_up = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"])
    trend_turn = (df["ma_fast"] > df["ma_mid"]) & (df["ma_fast"].shift(1) <= df["ma_mid"].shift(1))

    mom_ok = df["mom_20"] > 0
    vol_ok = df["vol_ratio"] > 1.0

    buy_cond = trend_up & trend_turn & mom_ok & vol_ok

    # ====== 出场：趋势走弱 或 动量跌破 ======
    trend_break = (df["ma_fast"] < df["ma_mid"]) & (df["ma_fast"].shift(1) >= df["ma_mid"].shift(1))
    mom_down = df["mom_20"] < -0.05

    sell_cond = trend_break | mom_down

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    # </editable>

    # timing_ok / board_* 在汇总阶段再过滤，这里不拦截买入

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
    build_market_features=build_market_features,
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)
