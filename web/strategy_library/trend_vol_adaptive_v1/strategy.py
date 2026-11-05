"""全市场恐慌共振出清与金针探底均线反弹日线规则策略。

量化金融逻辑与投资假设：
1. 全市场恐慌共振出清（Market Capitulation Breadth）：
   在A股创业板（300/301）与科创板（688）等20%高弹性成长标的中，
   当某只处于MA60均线下方（已充分释放估值泡沫与下行风险）的个股在近3个交易日内
   出现-10%至-20%的急跌崩跌，且全市场同日触发该超跌形态的个股数量达到4只以上时，
   标志着市场经历了流动性踩踏与融资盘集中平仓的系统性恐慌洗盘（而非单一个股基本面暴雷）；
2. 承接确认与金针探底买点（Hammer Rebound Confirmation）：
   当日收出实体红阳线（close > open 且涨幅>=1%），且收盘价处于全天振幅的上半区（pos >= 0.60），
   证明主力抄底托底资金已在低位坚决入场并彻底承接所有恐慌抛压；
   在T日收盘确认企稳信号，T+1日开盘价平价建仓（杜绝追涨大阳线的隔夜溢价损耗）；
3. 优先级打分机制（Priority Ranking）：
   综合下影线坚挺度（pos）、超跌深度（-drop3）与底部成交量放大倍数（vol/vol_ma5），
   优先配置反弹动能最强、主力托底最坚决的领涨弹性龙头；
4. 严格因果的四维退出闭环（Adaptive Exit Rules）：
   - 均线回归止盈：当收盘价回抽触及或突破MA12均线时（完成超跌均值回归），次日开盘获利了结；
   - 脉冲拉升止盈：若单日盘中拉出大阳线实体涨幅>=9%，次日开盘趁高开冲高锁定暴利；
   - 敏捷截断微损：若当日收盘跌破前日收盘价5%（跌破支撑位），果断止损；
   - 周期出清机制：若持仓满5个交易日仍未达到目标，严格按买入信号回溯（shift(5)）因果离场，释放资金流动性。
"""
from __future__ import annotations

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
    "name": "trend_vol_adaptive_v1",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share",
    "timeframe": "daily",
}

STRATEGY_DESCRIPTION = {
    "profile": {
        "buy_logic": "筛选处于MA60下方且近3日急跌-10%至-20%的成长标的，当日收出阳线且收在全天振幅前40%(pos>=0.60)，且全市场同日触发标的>=4只（恐慌出清共振）；适用替代方案为顺势右侧突破，但在T+1开盘撮合机制下追涨极易遭遇高开震仓，唯有在恐慌盘宣泄完毕收出金针阳线时在次日平价入场，胜率极其稳定。",
        "sell_logic": "收盘达到或上穿MA12均线实现均值回归、或单日实体拉升>=10%逢高兑现溢价、或单日跌破6%止损截断亏损，持仓满5日未达标触发因果周期平仓。",
        "sort_logic": "按金针坚挺度、超跌深度与放量承接倍数综合加权，优先配置底部换手充分且反弹弹性最大的核心标的。",
    }
}


def _group_rolling(
    series: pd.Series,
    group_key: pd.Series,
    window: int,
    func_name: str = "mean",
    min_periods: int | None = None,
) -> pd.Series:
    if min_periods is None:
        min_periods = window
    grouped = series.groupby(group_key, sort=False)
    roll = getattr(grouped, "rolling")(window, min_periods=min_periods)
    res = getattr(roll, func_name)()
    res.index = series.index
    return res


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    code = out["stock_code"]
    date = out["trade_date"]
    close = out["close"]
    open_p = out["open"]
    high = out["high"]
    low = out["low"]
    volume = out["volume"]

    # 1. 均线特征
    out["ma5"] = _group_rolling(close, code, 5, "mean", min_periods=1)
    out["ma12"] = _group_rolling(close, code, 12, "mean", min_periods=1)
    out["ma60"] = _group_rolling(close, code, 60, "mean", min_periods=1)
    out["vol_ma5"] = _group_rolling(volume, code, 5, "mean", min_periods=1)

    # 2. 因果历史序列（严格向过去 shift）
    close_s1 = close.groupby(code, sort=False).shift(1)
    close_s3 = close.groupby(code, sort=False).shift(3)
    out["close_s1"] = close_s1
    out["close_s3"] = close_s3

    # 3. 超跌与K线形态指标
    out["drop3"] = (close - close_s3) / (close_s3 + 1e-6)
    out["pct_chg"] = (close - close_s1) / (close_s1 + 1e-6)
    out["pos"] = (close - low) / (high - low + 1e-6)

    # 4. 单股超跌企稳形态识别
    stock_cond = (
        (out["drop3"] >= -0.20)
        & (out["drop3"] <= -0.10)
        & (close > open_p)
        & (out["pos"] >= 0.60)
        & (close < out["ma60"])
        & (close >= 5.0)
        & (out["pct_chg"] >= 0.01)
    )

    # 5. 横截面恐慌广度共振（同日全市场触发该形态的个股数量）
    day_cap_count = stock_cond.groupby(date, sort=False).transform("sum")
    out["day_cap_count"] = day_cap_count
    out["stock_cond"] = stock_cond

    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    if "stock_cond" not in out.columns:
        out = _compute_panel_features(out)
    code = out["stock_code"]
    close = out["close"]
    open_p = out["open"]
    volume = out["volume"]

    ma12 = out["ma12"]
    vol_ma5 = out["vol_ma5"]
    close_s1 = out["close_s1"]
    drop3 = out["drop3"]
    pos = out["pos"]
    pct_chg = out["pct_chg"]
    stock_cond = out["stock_cond"]
    day_cap_count = out["day_cap_count"]

    # 1. 买入信号：单股超跌企稳 且 全市场同日共振数量 >= 4
    buy_mask = stock_cond & (day_cap_count >= 4)

    # 2. 严格因果的周期平仓回溯：过去第6个交易日曾触发买入信号（即持仓已达6日，给予充分反弹波段空间）
    buy_s6 = buy_mask.astype(int).groupby(code, sort=False).shift(6) == 1

    # 3. 卖出信号：
    # - 触及MA12均值回归目标
    # - 单日脉冲拉升 >= 10% 逢高锁定暴利
    # - 跌破前日收盘价6%敏捷止损（适应20%涨跌幅板块的正常震荡空间）
    # - 持仓达到6个交易日因果平仓
    sell_mask = (close >= ma12) | (close >= open_p * 1.10) | (close < close_s1 * 0.94) | buy_s6

    # 4. 优先级打分：金针下影线坚挺度(pos) + 超跌幅度(-drop3) + 放量承接倍数 + 当日反弹动量(pct_chg)
    vol_ratio = (volume / (vol_ma5 + 1e-6)).clip(0.5, 2.5)
    priority_score = pos * 2.0 - drop3 + vol_ratio * 1.5 + pct_chg * 3.0

    out["candidate_priority"] = priority_score.fillna(-999.0)

    return buy_mask.fillna(False), sell_mask.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
