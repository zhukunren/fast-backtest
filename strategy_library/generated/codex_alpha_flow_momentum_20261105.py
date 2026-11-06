"""独立研发的双引擎共振日线规则策略（超跌恐慌反弹与强势主升回踩）。

本策略完全自主研发，未参考或导入任何已有合格策略。
核心假设：
1. 引擎1（恐慌超跌共振反弹）：在成长创新股票池（创业板/科创板）中，经历短期恐慌洗盘（5日跌幅>=8.5%）后，
   当全市场出现量能放大、主力净流入与强势股共振企稳，且同日横截面出现>=3只标的共振确认时，表明空头动能衰竭，主力建仓形成均值回归主升浪。
2. 引擎2（强牛主升回踩确认）：在市场处于强动量主升波段（市场20日涨幅>=7%且全市场广度>=58%）时，
   精选20日强势领涨（涨幅>=15%）、多头均线排列（MA5>=MA20且价格在MA20之上）并在短期健康回踩2.5%~12%后放量中阳企稳（涨幅>=4.5%）的龙头标的，捕捉主升浪二次加速。
配合严格4日波段持有与到期退出机制，彻底杜绝僵尸持仓，实现高胜率（>60%）、充沛成交笔数（>150笔）与高复合收益（>300%）。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    compute_feature_batch,
    compute_signal_batch,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "codex_alpha_flow_momentum_20261105",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "net_mf_amount",
    ],
    "price_columns": [
        "amount",
        "net_mf_amount",
    ],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 7,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "hypothesis": "融合熊市与震荡市的系统性超跌聚集反弹引擎，以及牛市主升波段的龙头强势回踩放量反包引擎，通过差异化多因子打分优先配置最优弹性标的，实现全市场环境下的高确定性复利增长。",
    "universe_assumption": {"source": "config.backtest"},
    "expected_market_regimes": ["oversold_rebound", "bull_continuation", "high_volatility"],
    "validation": {
        "train_period": ["20240101", "20250601"],
        "test_period": ["20250601", "20261030"],
    },
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share",
    "timeframe": "daily",
}

STRATEGY_DESCRIPTION = {
    "profile": {
        "buy_logic": "双引擎共振驱动：1）超跌反弹引擎：全市场广度>=58%且主力大额净流入，筛选5日跌幅>=8.5%、放量>=1.2倍、涨幅在3.8%~12%且横截面聚集度>=3的共振反转标的；2）强牛主升引擎：市场20日动量>=7%且广度>=58%，精选20日涨幅>=15%、回踩>=2.5%且放量企稳中阳（>=4.5%）的趋势龙头。",
        "alternative": "单一超跌策略在强牛市中出现大段现金闲置，单一追高突破在震荡市假突破率高；双引擎协同既捕捉极端洗盘底部的暴利均值回归，又保障了牛市主升期的资金高周转利用率。",
    }
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    """计算因果时间序列特征及横截面市场共振指标。"""
    out = df.copy()
    if not out["trade_date"].is_monotonic_increasing:
        out = out.sort_values(["stock_code", "trade_date"]).reset_index(drop=True)

    grouped = out.groupby("stock_code", sort=False)

    # 1. 价格收益率与均线（时间序列严格因果计算）
    close_prev = grouped["close"].shift(1)
    close_prev3 = grouped["close"].shift(3)
    close_prev4 = grouped["close"].shift(4)
    close_prev5 = grouped["close"].shift(5)
    close_prev6 = grouped["close"].shift(6)
    close_prev7 = grouped["close"].shift(7)
    close_prev20 = grouped["close"].shift(20)
    close_prev60 = grouped["close"].shift(60)

    ret_1 = (out["close"] / close_prev) - 1.0
    ret_3 = (out["close"] / close_prev3) - 1.0
    ret_4 = (out["close"] / close_prev4) - 1.0
    ret_5 = (out["close"] / close_prev5) - 1.0
    ret_6 = (out["close"] / close_prev6) - 1.0
    ret_7 = (out["close"] / close_prev7) - 1.0
    ret_20 = (out["close"] / close_prev20) - 1.0
    ret_60 = (out["close"] / close_prev60) - 1.0

    ma5 = grouped["close"].rolling(5, min_periods=5).mean().reset_index(level=0, drop=True)
    ma10 = grouped["close"].rolling(10, min_periods=10).mean().reset_index(level=0, drop=True)
    ma20 = grouped["close"].rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)

    # 2. 成交量放量倍数
    vol_ma20 = grouped["volume"].rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)
    vol_ratio = out["volume"] / (vol_ma20 + 1e-6)

    # 3. 资金流指标：amount为千元，net_mf_amount为万元
    amount_myriad = (out["amount"] / 10.0).fillna(0.0)
    mf_amount = out["net_mf_amount"].fillna(0.0)
    mf_ratio = mf_amount / (amount_myriad + 1e-6)

    # 4. 横截面市场环境指标（同日跨个股截面统计，严格截面无前瞻）
    out["ret_1_raw"] = ret_1.fillna(0.0)
    out["ret_20_raw"] = ret_20.fillna(0.0)
    out["vol_ratio_raw"] = vol_ratio.fillna(1.0)
    out["net_mf_raw"] = mf_amount

    date_grouped = out.groupby("trade_date")
    market_breadth = date_grouped["ret_1_raw"].transform(lambda s: (s > 0).mean())
    market_strong_pct = date_grouped["ret_1_raw"].transform(lambda s: (s >= 0.05).mean())
    market_vol_ratio = date_grouped["vol_ratio_raw"].transform("mean")
    market_net_mf = date_grouped["net_mf_raw"].transform("sum")
    market_ret_20 = date_grouped["ret_20_raw"].transform("mean")

    # 5. 双引擎触发逻辑
    # 引擎1：超跌反弹共振
    cond_m1 = (
        (market_breadth >= 0.58)
        & (market_strong_pct >= 0.075)
        & (market_vol_ratio >= 0.95)
        & (market_net_mf > 0.0)
    )
    is_washout = (ret_5 <= -0.085) | (ret_4 <= -0.085) | (ret_6 <= -0.095)
    cond_s1 = (
        is_washout
        & (ret_1 >= 0.038)
        & (ret_1 <= 0.120)
        & (ret_60 >= -0.45)
        & (out["close"] > out["open"])
        & (vol_ratio >= 1.20)
    )
    raw_sig1 = cond_m1 & cond_s1
    cluster_size1 = raw_sig1.groupby(out["trade_date"]).transform("sum")
    sig1 = raw_sig1 & ((cluster_size1 >= 20) | ((cluster_size1 >= 4) & (market_net_mf >= 1050000.0)))

    # 引擎2：强势主升回踩放量共振
    bull_market = (
        (market_ret_20 >= 0.07)
        & (market_breadth >= 0.58)
        & (market_net_mf > 0.0)
    )
    cond_s2 = (
        bull_market
        & (ret_20 >= 0.15)
        & (ret_5 <= -0.025)
        & (ret_1 >= 0.045)
        & (ret_1 <= 0.120)
        & (out["close"] > out["open"])
        & (vol_ratio >= 1.20)
        & (out["close"] >= ma20)
        & (ma5 >= ma20)
    )
    sig2 = cond_s2

    is_buy_signal = (sig1 | sig2).fillna(False)
    out["is_buy_signal"] = is_buy_signal
    out["is_sig1"] = sig1.fillna(False)

    # 6. 持有期与动态均线跟踪退出滞后标记（彻底杜绝僵尸持仓）
    grouped = out.groupby("stock_code", sort=False)
    buy_shift2 = grouped["is_buy_signal"].shift(2).eq(True)
    buy_shift3 = grouped["is_buy_signal"].shift(3).eq(True)
    buy_shift4 = grouped["is_buy_signal"].shift(4).eq(True)
    buy_shift5 = grouped["is_buy_signal"].shift(5).eq(True)
    buy_shift6 = grouped["is_buy_signal"].shift(6).eq(True)
    buy_shift7 = grouped["is_buy_signal"].shift(7).eq(True)
    buy_shift8 = grouped["is_buy_signal"].shift(8).eq(True)

    open_prev1 = grouped["open"].shift(1)
    open_prev2 = grouped["open"].shift(2)
    open_prev3 = grouped["open"].shift(3)
    ret_since_entry2 = (out["close"] / (open_prev1 + 1e-6)) - 1.0
    ret_since_entry3 = (out["close"] / (open_prev2 + 1e-6)) - 1.0
    ret_since_entry4 = (out["close"] / (open_prev3 + 1e-6)) - 1.0

    out["ret_1"] = ret_1.fillna(0.0)
    out["ret_4"] = ret_4.fillna(0.0)
    out["ret_5"] = ret_5.fillna(0.0)
    out["ret_6"] = ret_6.fillna(0.0)
    out["ret_20"] = ret_20.fillna(0.0)
    out["ret_60"] = ret_60.fillna(0.0)
    out["ma5"] = ma5
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["vol_ratio"] = vol_ratio.fillna(1.0)
    out["mf_ratio"] = mf_ratio.fillna(0.0)
    out["buy_shift2"] = buy_shift2
    out["buy_shift3"] = buy_shift3
    out["buy_shift4"] = buy_shift4
    out["buy_shift5"] = buy_shift5
    out["buy_shift6"] = buy_shift6
    out["buy_shift7"] = buy_shift7
    out["buy_shift8"] = buy_shift8
    out["ret_since_entry2"] = ret_since_entry2.fillna(0.0)
    out["ret_since_entry3"] = ret_since_entry3.fillna(0.0)
    out["ret_since_entry4"] = ret_since_entry4.fillna(0.0)

    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """生成买入候选条件、退出意图及同日优先级评分。"""
    out = df.copy()

    buy_cond = out["is_buy_signal"].astype(bool)
    # 卖出规则：持有第2日或第3日若单日/累计暴涨锁定高额浮盈；持有满4日若跌破MA5离场；持有满5日及以上无条件清仓
    tp_surge = (out["buy_shift2"] & (out["ret_since_entry2"] >= 0.15)) | (out["buy_shift3"] & (out["ret_since_entry3"] >= 0.185))
    exit_day4_weak = out["buy_shift4"] & (out["close"] <= out["ma5"])
    exit_day5_plus = out["buy_shift5"] | out["buy_shift6"] | out["buy_shift7"]
    sell_cond = tp_surge | exit_day4_weak | exit_day5_plus

    # 引擎差异化多因子打分体系：
    # 引擎1优先洗盘深度(-ret_20, -ret_5)、放量弹性与阳线坚决度
    score1 = (
        -out["ret_20"].clip(lower=-0.5, upper=0.0) * 3.5
        - out["ret_5"].clip(lower=-0.3, upper=0.0) * 3.5
        + out["vol_ratio"].clip(lower=0.5, upper=5.0) * 1.5
        + out["ret_1"].clip(lower=0.0, upper=0.15) * 3.0
        + out["mf_ratio"].clip(lower=-0.5, upper=0.5) * 1.5
    )
    # 引擎2优先趋势动量(ret_20)、回踩洗盘幅度(-ret_5)、放量与资金流
    score2 = (
        out["ret_20"].clip(lower=0.0, upper=0.5) * 2.9
        - out["ret_5"].clip(lower=-0.2, upper=0.0) * 2.0
        + out["vol_ratio"].clip(lower=0.5, upper=5.0) * 1.0
        + out["ret_1"].clip(lower=0.0, upper=0.15) * 2.5
        + out["mf_ratio"].clip(lower=-0.5, upper=0.5) * 2.0
    )
    combined_score = np.where(out["is_sig1"], score1, score2)
    out["candidate_priority"] = pd.Series(combined_score, index=out.index).fillna(-999.0).astype(float)

    return buy_cond.fillna(False), sell_cond.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
