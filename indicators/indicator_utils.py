"""
技术指标计算函数库
"""
import numpy as np
import pandas as pd


def compute_RSI(series: pd.Series, period: int = 14) -> pd.Series:
    """
    RSI 相对强弱指数（Relative Strength Index）

    RSI 用于衡量股票价格涨跌的强度，取值范围 0-100。
    - RSI > 70：超买信号，价格可能下跌
    - RSI < 30：超卖信号，价格可能上涨
    - 50：中性点

    计算方法：
    1. 计算相邻收盘价的变化量（delta）
    2. 分离正变化（gain）和负变化（loss）
    3. 计算一定周期内的平均收益和平均损失
    4. RS = 平均收益 / 平均损失
    5. RSI = 100 - (100 / (1 + RS))

    Args:
        series: 价格序列（通常为收盘价）
        period: 计算周期，默认14天

    Returns:
        RSI 序列，取值 0-100

    Examples:
        >>> import pandas as pd
        >>> prices = pd.Series([100, 102, 101, 103, 105, 104, 106, 108])
        >>> rsi = compute_RSI(prices, period=3)
        >>> print(rsi.tail())
    """
    delta = series.diff()
    # 分离上升和下降
    # gain: 当价格上升时为涨幅，否则为 0
    # loss: 当价格下降时为跌幅，否则为 0
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    # 计算平均收益和平均损失
    avg_gain = gain.rolling(window=period, min_periods=period).mean()
    avg_loss = loss.rolling(window=period, min_periods=period).mean()

    # 计算强弱指数，处理 avg_loss=0 的情况
    rs = avg_gain / avg_loss.replace(0, np.nan)

    # RSI 计算公式
    rsi = 100 - (100 / (1 + rs))
    return rsi


__all__ = ["compute_RSI"]
