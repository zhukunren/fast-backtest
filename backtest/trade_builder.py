"""
交易构建模块 - 从买卖信号构建交易记录

这个模块负责将原始的买卖信号转换为完整的交易记录，包括：
- 交易执行逻辑（状态机）
- 止损处理
- 交易明细输出
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd

from config import get_config
from core.execution_policy import ExecutionPolicy
from core.validation import maybe_validate_trade_records


def build_trades_from_signals(
    df: pd.DataFrame,
    signal_df: pd.DataFrame = None,
    stock_code: str = None,
    use_stop_loss: bool = False,
    execution_policy=None,
) -> pd.DataFrame:
    """
    从买卖信号构建交易详细记录

    核心逻辑：遍历时间序列，根据 direction 列信号执行交易，记录每笔完整交易。

    交易执行规则（状态机）：
    ```
    状态     信号      执行                  下一状态
    -----   ------    ---               ----------
    空仓     buy      T+1 open 建仓      持仓
    持仓     sell     T+1 open 平仓      空仓（或close_price则T close）
    持仓     无信号   继续持仓            持仓
    持仓     (最后)   使用最后close平仓   空仓
    ```

    风险控制：
    - use_stop_loss=True: 启用 7% 硬止损（当收益 < -7% 时强制平仓）
    - 默认信号驱动，无自动止损

    执行时机：
    - buy 信号：在信号日的次日（T+1）open 价格成交
    - sell 信号：
      - 若 sell_timing="next_open"（默认）：T+1 open 平仓
      - 若 sell_timing="close_price"：T close 平仓

    输出字段：
    - 买入日/价: 建仓日期和价格
    - 卖出日/价: 平仓日期和价格
    - 持仓日: 持仓天数（交易日计）
    - 盈亏: 交易收益率 = (exit_price / entry_price) - 1
    - 买卖原因: 记录是信号还是其他原因（如 stop_loss, final_exit）

    Args:
        df: OHLCV数据，必需列：open, close, direction（或由 signal_df 提供）
            索引必须是 trade_date（datetime）或可转换为 datetime
        signal_df: 可选的外部信号源，若提供则覆盖 df 的 direction 列
        stock_code: 股票代码，若提供则自动保存交易记录到 CSV
        use_stop_loss: 是否启用 7% 硬止损（默认 False）

    Returns:
        交易DataFrame，每行一笔交易，包含：
        [买入日, 买入原因, 买入价, 卖出日, 卖出原因, 卖出价, 持仓日, 盈亏]

        盈亏为收益率（-0.07 表示 -7%, 0.15 表示 +15%）

    Raises:
        KeyError: 如果缺少 direction 列

    Examples:
        >>> trades = build_trades_from_signals(df, stock_code='000001.SZ')
        >>> print(f"总交易数: {len(trades)}")
        >>> print(f"平均收益: {trades['盈亏'].mean():.2%}")
        >>> # 输出: trades.csv 已保存到 cfg.paths.trade_data
    """
    df = df.copy()
    df.columns = df.columns.astype(str).str.lower()
    policy = execution_policy or ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )

    if 'trade_date' in df.columns:
        df = df.set_index('trade_date')
    df.index = pd.to_datetime(df.index)
    df.sort_index(inplace=True)
    if not df.index.is_monotonic_increasing:
        raise AssertionError("trade_date 索引未升序排序（trade_builder）")

    if signal_df is not None:
        sig = signal_df.copy()
        sig.columns = sig.columns.astype(str).str.lower()
        if 'trade_date' in sig.columns:
            sig = sig.set_index('trade_date')
        sig.index = pd.to_datetime(sig.index)
        sig.sort_index(inplace=True)
        if not sig.index.is_monotonic_increasing:
            raise AssertionError("signal_df trade_date 未升序排序（trade_builder）")
        if 'direction' not in sig.columns:
            raise KeyError("signal_df 必须包含 'direction' 列。")
        df['direction'] = sig['direction'].reindex(df.index)
    elif 'direction' not in df.columns:
        raise KeyError("df 必须包含 'direction' 列，或提供 signal_df（含 direction）。")

    directions = df['direction'].fillna('').values
    dates = df.index.to_list()
    n = len(df)

    opens = df['open'].values
    closes = df['close'].values

    trades = []
    holding = False
    entry_idx = entry_price = None

    for i in range(n):
        sig = directions[i]

        if not holding and sig == 'buy':
            if i < n - 1:
                entry_idx = i + 1
                entry_price = opens[entry_idx]
                holding = True

        elif holding:
            if use_stop_loss:
                current_price = closes[i]
                drawdown = (current_price / entry_price - 1)

                if drawdown <= -0.07:
                    exit_idx = i
                    exit_price = current_price
                    actual_return = exit_price / entry_price - 1

                    trades.append({
                        'entry_date': dates[entry_idx],
                        'entry_price': entry_price,
                        'exit_date': dates[exit_idx],
                        'exit_price': exit_price,
                        'hold_days': exit_idx - entry_idx,
                        'return': actual_return,
                        'buy_reason': 'signal',
                        'sell_reason': 'stop_loss'
                    })
                    holding = False
                    entry_idx = entry_price = None
                    continue

            if sig == 'sell':
                if policy.sell_timing == "next_open":
                    if i < n - 1:
                        exit_idx = i + 1
                        exit_price = opens[exit_idx]
                    else:
                        exit_idx = i
                        exit_price = closes[exit_idx]
                else:
                    exit_idx = i
                    exit_price = closes[exit_idx]
                trades.append({
                    'entry_date': dates[entry_idx],
                    'entry_price': entry_price,
                    'exit_date': dates[exit_idx],
                    'exit_price': exit_price,
                    'hold_days': exit_idx - entry_idx,
                    'return': exit_price / entry_price - 1,
                    'buy_reason': 'signal',
                    'sell_reason': 'signal'
                })
                holding = False
                entry_idx = entry_price = None

    if holding:
        exit_idx = n - 1
        exit_price = closes[exit_idx]
        trades.append({
            'entry_date': dates[entry_idx],
            'entry_price': entry_price,
            'exit_date': dates[exit_idx],
            'exit_price': exit_price,
            'hold_days': exit_idx - entry_idx,
            'return': exit_price / entry_price - 1,
            'buy_reason': 'signal',
            'sell_reason': 'final_exit'
        })

    trades_df = pd.DataFrame(trades).rename(columns={
        'entry_date': '买入日',
        'buy_reason': '买入原因',
        'entry_price': '买入价',
        'exit_date': '卖出日',
        'sell_reason': '卖出原因',
        'exit_price': '卖出价',
        'hold_days': '持仓日',
        'return': '盈亏'
    })

    maybe_validate_trade_records(trades_df, source=f"build_trades_from_signals:{stock_code or ''}".strip(":"))

    if stock_code is not None:
        cfg = get_config()
        os.makedirs(cfg.paths.trade_data, exist_ok=True)
        path = os.path.join(str(cfg.paths.trade_data), f"{stock_code}_trades.csv")
        trades_df.to_csv(path, index=False)

    return trades_df
