import sys
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.netvalue.merge import (
    merge_net_value_result_from_trading_dfs,
)
from backtest.netvalue.result import PositionAccountingResult
from core.strategy_spec import get_strategy_risk_config, get_strategy_spec
from core.execution_policy import get_execution_policy
from config import get_config
from core.exceptions import DataValidationError
from tests_support.net_value_merge import (
    make_trading_df as _make_trading_df,
    merge_options as _merge_options,
)


pytestmark = pytest.mark.integration


def test_merge_respects_explicit_trade_days_window():
    class DummyStrategy:
        STRATEGY_META = {
            "sort_spec": ["stock_code"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }

    strategy = DummyStrategy()
    cfg = get_config()
    spec = get_strategy_spec(module=strategy)
    risk_cfg = get_strategy_risk_config(module=strategy)
    policy = get_execution_policy(cfg)
    explicit_trade_days = [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-08"),
    ]
    trading = {
        "df_1_1": _make_trading_df([pd.Timestamp("2024-01-03")], with_dup=False),
    }

    result = merge_net_value_result_from_trading_dfs(
        trading,
        **_merge_options(cfg.portfolio.engine),
        trade_days=explicit_trade_days,
        execution_policy=policy,
        cfg=cfg,
        spec=spec,
        risk_cfg=risk_cfg,
    )
    out = result.merged_df

    assert pd.to_datetime(out["trade_date"]).tolist() == explicit_trade_days


def test_merge_result_exposes_processed_and_summary_artifacts():
    class DummyStrategy:
        STRATEGY_META = {
            "sort_spec": ["stock_code"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }

    strategy = DummyStrategy()
    cfg = get_config()
    spec = get_strategy_spec(module=strategy)
    risk_cfg = get_strategy_risk_config(module=strategy)
    policy = get_execution_policy(cfg)
    trade_days = [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-04"),
    ]
    trading = {
        "df_1_1": _make_trading_df(trade_days, with_dup=False),
    }

    result = merge_net_value_result_from_trading_dfs(
        trading,
        **_merge_options(cfg.portfolio.engine),
        trade_days=trade_days,
        execution_policy=policy,
        cfg=cfg,
        spec=spec,
        risk_cfg=risk_cfg,
    )

    assert isinstance(result.merged_df, pd.DataFrame)
    assert list(result.processed_dfs) == ["df_1_1"]
    assert isinstance(result.trade_segments_df, pd.DataFrame)
    assert isinstance(result.trade_segments_summary_df, pd.DataFrame)
    assert result.cost_summary_df is None or isinstance(result.cost_summary_df, pd.DataFrame)


def test_merge_single_portfolio_retains_named_curve_column():
    class DummyStrategy:
        STRATEGY_META = {
            "sort_spec": ["stock_code"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }

    strategy = DummyStrategy()
    cfg = get_config()
    spec = get_strategy_spec(module=strategy)
    risk_cfg = get_strategy_risk_config(module=strategy)
    policy = get_execution_policy(cfg)
    trade_days = [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-04"),
    ]
    trading = {
        "df_1_1": _make_trading_df([pd.Timestamp("2024-01-03")], with_dup=False),
    }

    result = merge_net_value_result_from_trading_dfs(
        trading,
        **_merge_options(cfg.portfolio.engine),
        trade_days=trade_days,
        execution_policy=policy,
        cfg=cfg,
        spec=spec,
        risk_cfg=risk_cfg,
    )

    out = result.merged_df
    assert "df_1_1_with_returns_net_value" in out.columns
    assert out["df_1_1_with_returns_net_value"].tolist() == out["avg_net_value"].tolist()
    assert out["sum_net_value"].tolist() == out["avg_net_value"].tolist()


def test_merge_result_accepts_none_store_and_returns_explicit_artifacts():
    class DummyStrategy:
        STRATEGY_META = {
            "sort_spec": ["stock_code"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }

    strategy = DummyStrategy()
    cfg = get_config()
    spec = get_strategy_spec(module=strategy)
    risk_cfg = get_strategy_risk_config(module=strategy)
    policy = get_execution_policy(cfg)
    trade_days = [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-04"),
    ]
    trading = {
        "df_1_1": _make_trading_df(trade_days, with_dup=False),
    }

    result = merge_net_value_result_from_trading_dfs(
        trading,
        **_merge_options(cfg.portfolio.engine),
        trade_days=trade_days,
        execution_policy=policy,
        cfg=cfg,
        spec=spec,
        risk_cfg=risk_cfg,
    )

    assert isinstance(result.merged_df, pd.DataFrame)
    assert list(result.processed_dfs) == ["df_1_1"]
    assert isinstance(result.trade_segments_df, pd.DataFrame)
    assert isinstance(result.trade_segments_summary_df, pd.DataFrame)


def test_merge_requires_explicit_trade_days():
    class DummyStrategy:
        STRATEGY_META = {
            "sort_spec": ["stock_code"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }

    strategy = DummyStrategy()
    cfg = get_config()
    spec = get_strategy_spec(module=strategy)
    risk_cfg = get_strategy_risk_config(module=strategy)
    policy = get_execution_policy(cfg)
    trading = {
        "df_1_1": _make_trading_df([pd.Timestamp("2024-01-03")], with_dup=False),
    }

    with pytest.raises(DataValidationError, match="显式传入 trade_days"):
        merge_net_value_result_from_trading_dfs(
            trading,
            **_merge_options(cfg.portfolio.engine),
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
        )


def test_merge_rejects_processed_dates_outside_trade_days():
    class DummyStrategy:
        STRATEGY_META = {
            "sort_spec": ["stock_code"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }

    strategy = DummyStrategy()
    cfg = get_config()
    spec = get_strategy_spec(module=strategy)
    risk_cfg = get_strategy_risk_config(module=strategy)
    policy = get_execution_policy(cfg)
    trading = {
        "df_1_1": _make_trading_df(
            [pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")],
            with_dup=False,
        ),
    }

    with pytest.raises(DataValidationError, match="不在 trade_days 中的日期"):
        merge_net_value_result_from_trading_dfs(
            trading,
            **_merge_options(cfg.portfolio.engine),
            trade_days=[pd.Timestamp("2024-01-03")],
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
        )


def test_merge_builds_actual_trade_segment_summary_from_processed_returns():
    class DummyStrategy:
        STRATEGY_META = {
            "sort_spec": ["stock_code"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }

    strategy = DummyStrategy()
    cfg = get_config()
    spec = get_strategy_spec(module=strategy)
    risk_cfg = get_strategy_risk_config(module=strategy)
    policy = get_execution_policy(cfg)
    trade_days = [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-04"),
    ]
    trading = {
        "df_1_1": _make_trading_df(trade_days, with_dup=False),
        "df_1_2": _make_trading_df(trade_days, with_dup=False),
    }

    processed_a = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(trade_days),
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.0, 10.0],
            "close": [10.0, 10.5, 11.0],
            "position": [0, 1, 0],
            "net_value": [1.0, 1.05, 1.10],
            "buy_price": [float("nan"), 10.0, float("nan")],
            "sell_price": [float("nan"), float("nan"), 11.0],
            "trade_return": [float("nan"), float("nan"), 0.10],
        }
    )
    processed_b = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(trade_days),
            "stock_code": ["BBB.SZ", "BBB.SZ", "BBB.SZ"],
            "open": [20.0, 20.0, 20.0],
            "close": [20.0, 19.5, 19.0],
            "position": [0, 1, 0],
            "net_value": [1.0, 0.975, 0.95],
            "buy_price": [float("nan"), 20.0, float("nan")],
            "sell_price": [float("nan"), float("nan"), 19.0],
            "trade_return": [float("nan"), float("nan"), -0.05],
        }
    )
    engine_id = str(cfg.portfolio.engine)
    patch_target = "backtest.netvalue.merge.build_position_and_returns_close_result"
    if engine_id in {"slot", "slot_broker"}:
        patch_target = "backtest.netvalue.merge.build_position_and_returns_cash_result"
    accounting_results = [
        PositionAccountingResult(frame=processed_a),
        PositionAccountingResult(frame=processed_b),
    ]
    with patch(patch_target, side_effect=accounting_results):
        result = merge_net_value_result_from_trading_dfs(
            trading,
            **_merge_options(engine_id),
            trade_days=trade_days,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
        )

    summary_df = result.trade_segments_summary_df
    assert summary_df is not None
    assert int(summary_df.loc[0, "实际交易段交易笔数"]) == 2
    assert int(summary_df.loc[0, "实际交易段收益率为正的交易笔数"]) == 1
    assert int(summary_df.loc[0, "实际交易段收益率为负的交易笔数"]) == 1
    assert int(summary_df.loc[0, "实际交易段收益率为0的交易笔数"]) == 0
    assert abs(float(summary_df.loc[0, "实际交易段平均每笔收益率"]) - 0.025) < 1e-12
    assert abs(float(summary_df.loc[0, "实际交易段胜率"]) - 0.5) < 1e-12
