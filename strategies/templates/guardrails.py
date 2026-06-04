from __future__ import annotations

import pandas as pd

from trading.signal_guardrails import finalize_signals
from strategies.validation import validate_sort_spec_columns


def apply_guardrails(df: pd.DataFrame, buy_cond: pd.Series, sell_cond: pd.Series, sort_spec) -> pd.DataFrame:
    """
    固定信号保护逻辑（请勿修改）
    - 涨停过滤 & 标准信号列输出
    - 校验 sort_spec 所需列是否存在
    """
    df = finalize_signals(df, buy_cond, sell_cond)
    validate_sort_spec_columns(df, sort_spec)
    return df

