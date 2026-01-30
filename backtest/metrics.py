"""
回测指标计算模块 - 性能分析和指标计算

包含功能：
- 最大回撤计算
- 日度净值曲线构建
- 完整回测指标计算（20+指标）
"""
from __future__ import annotations

from typing import Tuple, Dict, Any, Optional
from pathlib import Path

import numpy as np
import pandas as pd

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import get_config
from core.execution_policy import get_execution_policy
from core.validation import maybe_validate_metrics
from .trade_builder import build_trades_from_signals


def compute_max_drawdown(series: pd.Series) -> float:
    """
    计算最大回撤率

    最大回撤率 = (最低点 - 最高点) / 最高点，取绝对值

    Args:
        series: 净值序列

    Returns:
        最大回撤率（0.0 ~ 1.0），例如 0.15 表示 15%

    Examples:
        >>> import pandas as pd
        >>> nv = pd.Series([1.0, 1.1, 1.05, 0.95, 1.2])
        >>> dd = compute_max_drawdown(nv)
        >>> print(f"Max drawdown: {dd:.2%}")  # Max drawdown: 13.64%
    """
    if len(series) == 0:
        return 0.0

    roll_max = series.cummax()
    drawdown = (series - roll_max) / roll_max
    max_drawdown = drawdown.min()

    return abs(max_drawdown)


def build_daily_equity_curve(df: pd.DataFrame, trades_df: pd.DataFrame, initial_capital: float = 1) -> pd.DataFrame:
    """
    从信号数据构建日度净值曲线

    核心算法：
    1. 从 direction 列提取买卖信号，构建持仓状态序列
    2. 根据执行策略（next_open/close_price）计算日收益
    3. 累积计算净值曲线

    持仓状态转换逻辑（状态机）：
    - prev=0（空仓），entry=True（买信号）→ curr=1（建仓）
    - prev=0（空仓），entry=True & exit=True & no_intraday → curr=1（建仓，当天卖出拒绝）
    - prev=1（持仓），exit=True（卖信号）→ curr=0（平仓）
    - 否则持有前一状态

    收益计算模式（基于 execution_policy）：
    1. next_open 模式（默认）：
       - 当天建仓：从 open 到 close（当日收益）
       - 持仓期间：close-to-close（隔日收益）
       - 当天平仓：从 open 到 close（平仓日收益）

    2. close_price 模式：
       - 所有情况：close-to-close（隔日收益）

    Args:
        df: OHLCV数据，必须包含 direction 列，索引为 trade_date
        trades_df: 交易记录（用于兼容性，当前未使用）
        initial_capital: 初始资金，默认 1.0（用于归一化）

    Returns:
        包含以下列的 DataFrame：
        - equity: 净值序列（考虑初始资金）
        - position: 持仓状态（0=空仓，1=持仓）
        - daily_return: 日收益率

    Raises:
        KeyError: 如果 df 缺少 direction 列

    Examples:
        >>> import pandas as pd
        >>> df = pd.DataFrame({
        ...     'open': [100, 101, 102],
        ...     'close': [101, 102, 101],
        ...     'direction': ['buy', '', 'sell']
        ... })
        >>> result = build_daily_equity_curve(df, None, initial_capital=10000)
        >>> print(result[['position', 'daily_return', 'equity']].head())
    """
    df = df.copy()
    df.columns = df.columns.astype(str).str.lower()
    policy = get_execution_policy()

    if 'trade_date' in df.columns:
        df = df.set_index('trade_date')

    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index)
    df.sort_index(inplace=True)

    if 'direction' not in df.columns:
        raise KeyError("df 缺少 'direction' 列，无法构建净值曲线。")

    directions = df['direction'].fillna('')
    n = len(df)

    entry = directions.shift(1).eq("buy").fillna(False).to_numpy(dtype=bool)
    exit_ = directions.eq("sell").fillna(False).to_numpy(dtype=bool)

    allow_intraday = bool(getattr(policy, "allow_intraday", False))

    positions = np.zeros(n, dtype=int)
    prev = 0
    for i in range(n):
        e = entry[i]
        x = exit_[i]
        if prev == 0 and e:
            if x and (not allow_intraday):
                curr = 1
            else:
                curr = 0 if x else 1
        elif prev == 1 and x:
            curr = 0
        else:
            curr = prev
        positions[i] = curr
        prev = curr

    open_arr = df['open'].to_numpy(dtype="float64")
    close_arr = df['close'].to_numpy(dtype="float64")
    prev_close = np.roll(close_arr, 1)
    prev_close[0] = 0.0

    oc_return = np.zeros(n, dtype="float64")
    oc_mask = open_arr != 0
    if oc_mask.any():
        oc_return[oc_mask] = close_arr[oc_mask] / open_arr[oc_mask] - 1.0

    cc_return = np.zeros(n, dtype="float64")
    cc_mask = prev_close != 0
    if cc_mask.any():
        cc_return[cc_mask] = close_arr[cc_mask] / prev_close[cc_mask] - 1.0
    cc_return[0] = 0.0

    prev_pos = np.roll(positions, 1)
    prev_pos[0] = 0
    if allow_intraday:
        mask_intraday = (prev_pos == 0) & entry & exit_
        mask_open_only = (prev_pos == 0) & entry & (~exit_)
    else:
        mask_intraday = np.zeros(n, dtype=bool)
        mask_open_only = (prev_pos == 0) & entry
    mask_hold = (prev_pos == 1) & (~exit_)
    mask_close = (prev_pos == 1) & exit_

    daily_returns = np.zeros(n, dtype="float64")
    if policy.sell_timing == "next_open":
        daily_returns[mask_open_only | mask_intraday] = oc_return[mask_open_only | mask_intraday]
        daily_returns[mask_hold] = cc_return[mask_hold]
        oc_prev = np.zeros(n, dtype="float64")
        if cc_mask.any():
            oc_prev[cc_mask] = open_arr[cc_mask] / prev_close[cc_mask] - 1.0
        daily_returns[mask_close] = oc_prev[mask_close]
    else:
        daily_returns[mask_open_only | mask_intraday] = oc_return[mask_open_only | mask_intraday]
        daily_returns[mask_hold | mask_close] = cc_return[mask_hold | mask_close]

    equity_curve = np.cumprod(1 + daily_returns) * initial_capital
    return pd.DataFrame(
        {'equity': equity_curve, 'position': positions, 'daily_return': daily_returns},
        index=df.index
    )


def backtest_results(df: pd.DataFrame, initial_capital: float = 1, stock_code: str = None,
                     signal_df: pd.DataFrame = None) -> Tuple[Dict[str, Any], pd.DataFrame, pd.DataFrame]:
    """
    计算回测综合指标

    从价格数据和交易信号生成完整的回测报告，包括收益、风险、效率等指标。

    指标分类：

    1. **收益指标**：
       - 累计收益率: (end_equity - start_equity) / start_equity
       - 超额收益率: 策略收益 - 基准收益
       - 同期标的涨跌幅: 作为收益基准

    2. **交易统计**：
       - 交易笔数: 完整买卖对数
       - 胜率: 盈利交易数 / 总交易数
       - 单笔平均收益: 平均每笔交易的收益
       - 持仓/空仓天数

    3. **风险指标**：
       - 最大回撤: max((peak - value) / peak)，负数表示
       - 年化波动率: 日收益率标准差 * sqrt(252)

    4. **效率指标（风险调整收益）**：
       - 夏普比率（Sharpe）: (日均收益 / 日收益波动) * sqrt(252)，无风险利率=0
       - 信息比率（Information Ratio）: (日均超额收益 / 日超额收益波动) * sqrt(252)
       - 贝塔系数: 策略与基准的协方差 / 基准方差（衡量系统风险）

    Args:
        df: OHLCV数据，索引为 trade_date，必需列：open, close
        initial_capital: 初始资金，用于净值计算（默认 1.0，即100%收益率制）
        stock_code: 股票代码，仅用于结果标识
        signal_df: 可选的外部信号DataFrame，若提供则覆盖 df 的 direction 列

    Returns:
        元组 (result_dict, trades_df, equity_curve)：
        - result_dict: 所有指标的字典，含有 20+ 个关键指标
        - trades_df: 每笔交易的详细记录（entry_date, entry_price, exit_date, exit_price, 盈亏等）
        - equity_curve: 日度净值时间序列，含 equity, position, daily_return 列

    Raises:
        KeyError: 如果缺少必需列（direction）
        ValueError: 如果 trade_date 包含 NaT

    Notes:
        - 所有百分比指标自动格式化为 "X.XX%" 字符串
        - NaN 值表示无法计算（如胜率在无交易时）
        - 基准收益由 start_price 到 end_price 的涨跌幅定义

    Examples:
        >>> df_result, trades, equity = backtest_results(df, initial_capital=10000, stock_code='000001.SZ')
        >>> print(f"累计收益率: {df_result['累计收益率']}")
        >>> print(f"最大回撤: {df_result['最大回撤']}")
        >>> print(f"夏普比率: {df_result['年化夏普比率']}")
    """
    df = df.copy()
    df.columns = df.columns.astype(str).str.lower()

    if 'trade_date' in df.columns:
        df['trade_date'] = pd.to_datetime(df['trade_date'], errors='raise')
        if df['trade_date'].isna().any():
            bad = df.loc[df['trade_date'].isna()].head(5).to_dict(orient="records")
            raise ValueError(f"df.trade_date 存在 NaT: {bad}")
        df = df.set_index('trade_date')

    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index)
    df.sort_index(inplace=True)

    if signal_df is not None:
        sig = signal_df.copy()
        sig.columns = sig.columns.astype(str).str.lower()
        if 'trade_date' in sig.columns:
            sig['trade_date'] = pd.to_datetime(sig['trade_date'], errors='raise')
            sig = sig.set_index('trade_date')
        if not isinstance(sig.index, pd.DatetimeIndex):
            sig.index = pd.to_datetime(sig.index)
        sig.sort_index(inplace=True)
        if 'direction' not in sig.columns:
            raise KeyError("signal_df 必须包含 'direction' 列。")
        df['direction'] = sig['direction'].reindex(df.index)

    trades_df = build_trades_from_signals(df, stock_code=stock_code)
    equity_curve = build_daily_equity_curve(df, trades_df, initial_capital=initial_capital)

    first_day = df.index[0]
    last_day = df.index[-1]
    if 'open' in df.columns and 'close' in df.columns:
        start_price = df.loc[first_day, 'open']
        end_price = df.loc[last_day, 'close']
        benchmark_return = end_price / start_price - 1 if start_price != 0 else np.nan
    else:
        benchmark_return = np.nan

    start_equity = equity_curve['equity'].iloc[0]
    end_equity = equity_curve['equity'].iloc[-1]
    strategy_return = end_equity / start_equity - 1
    excess_return = strategy_return - benchmark_return if not np.isnan(benchmark_return) else np.nan

    if trades_df.empty:
        max_trade = min_trade = avg_trade = None
        num_trades = pos_trades = neg_trades = zero_trades = 0
        win_rate = None
    else:
        eps = 1e-8
        max_trade = trades_df['盈亏'].max()
        min_trade = trades_df['盈亏'].min()
        avg_trade = trades_df['盈亏'].mean()
        num_trades = len(trades_df)
        pos_trades = (trades_df['盈亏'] > 0).sum()
        neg_trades = (trades_df['盈亏'] < 0).sum()
        zero_trades = (trades_df['盈亏'].abs() <= eps).sum()
        win_rate = pos_trades / num_trades if num_trades else None

    if 'position' in equity_curve.columns:
        holding_days = int((equity_curve['position'] == 1).sum())
        noholding_days = int((equity_curve['position'] == 0).sum())
    else:
        holding_days = noholding_days = 0

    rolling_max = equity_curve['equity'].cummax()
    drawdown = equity_curve['equity'] / rolling_max - 1
    max_drawdown = drawdown.min()

    daily_returns = equity_curve['equity'].pct_change().fillna(0)
    sharpe_ratio = (daily_returns.mean() / daily_returns.std()) * np.sqrt(252) if daily_returns.std() != 0 else np.nan

    annual_volatility = daily_returns.std() * np.sqrt(252)
    benchmark_daily = df['close'].pct_change().fillna(0)
    daily_excess = daily_returns - benchmark_daily
    info_ratio = (daily_excess.mean() / daily_excess.std()) * np.sqrt(252) if daily_excess.std() != 0 else np.nan
    cov_val = np.cov(daily_returns.to_numpy(), benchmark_daily.to_numpy())[0, 1]
    var_bench = benchmark_daily.var()
    beta = cov_val / var_bench if var_bench != 0 else np.nan

    trade_mul = avg_trade * num_trades if avg_trade is not None else None

    raw_metrics = {
        "cumulative_return": float(strategy_return) if strategy_return is not None else 0.0,
        "max_drawdown": float(max_drawdown) if max_drawdown is not None else 0.0,
        "annualized_return": None,
        "annualized_volatility": float(annual_volatility) if annual_volatility is not None else None,
        "sharpe_ratio": float(sharpe_ratio) if sharpe_ratio is not None else None,
        "sortino_ratio": None,
        "calmar_ratio": None,
        "win_rate": float(win_rate) if win_rate is not None else None,
        "profit_loss_ratio": None,
        "trade_count": int(num_trades),
        "final_net_value": float(end_equity) if end_equity is not None else 1.0,
    }
    maybe_validate_metrics(raw_metrics, source="backtest_results")

    result = {
        '代码': stock_code,
        '同期标的涨跌幅': benchmark_return,
        '累计收益率': strategy_return,
        '超额收益率': excess_return,
        '单笔交易最大收益': max_trade,
        '单笔交易最低收益': min_trade,
        '单笔平均收益率': avg_trade,
        '收益率为正的交易笔数': pos_trades,
        '收益率为负的交易笔数': neg_trades,
        '收益率为0的交易笔数': zero_trades,
        '持仓天数': holding_days,
        '空仓天数': noholding_days,
        '交易笔数': num_trades,
        '胜率': win_rate,
        '最大回撤': max_drawdown,
        '年化夏普比率': sharpe_ratio,
        '年化波动率': annual_volatility,
        '信息比率': info_ratio,
        '贝塔系数': beta,
        '单笔平均收益率*交易笔数': trade_mul
    }

    percent_keys = [
        '同期标的涨跌幅', '累计收益率', '超额收益率',
        '单笔交易最大收益', '单笔交易最低收益', '单笔平均收益率',
        '胜率', '最大回撤', '年化波动率'
    ]

    result = {
        k: f"{v * 100:.2f}%" if k in percent_keys and isinstance(v, float) else v
        for k, v in result.items()
    }

    return result, trades_df, equity_curve
