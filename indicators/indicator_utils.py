"""
技术指标计算函数库
"""
import numpy as np
import pandas as pd


def compute_RSI(series: pd.Series, period: int = 14) -> pd.Series:
    """RSI相对强弱指数"""
    delta = series.diff()
    gain = (delta.where(delta > 0, 0)).fillna(0)
    loss = (-delta.where(delta < 0, 0)).fillna(0)
    avg_gain = gain.rolling(window=period).mean()
    avg_loss = loss.rolling(window=period).mean()
    rs = avg_gain / avg_loss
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
    hl = high - low
    hc = (high - close.shift()).abs()
    lc = (low - close.shift()).abs()
    tr = hl.combine(hc, max).combine(lc, max)
    atr = tr.rolling(window=period).mean()
    return atr


def compute_KDJ(high: pd.Series, low: pd.Series, close: pd.Series,
                period: int = 9, k_smooth: int = 3, d_smooth: int = 3):
    """KDJ指标"""
    low_min = low.rolling(window=period, min_periods=1).min()
    high_max = high.rolling(window=period, min_periods=1).max()
    rsv = (close - low_min) / (high_max - low_min) * 100

    K = pd.Series(index=close.index, dtype='float64')
    D = pd.Series(index=close.index, dtype='float64')
    K.iloc[0] = 50
    D.iloc[0] = 50

    for i in range(1, len(close)):
        K.iloc[i] = (1 - 1/k_smooth) * K.iloc[i - 1] + (1/k_smooth) * rsv.iloc[i]
        D.iloc[i] = (1 - 1/d_smooth) * D.iloc[i - 1] + (1/d_smooth) * K.iloc[i]

    J = 3 * K - 2 * D
    return K, D, J


def compute_ADX(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14):
    """ADX平均趋向指数"""
    up_move = high.diff()
    down_move = low.diff()
    plus_dm = ((up_move > down_move) & (up_move > 0)) * up_move
    minus_dm = ((down_move > up_move) & (down_move > 0)) * (-down_move)

    hl = high - low
    hc = (high - close.shift()).abs()
    lc = (low - close.shift()).abs()
    tr = hl.combine(hc, max).combine(lc, max)
    tr_sum = tr.rolling(window=period).sum()

    plus_di = 100 * (plus_dm.rolling(window=period).sum() / tr_sum)
    minus_di = 100 * (minus_dm.rolling(window=period).sum() / tr_sum)
    dx = 100 * ((plus_di - minus_di).abs() / (plus_di + minus_di))
    adx = dx.rolling(window=period).mean()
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
    return series.rolling(window=window, min_periods=1).mean()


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
    vwap = (typical_price * volume).cumsum() / volume.cumsum()
    return vwap
