import sys
from pathlib import Path
from types import SimpleNamespace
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
from core.execution_policy import ExecutionPolicy, get_execution_policy
from config import get_config
from core.exceptions import DataValidationError


pytestmark = pytest.mark.integration


def _merge_options(engine_id: object) -> dict[str, object]:
    normalized = str(engine_id or "legacy").strip().lower()
    return {
        "accounting_mode": "cash" if normalized in {"slot", "slot_broker"} else "close",
        "collect_ledger_artifacts": normalized == "slot_broker",
    }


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


def test_merge_actual_trade_segment_summary_uses_pre_risk_trade_details():
    class DummyStrategy:
        STRATEGY_META = {
            "sort_spec": ["stock_code"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }

    strategy = DummyStrategy()
    cfg = get_config()
    spec = get_strategy_spec(module=strategy)
    policy = get_execution_policy(cfg)
    risk_cfg_base = get_strategy_risk_config(module=strategy)
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=getattr(risk_cfg_base, "enable_nv", False),
        enable_dd=getattr(risk_cfg_base, "enable_dd", False),
        warn_dd=getattr(risk_cfg_base, "warn_dd", -0.10),
        danger_dd=getattr(risk_cfg_base, "danger_dd", -0.20),
        lock_dd=getattr(risk_cfg_base, "lock_dd", -0.30),
        nv_warn=getattr(risk_cfg_base, "nv_warn", 0.9),
        nv_danger=getattr(risk_cfg_base, "nv_danger", 0.8),
        nv_clear=getattr(risk_cfg_base, "nv_clear", 0.5),
        nv_ratios=getattr(risk_cfg_base, "nv_ratios", (1.0, 0.8, 0.5, 0.3)),
        dd_ratios=getattr(risk_cfg_base, "dd_ratios", (1.0, 0.8, 0.5, 0.3)),
    )
    trade_days = [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-04"),
    ]
    trading = {
        "df_1_1": _make_trading_df(trade_days, with_dup=False),
    }

    processed_before_risk = pd.DataFrame(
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
    processed_after_risk = processed_before_risk.copy()
    processed_after_risk["trade_return"] = [float("nan"), float("nan"), -0.90]
    processed_after_risk["buy_price"] = [float("nan"), float("nan"), float("nan")]
    processed_after_risk["sell_price"] = [float("nan"), float("nan"), float("nan")]
    processed_after_risk["final_position_ratio"] = [1.0, 0.5, 0.5]
    processed_after_risk["equity_final"] = [1.0, 1.02, 1.01]

    engine_id = str(cfg.portfolio.engine)
    patch_target = "backtest.netvalue.merge.build_position_and_returns_close_result"
    if engine_id in {"slot", "slot_broker"}:
        patch_target = "backtest.netvalue.merge.build_position_and_returns_cash_result"
    with patch(
        patch_target,
        return_value=PositionAccountingResult(frame=processed_before_risk),
    ), patch(
        "backtest.netvalue.merge.apply_risk_control",
        return_value=processed_after_risk,
    ):
        result = merge_net_value_result_from_trading_dfs(
            trading,
            **_merge_options(engine_id),
            trade_days=trade_days,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
        )

    trades_df = result.trade_segments_df
    summary_df = result.trade_segments_summary_df
    assert trades_df is not None
    assert len(trades_df) == 1
    assert abs(float(trades_df.loc[0, "盈亏"]) - 0.10) < 1e-12
    assert summary_df is not None
    assert int(summary_df.loc[0, "实际交易段交易笔数"]) == 1
    assert abs(float(summary_df.loc[0, "实际交易段平均每笔收益率"]) - 0.10) < 1e-12


def test_merge_rebuilds_nan_daily_return_before_risk_control():
    class DummyStrategy:
        STRATEGY_META = {
            "sort_spec": ["stock_code"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }

    strategy = DummyStrategy()
    cfg = get_config()
    spec = get_strategy_spec(module=strategy)
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="next_open",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    risk_cfg_base = get_strategy_risk_config(module=strategy)
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=False,
        enable_dd=False,
        warn_dd=getattr(risk_cfg_base, "warn_dd", -0.10),
        danger_dd=getattr(risk_cfg_base, "danger_dd", -0.20),
        lock_dd=getattr(risk_cfg_base, "lock_dd", -0.30),
        nv_warn=getattr(risk_cfg_base, "nv_warn", 0.9),
        nv_danger=getattr(risk_cfg_base, "nv_danger", 0.8),
        nv_clear=getattr(risk_cfg_base, "nv_clear", 0.5),
        nv_ratios=getattr(risk_cfg_base, "nv_ratios", (1.0, 0.8, 0.5, 0.3)),
        dd_ratios=getattr(risk_cfg_base, "dd_ratios", (1.0, 0.8, 0.5, 0.3)),
    )
    trade_days = [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-04"),
        pd.Timestamp("2024-01-05"),
    ]
    trading = {
        "df_1_1": _make_trading_df(trade_days, with_dup=False),
    }
    processed_before_risk = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(trade_days),
            "stock_code": ["AAA.SZ"] * 4,
            "open": [10.0, 10.0, 12.0, 12.0],
            "close": [10.0, 12.0, 12.5, 12.2],
            "direction": ["", "buy", "sell", ""],
            "position": [0, 1, 1, 0],
            "net_value": [1.0, 1.2, 1.25, 1.25],
            "buy_price": [float("nan"), 10.0, float("nan"), float("nan")],
            "sell_price": [float("nan"), float("nan"), float("nan"), 12.0],
            "trade_return": [float("nan"), float("nan"), float("nan"), 0.2],
            "cost_rate": [0.0, 0.0, 0.0, 0.002],
            "daily_return": [0.0, 0.2, 12.5 / 12.0 - 1.0, float("nan")],
        }
    )
    engine_id = str(cfg.portfolio.engine)
    patch_target = "backtest.netvalue.merge.build_position_and_returns_close_result"
    if engine_id in {"slot", "slot_broker"}:
        patch_target = "backtest.netvalue.merge.build_position_and_returns_cash_result"

    with patch(
        patch_target,
        return_value=PositionAccountingResult(frame=processed_before_risk),
    ):
        result = merge_net_value_result_from_trading_dfs(
            trading,
            **_merge_options(engine_id),
            trade_days=trade_days,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
        )

    processed = result.processed_dfs["df_1_1"]
    assert processed["daily_return"].notna().all()
    assert processed["daily_return"].iloc[3] == pytest.approx((12.0 / 12.5) * (1.0 - 0.002) - 1.0)


def test_merge_preserves_explicit_trade_days_after_trailing_empty_prices():
    class DummyStrategy:
        STRATEGY_META = {
            "sort_spec": ["stock_code"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 2,
        }

    strategy = DummyStrategy()
    cfg = get_config()
    spec = get_strategy_spec(module=strategy)
    policy = get_execution_policy(cfg)
    risk_cfg_base = get_strategy_risk_config(module=strategy)
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=False,
        enable_dd=False,
        warn_dd=getattr(risk_cfg_base, "warn_dd", -0.10),
        danger_dd=getattr(risk_cfg_base, "danger_dd", -0.20),
        lock_dd=getattr(risk_cfg_base, "lock_dd", -0.30),
        nv_warn=getattr(risk_cfg_base, "nv_warn", 0.9),
        nv_danger=getattr(risk_cfg_base, "nv_danger", 0.8),
        nv_clear=getattr(risk_cfg_base, "nv_clear", 0.5),
        nv_ratios=getattr(risk_cfg_base, "nv_ratios", (1.0, 0.8, 0.5, 0.3)),
        dd_ratios=getattr(risk_cfg_base, "dd_ratios", (1.0, 0.8, 0.5, 0.3)),
    )
    trade_days = [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-04"),
        pd.Timestamp("2024-01-05"),
        pd.Timestamp("2024-01-08"),
        pd.Timestamp("2024-01-09"),
    ]
    active_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(trade_days),
            "stock_code": ["AAA.SZ"] * len(trade_days),
            "open": [10.0, 10.0, 10.5, 10.8, float("nan"), float("nan")],
            "high": [10.2, 10.3, 10.7, 11.0, float("nan"), float("nan")],
            "low": [9.8, 9.9, 10.3, 10.6, float("nan"), float("nan")],
            "close": [10.0, 10.4, 10.8, 10.9, float("nan"), float("nan")],
            "direction": ["", "buy", "", "sell", "", ""],
            "volume": [1000, 1000, 1000, 1000, float("nan"), float("nan")],
        }
    )
    empty_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(trade_days),
            "stock_code": [None] * len(trade_days),
            "open": [float("nan")] * len(trade_days),
            "high": [float("nan")] * len(trade_days),
            "low": [float("nan")] * len(trade_days),
            "close": [float("nan")] * len(trade_days),
            "direction": [None] * len(trade_days),
            "volume": [float("nan")] * len(trade_days),
        }
    )

    result = merge_net_value_result_from_trading_dfs(
        {"df_1_1": active_df, "df_1_2": empty_df},
        **_merge_options(cfg.portfolio.engine),
        trade_days=trade_days,
        execution_policy=policy,
        cfg=cfg,
        spec=spec,
        risk_cfg=risk_cfg,
    )

    processed_active = result.processed_dfs["df_1_1"]
    assert pd.Timestamp(processed_active["trade_date"].iloc[-1]).normalize() == pd.Timestamp("2024-01-05")
    merged = result.merged_df
    assert merged is not None
    assert pd.to_datetime(merged["trade_date"]).tolist() == trade_days
    assert merged["avg_net_value"].iloc[-1] == pytest.approx(merged["avg_net_value"].iloc[3])


def main():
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
    trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")]
    trading = {
        "df_1_1": _make_trading_df(trade_days, with_dup=True),
        "df_1_2": _make_trading_df(trade_days, with_dup=False),
    }

    result = merge_net_value_result_from_trading_dfs(
        trading,
        **_merge_options(cfg.portfolio.engine),
        trade_days=trade_days,
        execution_policy=get_execution_policy(cfg),
        cfg=cfg,
        spec=spec,
        risk_cfg=risk_cfg,
    )
    out = result.merged_df

    if out is None or out.empty:
        raise AssertionError("merged net value should not be empty")
    if "avg_net_value" not in out.columns:
        raise AssertionError("avg_net_value missing")
    print("[OK] net_value_merge basic")


if __name__ == "__main__":
    main()
