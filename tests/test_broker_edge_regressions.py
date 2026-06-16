from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import sys

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.allocation.candidates import load_candidate_signals
from backtest.broker.runner import _daily_return_from_net_value, run_broker_portfolio
from backtest.context import create_backtest_context
from backtest.evaluation.assess import load_assess_broker_fills
from core.exceptions import DataValidationError
from trading.market_rules import limit_price


pytestmark = pytest.mark.integration


def test_broker_daily_return_includes_first_net_value_gap() -> None:
    daily_return = _daily_return_from_net_value(pd.Series([0.9901, 1.0891]))

    assert float(daily_return.iloc[0]) == pytest.approx(-0.0099)
    assert float(daily_return.iloc[1]) == pytest.approx(1.0891 / 0.9901 - 1.0)


def _make_cfg(
    tmp_path: Path,
    *,
    allow_missing_stock_data: bool = False,
    max_gross_exposure: float = 1.0,
    max_single_position_pct: float = 1.0,
    enable_no_trade_day: bool = False,
    fast_pipeline: bool = True,
):
    paths = SimpleNamespace(
        stock_data=tmp_path / "stock_data",
        signal_data=tmp_path / "signal_data",
        net_value_unique_date=tmp_path / "net_value_unique_date",
    )
    paths.stock_data.mkdir(parents=True, exist_ok=True)
    paths.signal_data.mkdir(parents=True, exist_ok=True)
    paths.net_value_unique_date.mkdir(parents=True, exist_ok=True)

    return SimpleNamespace(
        run=SimpleNamespace(
            fast_pipeline=fast_pipeline,
            allow_missing_stock_data=allow_missing_stock_data,
            topn_candidate_factor=1.0,
        ),
        paths=paths,
        portfolio=SimpleNamespace(
            initial_capital=1000.0,
            lot_size=1,
            allow_partial_fill=True,
            cash_buffer_pct=0.0,
            position_size_method="equal",
            max_positions=2,
            max_single_position_pct=max_single_position_pct,
            max_gross_exposure=max_gross_exposure,
        ),
        transaction_cost=SimpleNamespace(
            enable=False,
            commission_rate=0.0,
            min_commission=0.0,
            stamp_duty_rate=0.0,
            slippage_bps=0.0,
            include_buy_commission=True,
            include_sell_commission=True,
        ),
        trade_constraints=SimpleNamespace(
            enable_no_trade_day=enable_no_trade_day,
            enable_limit=False,
            limit_up_pct=0.098,
            limit_down_pct=0.098,
            enable_volume_limit=False,
            max_participation_rate=1.0,
            require_next_bar=True,
        ),
    )


def _make_spec():
    return SimpleNamespace(
        sort_spec=[("score", False)],
        portfolio_num_j=1,
        portfolio_num_i=2,
    )


def _make_policy(*, allow_intraday: bool = False, shift_t1_sell: bool = False, sell_timing: str = "signal_close"):
    return SimpleNamespace(
        buy_timing="next_open",
        sell_timing=sell_timing,
        shift_t1_sell=shift_t1_sell,
        allow_intraday=allow_intraday,
    )


def test_broker_volume_limit_zero_volume_blocks_buy(tmp_path: Path):
    cfg = _make_cfg(tmp_path, enable_no_trade_day=False)
    cfg.portfolio.max_positions = 1
    cfg.trade_constraints.enable_volume_limit = True
    cfg.trade_constraints.max_participation_rate = 0.5
    spec = _make_spec()
    policy = _make_policy()

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    trade_days = [d0, d1, d2]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * 3,
                "open": [10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0],
                "volume": [1000.0, 0.0, 1000.0],
                "direction": ["buy", "", "sell"],
            }
        )
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    if isinstance(fills, pd.DataFrame) and not fills.empty and "side" in fills.columns:
        assert not fills["side"].astype(str).str.lower().eq("buy").any()
    assert result.merged_df["net_value"].tolist() == [1.0, 1.0, 1.0]


def test_broker_allow_missing_stock_data_skips_missing_code(tmp_path: Path):
    cfg = _make_cfg(tmp_path, allow_missing_stock_data=True)
    spec = _make_spec()
    policy = _make_policy()
    price_frames: dict[str, pd.DataFrame] = {}

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    trade_days = [d0, d1, d2]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0, d0],
            "stock_code": ["AAA.SZ", "MISS.SZ"],
            "direction": ["buy", "buy"],
            "score": [2.0, 1.0],
        }
    )
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * 3,
            "open": [10.0, 10.0, 10.0],
            "high": [10.0, 10.0, 10.0],
            "low": [10.0, 10.0, 10.0],
            "close": [10.0, 10.0, 10.0],
            "volume": [1000.0, 1000.0, 1000.0],
            "direction": ["buy", "", "sell"],
        }
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    out = result.merged_df
    assert isinstance(out, pd.DataFrame)
    assert not out.empty
    fills = result.fills_df
    assert fills is not None
    buy_codes = set(fills.loc[fills["side"] == "buy", "stock_code"].astype(str).tolist())
    assert "AAA.SZ" in buy_codes
    assert "MISS.SZ" not in buy_codes


def test_load_candidate_signals_reads_explicit_candidate_df_in_fast_pipeline(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    cfg.run.topn_candidate_factor = 2.0
    price_frames: dict[str, pd.DataFrame] = {}
    candidate_df = pd.DataFrame(
        {
            "trade_date": [pd.Timestamp("2024-01-02")],
            "stock_code": ["AAA.SZ"],
            "score": [1.0],
        }
    )

    out = load_candidate_signals(
        sort_cols=["trade_date", "score", "stock_code"],
        sort_asc=[True, False, True],
        candidate_df=candidate_df,
        cfg=cfg,
        fast_pipeline=True,
        signal_dir=cfg.paths.signal_data,
    )

    assert out is not None
    assert out["stock_code"].astype(str).tolist() == ["AAA.SZ"]


def test_broker_topn_candidate_backfills_when_max_positions_one(tmp_path: Path):
    cfg = _make_cfg(tmp_path, enable_no_trade_day=True)
    cfg.run.topn_candidate_factor = 2.0
    cfg.portfolio.max_positions = 1
    spec = _make_spec()
    policy = _make_policy()
    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    trade_days = [d0, d1, d2]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [2.0],
        }
    )
    candidate_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["BBB.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 10.0],
                "high": [10.1, 10.0, 10.1],
                "low": [9.9, 10.0, 9.9],
                "close": [10.0, 10.0, 10.0],
                "volume": [1000.0, 0.0, 1000.0],
                "direction": ["buy", "", ""],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["BBB.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 10.0],
                "high": [10.2, 10.2, 10.2],
                "low": [9.8, 9.8, 9.8],
                "close": [10.0, 10.0, 10.0],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["buy", "", ""],
            }
        ),
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        candidate_df=candidate_df,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    assert fills is not None and not fills.empty
    buy_codes = fills.loc[fills["side"].astype(str).str.lower().eq("buy"), "stock_code"].astype(str).tolist()
    assert buy_codes == ["BBB.SZ"]


def test_broker_plans_but_zero_fills_still_writes_empty_frames(tmp_path: Path):
    cfg = _make_cfg(tmp_path, enable_no_trade_day=True)
    spec = _make_spec()
    policy = _make_policy()
    price_frames: dict[str, pd.DataFrame] = {}

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    trade_days = [d0, d1]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.0],
            "high": [10.0, 10.0],
            "low": [10.0, 10.0],
            "close": [10.0, 10.0],
            "volume": [1000.0, 0.0],
            "direction": ["buy", "sell"],
        }
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    assert result.orders_df is not None
    assert result.orders_df.empty
    assert result.fills_df is not None
    assert result.fills_df.empty


def test_broker_next_open_buy_no_trade_day_falls_back_to_next_candidate(tmp_path: Path):
    cfg = _make_cfg(tmp_path, enable_no_trade_day=True)
    spec = _make_spec()
    policy = _make_policy()
    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    trade_days = [d0, d1, d2]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0, d0, d0],
            "stock_code": ["AAA.SZ", "BBB.SZ", "CCC.SZ"],
            "direction": ["buy", "buy", "buy"],
            "score": [3.0, 2.0, 1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 10.0],
                "high": [10.2, 10.2, 10.2],
                "low": [9.8, 9.8, 9.8],
                "close": [10.0, 10.0, 10.0],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["buy", "", ""],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["BBB.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 10.0],
                "high": [10.1, 10.0, 10.1],
                "low": [9.9, 10.0, 9.9],
                "close": [10.0, 10.0, 10.0],
                "volume": [1000.0, 0.0, 1000.0],
                "direction": ["buy", "", ""],
            }
        ),
        "CCC.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["CCC.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 10.0],
                "high": [10.2, 10.2, 10.2],
                "low": [9.8, 9.8, 9.8],
                "close": [10.0, 10.0, 10.0],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["buy", "", ""],
            }
        ),
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    assert fills is not None and not fills.empty
    buy_codes = fills.loc[fills["side"].astype(str).str.lower().eq("buy"), "stock_code"].astype(str).tolist()
    assert buy_codes == ["AAA.SZ", "CCC.SZ"]


def test_broker_next_open_limit_locked_buy_falls_back_to_next_candidate(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    cfg.portfolio.max_positions = 1
    cfg.trade_constraints.enable_limit = True
    spec = _make_spec()
    policy = _make_policy()
    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    trade_days = [d0, d1, d2]
    prev_close = 10.0
    limit_up_close = limit_price(prev_close, cfg.trade_constraints.limit_up_pct, side="up")
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0, d0],
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "direction": ["buy", "buy"],
            "score": [2.0, 1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [prev_close, limit_up_close, 10.5],
                "high": [prev_close, limit_up_close, 10.7],
                "low": [prev_close, limit_up_close, 10.3],
                "close": [prev_close, limit_up_close, 10.6],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["buy", "", ""],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["BBB.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 10.0],
                "high": [10.2, 10.2, 10.2],
                "low": [9.8, 9.8, 9.8],
                "close": [10.0, 10.0, 10.0],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["buy", "", ""],
            }
        ),
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    assert fills is not None and not fills.empty
    buy_codes = fills.loc[fills["side"].astype(str).str.lower().eq("buy"), "stock_code"].astype(str).tolist()
    assert buy_codes == ["BBB.SZ"]


def test_broker_signal_close_limit_locked_sell_retries_on_next_open(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    cfg.trade_constraints.enable_limit = True
    spec = _make_spec()
    policy = _make_policy(sell_timing="signal_close")

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    trade_days = [d0, d1, d2, d3]
    prev_close = 11.6
    limit_down_close = limit_price(prev_close, 0.098, side="down")
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 11.0, limit_down_close, 10.5],
                "high": [10.5, 11.8, limit_down_close, 10.9],
                "low": [9.8, 10.8, limit_down_close, 10.2],
                "close": [10.2, 11.6, limit_down_close, 10.7],
                "volume": [1000.0, 1200.0, 1300.0, 1400.0],
                "direction": ["buy", "", "sell", ""],
            }
        )
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    assert fills is not None and not fills.empty
    sell_fills = fills.loc[fills["side"].astype(str).str.lower().eq("sell")].copy()
    assert len(sell_fills) == 1
    sell_row = sell_fills.iloc[0]
    assert pd.Timestamp(sell_row["trade_date"]).normalize() == d3
    assert float(sell_row["price"]) == 10.5
    assert not bool(
        pd.to_datetime(sell_fills["trade_date"], errors="coerce").dt.normalize().eq(d2).any()
    ), "limit-locked signal_close day should not produce a same-day sell fill"


def test_broker_signal_close_no_trade_day_sell_retries_on_next_open(tmp_path: Path):
    cfg = _make_cfg(tmp_path, enable_no_trade_day=True)
    spec = _make_spec()
    policy = _make_policy(sell_timing="signal_close")

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    trade_days = [d0, d1, d2, d3]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 11.0, 12.0, 20.0],
                "high": [10.5, 11.8, 12.0, 20.6],
                "low": [9.8, 10.8, 12.0, 19.8],
                "close": [10.2, 11.6, 12.0, 20.4],
                "volume": [1000.0, 1200.0, 0.0, 1500.0],
                "direction": ["buy", "", "sell", ""],
            }
        )
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    assert fills is not None and not fills.empty
    sell_fills = fills.loc[fills["side"].astype(str).str.lower().eq("sell")].copy()
    assert len(sell_fills) == 1
    sell_row = sell_fills.iloc[0]
    assert pd.Timestamp(sell_row["trade_date"]).normalize() == d3
    assert float(sell_row["price"]) == 20.0
    assert not bool(
        pd.to_datetime(sell_fills["trade_date"], errors="coerce").dt.normalize().eq(d2).any()
    ), "no-trade signal_close day should not produce a same-day sell fill"


def test_broker_risk_control_exports_per_stock_risk_fills(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    cfg.transaction_cost.enable = True
    cfg.transaction_cost.commission_rate = 0.001
    cfg.transaction_cost.min_commission = 1.0
    cfg.transaction_cost.stamp_duty_rate = 0.001
    cfg.transaction_cost.slippage_bps = 10.0
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=False,
        enable_dd=True,
        warn_dd=-0.05,
        danger_dd=-0.10,
        lock_dd=-0.20,
        nv_warn=0.9,
        nv_danger=0.8,
        nv_clear=0.5,
        nv_ratios=(1.0, 0.8, 0.5, 0.3),
        dd_ratios=(1.0, 0.8, 0.5, 0.3),
    )

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    trade_days = [d0, d1, d2, d3]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * 4,
                "open": [10.0, 10.0, 7.0, 7.0],
                "high": [10.2, 10.1, 7.2, 7.1],
                "low": [9.8, 6.8, 6.9, 6.8],
                "close": [10.0, 7.0, 7.0, 7.0],
                "volume": [10000.0, 10000.0, 10000.0, 10000.0],
                "direction": ["buy", "", "", "sell"],
            }
        )
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
        risk_cfg=risk_cfg,
    )

    assert result.fills_df is not None
    strategy_fills = result.fills_df.loc[result.fills_df["side"].astype(str) == "buy"].copy()
    assert not strategy_fills.empty
    risk_fills_df = result.fills_df.attrs.get("risk_fills_df")
    assert isinstance(risk_fills_df, pd.DataFrame)
    assert not risk_fills_df.empty
    assert set(risk_fills_df["source"].astype(str)) == {"risk"}
    assert set(risk_fills_df["side"].astype(str)) == {"sell"}
    risk_row = risk_fills_df.iloc[0]
    risk_qty = int(risk_row["qty"])
    assert 60 <= risk_qty <= 70
    assert float(risk_row["commission"]) > 0
    assert float(risk_row["slippage_cost"]) > 0
    assert float(risk_row["before_ratio"]) > float(risk_row["after_ratio"])
    assert str(risk_row["risk_reason"]) == "回撤风控触发"
    assert str(risk_row["dd_state"]) in {"WARNING", "DANGER", "LOCK"}
    assert "风控调仓" in str(risk_row["note"])

    buy_qty = int(strategy_fills.iloc[0]["qty"])
    remaining_qty = buy_qty - risk_qty
    merged = result.merged_df.copy()
    risk_day = pd.Timestamp(risk_row["trade_date"]).normalize()
    merged["trade_date"] = pd.to_datetime(merged["trade_date"], errors="coerce").dt.normalize()
    day_row = merged.loc[merged["trade_date"].eq(risk_day)].iloc[0]
    raw_ratio = float(day_row["utilization_rate_raw"])
    effective_ratio = float(day_row["effective_position_ratio"])
    expected_remaining = int(buy_qty * (effective_ratio / raw_ratio))
    assert remaining_qty == expected_remaining
    assert float(day_row["utilization_rate"]) == effective_ratio
    assert effective_ratio < raw_ratio


def test_broker_risk_control_does_not_zero_out_remaining_positions_after_partial_sell(tmp_path: Path):
    cfg = _make_cfg(tmp_path, max_gross_exposure=1.0)
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=False,
        enable_dd=False,
        warn_dd=-0.10,
        danger_dd=-0.20,
        lock_dd=-0.30,
        nv_warn=0.9,
        nv_danger=0.8,
        nv_clear=0.5,
        nv_ratios=(1.0, 1.0, 1.0, 1.0),
        dd_ratios=(1.0, 1.0, 1.0, 1.0),
    )

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    trade_days = [d0, d1, d2, d3]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0, d0, d1],
            "stock_code": ["AAA.SZ", "BBB.SZ", "AAA.SZ"],
            "direction": ["buy", "buy", "sell"],
            "score": [2.0, 1.0, 2.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0, 10.0],
                "volume": [1000.0] * len(trade_days),
                "direction": ["buy", "sell", "", ""],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["BBB.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 20.0, 20.0],
                "high": [10.0, 10.0, 20.0, 30.0],
                "low": [10.0, 10.0, 20.0, 20.0],
                "close": [10.0, 10.0, 20.0, 30.0],
                "volume": [1000.0] * len(trade_days),
                "direction": ["buy", "", "", "sell"],
            }
        ),
    }

    baseline = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )
    guarded = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
        risk_cfg=risk_cfg,
    )

    baseline_nv = baseline.merged_df["sum_net_value"].tolist()
    guarded_nv = guarded.merged_df["sum_net_value"].tolist()
    assert guarded_nv == baseline_nv
    assert abs(float(guarded.merged_df["sum_net_value"].iloc[-1]) - 2.0) < 1e-12
    assert abs(float(guarded.merged_df["daily_return"].iloc[-1]) - (1.0 / 3.0)) < 1e-12


def test_broker_next_open_budget_uses_open_not_close(tmp_path: Path):
    cfg = _make_cfg(tmp_path, max_gross_exposure=0.6)
    spec = _make_spec()
    policy = _make_policy()
    price_frames: dict[str, pd.DataFrame] = {}

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    trade_days = [d0, d1, d2, d3]

    signal_df = pd.DataFrame(
        {
            "trade_date": [d0, d1],
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "direction": ["buy", "buy"],
            "score": [2.0, 1.0],
        }
    )

    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * 4,
            "open": [10.0, 10.0, 5.0, 10.0],
            "high": [10.0, 10.0, 100.0, 10.0],
            "low": [10.0, 10.0, 5.0, 10.0],
            "close": [10.0, 10.0, 100.0, 10.0],
            "volume": [1000.0, 1000.0, 1000.0, 1000.0],
            "direction": ["buy", "", "", "sell"],
        }
    )
    price_frames["BBB.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["BBB.SZ"] * 4,
            "open": [10.0, 10.0, 10.0, 10.0],
            "high": [10.0, 10.0, 10.0, 10.0],
            "low": [10.0, 10.0, 10.0, 10.0],
            "close": [10.0, 10.0, 10.0, 10.0],
            "volume": [1000.0, 1000.0, 1000.0, 1000.0],
            "direction": ["", "buy", "", "sell"],
        }
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    assert fills is not None
    bbb_buy = fills.loc[
        (fills["stock_code"].astype(str) == "BBB.SZ") & (fills["side"].astype(str) == "buy"),
        :,
    ]
    assert not bbb_buy.empty


def test_broker_continuous_topn_same_stock_does_not_rebuy_while_holding(tmp_path: Path):
    cfg = _make_cfg(tmp_path, max_gross_exposure=0.6)
    spec = _make_spec()
    policy = _make_policy()
    price_frames: dict[str, pd.DataFrame] = {}

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    trade_days = [d0, d1, d2, d3]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0, d1],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "direction": ["buy", "buy"],
            "score": [2.0, 2.0],
        }
    )
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * 4,
            "open": [10.0, 10.0, 8.0, 9.0],
            "high": [10.0, 10.0, 8.0, 9.0],
            "low": [10.0, 10.0, 8.0, 9.0],
            "close": [10.1, 10.0, 8.0, 9.0],
            "volume": [1000.0, 1000.0, 1000.0, 1000.0],
            "direction": ["buy", "buy", "", "sell"],
        }
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    buy_fills = fills.loc[
        (fills["stock_code"].astype(str) == "AAA.SZ") & (fills["side"].astype(str) == "buy"),
        :,
    ]
    assert len(buy_fills) == 1
    assert int(buy_fills.iloc[0]["qty"]) == 60


def test_assess_broker_fallback_file_not_polluted_after_zero_fill_run(tmp_path: Path):
    cfg = _make_cfg(tmp_path, enable_no_trade_day=True, fast_pipeline=False)
    spec = _make_spec()
    policy = _make_policy()
    price_frames: dict[str, pd.DataFrame] = {}

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    trade_days = [d0, d1]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    stale_path = cfg.paths.net_value_unique_date / "portfolio_fills.csv"
    pd.DataFrame(
        [
            {
                "order_id": "order_old",
                "trade_date": "2024-01-01",
                "stock_code": "OLD.SZ",
                "side": "buy",
                "qty": 1,
                "price": 1.0,
            }
        ]
    ).to_csv(stale_path, index=False)
    pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.0],
            "high": [10.0, 10.0],
            "low": [10.0, 10.0],
            "close": [10.0, 10.0],
            "volume": [1000.0, 0.0],
            "direction": ["buy", "sell"],
        }
    ).to_csv(cfg.paths.stock_data / "AAA.SZ_data.csv", index=False)

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )
    fills = load_assess_broker_fills(fills_df=result.fills_df)
    assert isinstance(fills, pd.DataFrame)
    assert fills.empty


def test_broker_applies_risk_control_when_enabled(tmp_path: Path):
    cfg = _make_cfg(tmp_path, max_gross_exposure=1.0)
    spec = _make_spec()
    policy = _make_policy()
    price_frames: dict[str, pd.DataFrame] = {}

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    d4 = pd.Timestamp("2024-01-08")
    trade_days = [d0, d1, d2, d3, d4]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * len(trade_days),
            "open": [10.0, 10.0, 8.0, 6.0, 4.0],
            "high": [10.0, 10.0, 8.0, 6.0, 4.0],
            "low": [10.0, 8.0, 6.0, 4.0, 4.0],
            "close": [10.0, 8.0, 6.0, 4.0, 4.0],
            "volume": [1000.0] * len(trade_days),
            "direction": ["buy", "", "", "", "sell"],
        }
    )

    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=True,
        enable_dd=False,
        warn_dd=-0.10,
        danger_dd=-0.20,
        lock_dd=-0.30,
        nv_warn=0.95,
        nv_danger=0.90,
        nv_clear=0.80,
        nv_ratios=(1.0, 0.6, 0.3, 0.0),
        dd_ratios=(1.0, 1.0, 1.0, 1.0),
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
        risk_cfg=risk_cfg,
    )

    out = result.merged_df
    assert "net_value_raw" in out.columns
    assert "final_position_ratio" in out.columns
    assert float(out["final_position_ratio"].min()) <= 0.6
    assert float(out["sum_net_value"].iloc[-1]) >= float(out["net_value_raw"].iloc[-1])


def test_broker_risk_control_keeps_effective_utilization_when_position_not_full(tmp_path: Path):
    cfg = _make_cfg(tmp_path, max_gross_exposure=1.0)
    spec = SimpleNamespace(
        sort_spec=[("score", False)],
        portfolio_num_j=1,
        portfolio_num_i=1,
    )
    policy = _make_policy()
    price_frames: dict[str, pd.DataFrame] = {}

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    trade_days = [d0, d1, d2]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * len(trade_days),
            "open": [500.0, 600.0, 600.0],
            "high": [500.0, 600.0, 600.0],
            "low": [500.0, 600.0, 600.0],
            "close": [500.0, 600.0, 600.0],
            "volume": [1000.0] * len(trade_days),
            "direction": ["buy", "", "sell"],
        }
    )

    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=True,
        enable_dd=False,
        warn_dd=-0.10,
        danger_dd=-0.20,
        lock_dd=-0.30,
        nv_warn=0.10,
        nv_danger=0.05,
        nv_clear=0.01,
        nv_ratios=(1.0, 1.0, 1.0, 1.0),
        dd_ratios=(1.0, 1.0, 1.0, 1.0),
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
        risk_cfg=risk_cfg,
    )

    out = result.merged_df
    day1 = out.loc[out["trade_date"] == d1].iloc[0]
    assert abs(float(day1["final_position_ratio"]) - 1.0) < 1e-12
    assert abs(float(day1["utilization_rate"]) - 0.6) < 1e-12
    assert abs(float(day1["effective_position_ratio"]) - 0.6) < 1e-12
    assert abs(float(day1["position_value"]) - 600.0) < 1e-12
    assert abs(float(day1["cash"]) - 400.0) < 1e-12


def test_broker_intraday_sell_respects_allow_intraday_false(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    spec = _make_spec()
    policy = _make_policy(allow_intraday=False)
    price_frames: dict[str, pd.DataFrame] = {}

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    trade_days = [d0, d1, d2]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * 3,
            "open": [10.0, 10.0, 10.0],
            "high": [10.0, 10.0, 10.0],
            "low": [10.0, 10.0, 10.0],
            "close": [10.0, 10.0, 10.0],
            "volume": [1000.0, 1000.0, 1000.0],
            "direction": ["buy", "sell", ""],
        }
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    sells = fills.loc[fills["side"] == "sell", "trade_date"].tolist()
    assert sells, "expected sell fill"
    assert pd.Timestamp(sells[0]).normalize() == d2


def test_broker_intraday_sell_respects_allow_intraday_true(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    spec = _make_spec()
    policy = _make_policy(allow_intraday=True)
    price_frames: dict[str, pd.DataFrame] = {}

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    trade_days = [d0, d1, d2]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * 3,
            "open": [10.0, 10.0, 10.0],
            "high": [10.0, 10.0, 10.0],
            "low": [10.0, 10.0, 10.0],
            "close": [10.0, 10.0, 10.0],
            "volume": [1000.0, 1000.0, 1000.0],
            "direction": ["buy", "sell", ""],
        }
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    sells = fills.loc[fills["side"] == "sell", "trade_date"].tolist()
    assert sells, "expected sell fill"
    assert pd.Timestamp(sells[0]).normalize() == d1


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("max_gross_exposure", 0.0),
        ("max_single_position_pct", 0.0),
    ],
)
def test_broker_rejects_invalid_portfolio_caps(tmp_path: Path, field: str, value: float):
    kwargs = {field: value}
    cfg = _make_cfg(tmp_path, **kwargs)
    spec = _make_spec()
    policy = _make_policy()
    price_frames: dict[str, pd.DataFrame] = {}

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    trade_days = [d0, d1]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * len(trade_days),
            "open": [10.0, 10.0],
            "high": [10.0, 10.0],
            "low": [10.0, 10.0],
            "close": [10.0, 10.0],
            "volume": [1000.0, 1000.0],
            "direction": ["buy", ""],
        }
    )

    with pytest.raises(DataValidationError, match=field):
        run_broker_portfolio(
            signal_df,
            trade_days,
            price_frames=price_frames,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
        )
