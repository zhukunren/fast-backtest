from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.strategy_utils import (
    align_timing_signal,
    apply_trade_state_machine,
    normalize_columns,
    parse_trade_date,
    read_index_cached,
    validate_no_duplicate_dates,
    validate_required_columns,
    validate_sort_spec_columns,
)

# ==========================================================
# AI 策略元信息（允许 AI 修改）
# 作用：
# - TopN 排序：paper_signal_data.py 会按 sort_spec 对同日 BUY 信号排序，并取前 top_n
# - 滚动组合维度：paper_trading_data.py 会生成 df_1_1, df_1_2, df_2_1... 共 num_j * num_i 个仓位
# 约束：
# - sort_spec 里的列必须在 trade_function 返回的 df 中存在，且尽量为数值型（越大越优先用 '-' 降序）
# - sort_spec 支持三种写法：
#     1) "-a, b"（逗号分隔字符串）
#     2) ["-a", "b"]（列表）
#     3) [("a", False), ("b", True)]（二元组列表，False=降序）
# ==========================================================
STRATEGY_META = {
    "top_n": 10,  # 批量回测中每日最多选出N支出现买入信号的股票
    "sort_spec": ["-score"],  # TopN排序：score越大越优先
    "append_stock_code_tiebreaker": True,
    "portfolio_num_j": 5,  # 滚动仓位，资金分为N个仓位
    "portfolio_num_i": 2,  # 每个仓位分平均分N个子仓位
}


# ==========================================================
# 指数数据缓存（模块级别，避免重复读取）
# - 使用 strategies.strategy_utils.read_index_cached
# ==========================================================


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
      1.2) TopN 排名特征计算区（计算 STRATEGY_META["sort_spec"] 所需列）
      1.5) 择时计算区（可选：读取指数行情做择时过滤）
      2) 条件计算区（定义 buy_cond / sell_cond；可选定义 score 用于同日 TopN 排序）
    - 3) 信号生成区（状态机/字段名）禁止修改，确保回测口径一致：
      信号在 t 日收盘产生，订单在 t+1 日开盘成交（next bar open）。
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
    # 0.5) 择时数据接口（不要在此写策略逻辑）
    # ==========================================================
    def read_index_from_mysql(
        symbol_code: str,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        columns: list[str] | None = None,
    ) -> pd.DataFrame:
        """缓存版指数行情读取接口（供策略区使用）"""
        return read_index_cached(symbol_code, df, start_date=start_date, end_date=end_date, columns=columns)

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
    # 1.5) 择时计算区（ONLY timing） 择时非强制启用，需AI自主决策，禁止使用未来数据
    # ==========================================================
    # <editable id="timing">
    # ======示例： 指数择时：指数在60日均线之上才允许买入 ======
    # 注：指数代码可按你的数据源约定替换，比如 "000001.SH"(上证) / "000300.SH"(沪深300)

    timing_ok = pd.Series(True, index=df.index)
    use_index_timing = False
    if use_index_timing:
        idx = read_index_from_mysql(
            "000300.SH",
            columns=["trade_date", "close"],
        )
        if idx is None or idx.empty:
            raise ValueError("index data empty for timing filter")
        if "trade_date" not in idx.columns or "close" not in idx.columns:
            raise ValueError(f"index data missing columns: {idx.columns.tolist()}")

        idx = idx.copy()
        idx["trade_date"] = pd.to_datetime(idx["trade_date"], errors="raise").dt.normalize()
        idx = idx.sort_values("trade_date", kind="mergesort")

        idx["idx_ma_60"] = idx["close"].rolling(60, min_periods=60).mean()
        idx_signal = idx["close"] > idx["idx_ma_60"]

        # 映射回个股 df（按 trade_date 对齐），确保与 df.index 一一对应
        idx_map = pd.Series(idx_signal.to_numpy(dtype=bool), index=idx["trade_date"])
        timing_ok = pd.Series(df["trade_date"].map(idx_map), index=df.index).fillna(False).astype(bool)

        # 如果你希望"指数数据缺失时不阻断买入"，改成：
        # timing_ok = timing_ok.fillna(True).astype(bool)
    # </editable>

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

    # timing_ok 对齐校验并应用（只影响买入）
    timing_ok = align_timing_signal(timing_ok, df)
    buy_cond = buy_cond & timing_ok

    # ==========================================================
    # === SIGNAL BLOCK BEGIN (DO NOT EDIT) ===
    # 3) 信号生成区（DO NOT EDIT）AI不可修改
    # 作用:
    #   - 将 buy_cond/sell_cond 写入 RAW
    #   - 用状态机生成最终 BUY_SIGNAL/SELL_SIGNAL，避免覆盖/串台
    # ==========================================================

    # 如果下一日开盘涨停，则买入信号无效（此处未来数据用法正确，AI不可修改）
    next_open = df["open"].shift(-1)
    prev_close = df["close"].replace(0, np.nan)
    next_open_chg_pct = (next_open / prev_close - 1.0) * 100.0

    code_series = df["stock_code"].astype(str)
    if len(code_series) > 0 and code_series.nunique(dropna=False) == 1:
        code_val = code_series.iloc[0].strip().upper()
        code_no_suffix = code_val.split(".")[0]
        is_bj = code_val.endswith(".BJ") or code_no_suffix.startswith("BJ")
        is_kc = code_no_suffix.startswith("688") or code_no_suffix.startswith("689")
        is_cy = code_no_suffix.startswith("300") or code_no_suffix.startswith("301")
        is_st = code_no_suffix.startswith("ST") or code_no_suffix.startswith("*ST")

        limit_pct_val = 9.8
        if is_kc or is_cy:
            limit_pct_val = 19.8
        if is_bj:
            limit_pct_val = 29.8
        if is_st and not (is_kc or is_cy or is_bj):
            limit_pct_val = 4.9
        limit_pct = pd.Series(limit_pct_val, index=df.index, dtype="float64")
    else:
        code = code_series.str.upper().str.strip()
        code_no_suffix = code.str.split(".").str[0]
        is_bj = code.str.endswith(".BJ") | code_no_suffix.str.startswith("BJ")
        is_kc = code_no_suffix.str.startswith("688") | code_no_suffix.str.startswith("689")
        is_cy = code_no_suffix.str.startswith("300") | code_no_suffix.str.startswith("301")
        is_st = code_no_suffix.str.match(r"^\*?ST")

        limit_pct = pd.Series(9.8, index=df.index)
        limit_pct = limit_pct.mask(is_kc | is_cy, 19.8)
        limit_pct = limit_pct.mask(is_bj, 29.8)
        limit_pct = limit_pct.mask(is_st & ~(is_kc | is_cy | is_bj), 4.9)
    df["next_up_limit_ok"] = next_open_chg_pct < limit_pct
    buy_cond = buy_cond & df["next_up_limit_ok"].fillna(False)

    df["BUY_SIGNAL"] = buy_cond.astype(bool)
    df["SELL_SIGNAL"] = sell_cond.astype(bool)

    df["BUY_SIGNAL_RAW"] = df["BUY_SIGNAL"].copy()
    df["SELL_SIGNAL_RAW"] = df["SELL_SIGNAL"].copy()

    buy_raw = df["BUY_SIGNAL_RAW"].fillna(False).to_numpy(dtype=bool)
    sell_raw = df["SELL_SIGNAL_RAW"].fillna(False).to_numpy(dtype=bool)

    trade_dates = df["trade_date"].dt.strftime("%Y-%m-%d").to_numpy()
    code_val = str(df["stock_code"].iloc[0]) if "stock_code" in df.columns and len(df) > 0 else ""
    buy_trade, sell_trade = apply_trade_state_machine(
        buy_raw,
        sell_raw,
        trade_dates=trade_dates,
        stock_code=code_val,
        print_on_shift=True,
    )

    df["BUY_SIGNAL"] = buy_trade
    df["SELL_SIGNAL"] = sell_trade

    df["direction"] = np.select(
        [df["SELL_SIGNAL"], df["BUY_SIGNAL"]],
        ["sell", "buy"],
        default="",
    )
    # === SIGNAL BLOCK END ===

    validate_sort_spec_columns(df, STRATEGY_META.get("sort_spec"))
    return df
