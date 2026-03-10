import sys
from pathlib import Path
from unittest.mock import patch

import pandas as pd

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.netvalue.merge import merge_net_value_from_trading_dfs
from core.global_store import create_store
from core.strategy_spec import get_strategy_risk_config, get_strategy_spec, set_strategy_module
from core.execution_policy import get_execution_policy
from config import get_config


def _make_trading_df(dates, with_dup=False):
    df = pd.DataFrame(
        {
            "trade_date": dates + ([dates[-1]] if with_dup else []),
            "stock_code": ["AAA.SZ"] * (len(dates) + (1 if with_dup else 0)),
            "open": [10.0] * (len(dates) + (1 if with_dup else 0)),
            "high": [10.5] * (len(dates) + (1 if with_dup else 0)),
            "low": [9.8] * (len(dates) + (1 if with_dup else 0)),
            "close": [10.0] * (len(dates) + (1 if with_dup else 0)),
            "direction": [""] * (len(dates) + (1 if with_dup else 0)),
            "volume": [1000] * (len(dates) + (1 if with_dup else 0)),
        }
    )
    return df


def main():
    class DummyStrategy:
        STRATEGY_META = {}

    set_strategy_module(DummyStrategy())
    store = create_store()
    cfg = get_config()
    spec = get_strategy_spec()
    risk_cfg = get_strategy_risk_config()
    trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")]
    trading = {
        "df_1_1": _make_trading_df(trade_days, with_dup=True),
        "df_1_2": _make_trading_df(trade_days, with_dup=False),
    }

    with patch("backtest.netvalue.merge.get_trade_days_cached", return_value=trade_days):
        out = merge_net_value_from_trading_dfs(
            trading,
            store=store,
            execution_policy=get_execution_policy(cfg),
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
        )

    if out is None or out.empty:
        raise AssertionError("merged net value should not be empty")
    if "avg_net_value" not in out.columns:
        raise AssertionError("avg_net_value missing")
    if store.portfolio.merged_net_value_df is None:
        raise AssertionError("merged_net_value_df not stored")

    print("[OK] net_value_merge basic")


if __name__ == "__main__":
    main()
