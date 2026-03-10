"""
技术指标计算函数库
"""
import numpy as np
import pandas as pd


def _compute_true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    prev_close = close.shift(1)
    tr_df = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    )
    return tr_df.max(axis=1)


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


def compute_MACD(series: pd.Series, fast_period: int = 12, slow_period: int = 26, signal_period: int = 9):
    """MACD指标"""
    fast_ema = series.ewm(span=fast_period, adjust=False).mean()
    slow_ema = series.ewm(span=slow_period, adjust=False).mean()
    macd = fast_ema - slow_ema
    signal = macd.ewm(span=signal_period, adjust=False).mean()
    return macd, signal


def compute_Bollinger_Bands(series: pd.Series, period: int = 20, num_std: float = 2):
    """布林带"""
    rolling_mean = series.rolling(window=period).mean()
    rolling_std = series.rolling(window=period).std()
    upper_band = rolling_mean + (rolling_std * num_std)
    lower_band = rolling_mean - (rolling_std * num_std)
    return upper_band, rolling_mean, lower_band


def compute_ATR(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    """ATR平均真实波幅"""
    tr = _compute_true_range(high, low, close)
    atr = tr.rolling(window=period, min_periods=period).mean()
    return atr


def compute_KDJ(high: pd.Series, low: pd.Series, close: pd.Series,
                period: int = 9, k_smooth: int = 3, d_smooth: int = 3):
    """KDJ指标"""
    low_min = low.rolling(window=period, min_periods=period).min()
    high_max = high.rolling(window=period, min_periods=period).max()
    span = (high_max - low_min).replace(0, np.nan)
    rsv = ((close - low_min) / span * 100).fillna(50.0)
    if len(rsv) == 0:
        empty = pd.Series(dtype="float64", index=close.index)
        return empty, empty, empty

    k_in = rsv.copy()
    k_in.iloc[0] = 50.0
    K = k_in.ewm(alpha=1.0 / float(k_smooth), adjust=False).mean()

    d_in = K.copy()
    d_in.iloc[0] = 50.0
    D = d_in.ewm(alpha=1.0 / float(d_smooth), adjust=False).mean()
    J = 3 * K - 2 * D
    return K, D, J


def compute_ADX(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14):
    """ADX平均趋向指数"""
    up_move = high.diff()
    down_move = low.diff()
    plus_dm = ((up_move > down_move) & (up_move > 0)) * up_move
    minus_dm = ((down_move > up_move) & (down_move > 0)) * (-down_move)

    tr = _compute_true_range(high, low, close)
    tr_sum = tr.rolling(window=period, min_periods=period).sum()

    plus_di = 100 * (plus_dm.rolling(window=period, min_periods=period).sum() / tr_sum)
    minus_di = 100 * (minus_dm.rolling(window=period, min_periods=period).sum() / tr_sum)
    dx = 100 * ((plus_di - minus_di).abs() / (plus_di + minus_di))
    adx = dx.rolling(window=period, min_periods=period).mean()
    return plus_di, minus_di, adx


def compute_CCI(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 20) -> pd.Series:
    """CCI商品通道指标"""
    tp = (high + low + close) / 3
    ma = tp.rolling(window=period).mean()
    md = (tp - ma).abs().rolling(window=period).mean()
    cci = (tp - ma) / (0.015 * md)
    return cci


def compute_OBV(close: pd.Series, volume: pd.Series) -> pd.Series:
    """OBV平衡成交量"""
    direction = np.sign(close.diff())
    direction.iloc[0] = 0
    obv = (volume * direction).fillna(0).cumsum()
    return obv


def compute_SMA(series: pd.Series, window: int) -> pd.Series:
    """简单移动平均"""
    return series.rolling(window=window, min_periods=window).mean()


def compute_EMA(series: pd.Series, span: int) -> pd.Series:
    """指数移动平均"""
    return series.ewm(span=span, adjust=False).mean()


def compute_momentum(series: pd.Series, period: int = 10) -> pd.Series:
    """动量指标"""
    return series.diff(period)


def compute_ROC(series: pd.Series, period: int = 10) -> pd.Series:
    """变化率指标"""
    return series.pct_change(period) * 100


def compute_volatility(series: pd.Series, period: int = 10) -> pd.Series:
    """波动率"""
    return series.pct_change().rolling(window=period).std()


def compute_williams_r(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    """威廉指标"""
    hh = high.rolling(window=period).max()
    ll = low.rolling(window=period).min()
    wr = -100 * ((hh - close) / (hh - ll))
    return wr


def compute_MFI(high: pd.Series, low: pd.Series, close: pd.Series, volume: pd.Series, period: int = 14) -> pd.Series:
    """资金流量指标"""
    tp = (high + low + close) / 3
    mf = tp * volume
    positive_flow = mf.where(tp > tp.shift(), 0)
    negative_flow = mf.where(tp < tp.shift(), 0)
    positive_sum = positive_flow.rolling(window=period).sum()
    negative_sum = negative_flow.rolling(window=period).sum()
    mfi = 100 * (positive_sum / (positive_sum + negative_sum))
    return mfi


def compute_VWAP(high: pd.Series, low: pd.Series, close: pd.Series, volume: pd.Series) -> pd.Series:
    """成交量加权平均价"""
    typical_price = (high + low + close) / 3
    vol = pd.to_numeric(volume, errors="coerce").fillna(0.0)
    amt = (typical_price * vol).fillna(0.0)
    if isinstance(typical_price.index, pd.DatetimeIndex):
        grp = typical_price.index.normalize()
        c_amt = amt.groupby(grp, sort=False).cumsum()
        c_vol = vol.groupby(grp, sort=False).cumsum()
    else:
        c_amt = amt.cumsum()
        c_vol = vol.cumsum()
    vwap = c_amt / c_vol.replace(0, np.nan)
    return vwap
