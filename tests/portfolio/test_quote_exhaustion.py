"""Security ownership must survive missing quotes and unsuccessful exits."""

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.decisions import DecisionBatch, DecisionIdentity
from backtest.engines.contracts import (
    EngineRequest,
    EngineRuntimeConfig,
    EngineServices,
    EngineSpec,
    RunSpec,
    resolve_execution,
)
from backtest.engines.registry import compose_engine
from backtest.evaluation.assess import build_assess_summary_from_segments
from backtest.netvalue.positions import build_position_and_returns_cash_result, build_position_and_returns_close_result
from config import get_config
from core.contracts.execution import ExecutionPolicy
from core.exceptions import DataValidationError
from strategies.spec import get_strategy_spec
from tests.support.panel_native_fixtures import make_panel_selection, make_quote_store
from tests.support.slot_broker_engine import DummyStrategy

pytestmark = pytest.mark.unit
A, B = "300280.SZ", "688205.SH"
DAYS = pd.bdate_range("2025-10-10", periods=8)
SPEC = get_strategy_spec(module=DummyStrategy())


def _cfg(engine="legacy", *, jit=False):
    cfg = get_config()
    return replace(
        cfg,
        run=replace(cfg.run, quiet=True),
        performance=replace(cfg.performance, net_value_jit=jit),
        portfolio=replace(
            cfg.portfolio,
            engine=engine,
            initial_capital=33000.0,
            lot_size=1,
            cash_buffer_pct=0.0,
            max_single_position_pct=1.0,
            max_gross_exposure=1.0,
            empty_reentry_mode="fill_all",
            enable_group_diversify=False,
        ),
        transaction_cost=replace(
            cfg.transaction_cost,
            enable=True,
            commission_rate=0.001,
            min_commission=0.0,
            stamp_duty_rate=0.001,
            slippage_bps=0.0,
            include_buy_commission=True,
            include_sell_commission=True,
        ),
        trade_constraints=replace(
            cfg.trade_constraints,
            require_next_bar=True,
            enable_no_trade_day=True,
            enable_limit=True,
            enable_volume_limit=False,
        ),
    )


def _frame(code, count, price):
    return pd.DataFrame(
        {
            "trade_date": DAYS[:count],
            "stock_code": code,
            "open": price,
            "high": price,
            "low": price,
            "close": price,
            "pre_close": price,
            "volume": 1000000.0,
            "direction": "",
        }
    )


def _run(engine, prices, *, timing="next_open", jit=False, replacement_days=(4,), cfg=None):
    signals = pd.DataFrame(
        {
            "trade_date": [DAYS[0], *(DAYS[day] for day in replacement_days)],
            "stock_code": [A, *([B] * len(replacement_days))],
            "direction": ["buy"] * (1 + len(replacement_days)),
        }
    )
    panel, selection = make_panel_selection(prices, signals)
    cfg = _cfg(engine, jit=jit) if cfg is None else cfg
    policy = ExecutionPolicy("next_open", timing, False, False)
    result = compose_engine(engine).run(
        EngineRequest(
            RunSpec(str(DAYS[0].date()), str(DAYS[-1].date())),
            EngineSpec(
                engine, resolve_execution(engine, "curve").calculation, EngineRuntimeConfig.from_app_config(cfg), SPEC
            ),
            DecisionBatch(DecisionIdentity("quote_exhaustion_test"), selection, panel.quote_store(), DAYS),
            policy,
            SimpleNamespace(enabled=False),
            EngineServices(),
        )
    )
    return result, cfg, policy


@pytest.mark.parametrize("engine", ["broker", "slot_broker"])
def test_missing_volume_defers_strategy_sell_to_next_tradable_open(engine):
    frame = _frame(A, len(DAYS), 10.0)
    frame.loc[0, "direction"] = "buy"
    frame.loc[2, "direction"] = "sell"
    frame.loc[3, "volume"] = np.nan
    cfg = _cfg(engine)
    cfg = replace(
        cfg, trade_constraints=replace(cfg.trade_constraints, enable_no_trade_day=False, enable_volume_limit=True)
    )
    result, _, _ = _run(engine, {A: frame}, cfg=cfg, replacement_days=())
    execution = result.execution
    fills = execution.fills_df
    assert fills.side.tolist() == ["buy", "sell"]
    assert pd.to_datetime(fills.trade_date).tolist() == [DAYS[1], DAYS[4]]
    assert fills.qty.iloc[0] == fills.qty.iloc[1]
    skipped = execution.orders_df.loc[execution.orders_df.reason.eq("volume_limit")]
    assert pd.to_datetime(skipped.trade_date).tolist() == [DAYS[3]]


@pytest.mark.parametrize("engine", ["broker", "slot_broker"])
@pytest.mark.parametrize("enabled", [False, True])
def test_absent_volume_column_blocks_only_a_volume_limited_order(engine, enabled):
    frame = _frame(A, len(DAYS), 10.0).drop(columns="volume")
    frame.loc[0, "direction"] = "buy"
    cfg = _cfg(engine)
    cfg = replace(
        cfg, trade_constraints=replace(cfg.trade_constraints, enable_no_trade_day=False, enable_volume_limit=enabled)
    )
    result, _, _ = _run(engine, {A: frame}, cfg=cfg, replacement_days=())
    execution = result.execution
    assert execution.fills_df.empty == enabled
    if enabled:
        assert execution.orders_df.reason.tolist() == ["volume_limit"]
    else:
        assert execution.fills_df.side.tolist() == ["buy"]


@pytest.mark.parametrize("engine,jit", [("legacy", False), ("legacy", True), ("slot", False), ("slot_broker", False)])
@pytest.mark.parametrize("timing", ["signal_close", "next_open"])
def test_exhausted_quote_keeps_slot_owner_without_sale_or_replacement(engine, jit, timing):
    prices = {A: _frame(A, 2, 0.33), B: _frame(B, 8, 106.30)}
    result, cfg, policy = _run(engine, prices, timing=timing, jit=jit)
    execution = result.execution
    allocated = execution.trading_frames["df_1_1"]
    out = execution.processed_frames["df_1_1"]
    assert allocated.stock_code.eq(A).all()
    assert allocated.loc[2:, ["open", "close"]].isna().all().all()
    assert out.position.iloc[1:].eq(1).all()
    assert out.buy_price.notna().sum() == 1 and out.sell_price.notna().sum() == 0
    assert np.allclose(out.daily_return.iloc[2:], 0)
    assert 0.998 < out.net_value.iloc[-1] < 1.0
    if engine == "slot_broker":
        assert execution.fills_df.side.tolist() == ["buy"]
        assert execution.orders_df.side.tolist() == ["buy"]
    source = result.assessment_source
    ctx = SimpleNamespace(
        cfg=cfg, spec=SPEC, execution_policy=policy, net_value_runtime=None, risk_cfg=SimpleNamespace(enabled=False)
    )
    summary = build_assess_summary_from_segments(
        ctx,
        dict(source.trading_frames),
        assess_stock_count=2,
        accounting_mode=source.accounting_mode,
        quote_store=source.quote_store,
    )
    assert abs(summary["未加权平均每笔收益率"].iloc[0]) < 0.01


@pytest.mark.parametrize("timing", ["signal_close", "next_open"])
@pytest.mark.parametrize("jit", [False, True])
def test_legacy_rejects_owner_switch_before_sale_including_blank_rows(timing, jit):
    frame = _frame(A, 8, 0.33)
    frame.loc[0, "direction"] = "buy"
    frame.loc[2:3, ["stock_code", "open", "close"]] = [None, np.nan, np.nan]
    frame.loc[4:, ["stock_code", "open", "close"]] = [B, 106.30, 106.30]
    frame.loc[4, "direction"] = "buy"
    with pytest.raises(DataValidationError, match="stock_code switch before an executed sell"):
        build_position_and_returns_close_result(
            frame, execution_policy=ExecutionPolicy("next_open", timing, False, False), cfg=_cfg(jit=jit)
        )


@pytest.mark.parametrize("engine", ["legacy", "slot", "slot_broker"])
def test_invalid_sell_price_does_not_release_slot(engine):
    old = _frame(A, 3, 0.33)
    old.loc[2, ["direction", "close"]] = ["sell", np.nan]
    result, _, _ = _run(engine, {A: old, B: _frame(B, 8, 106.30)}, timing="signal_close")
    out = result.execution.processed_frames["df_1_1"]
    assert out.stock_code.eq(A).all()
    assert out.sell_price.isna().all()
    assert out.position.iloc[-1] == 1
    assert np.allclose(out.daily_return.iloc[2:], 0)


@pytest.mark.parametrize("engine,jit", [("legacy", False), ("legacy", True), ("slot", False), ("slot_broker", False)])
def test_new_position_without_close_uses_its_own_price_and_normal_rotation_costs(engine, jit):
    old = _frame(A, 4, 0.33)
    old.loc[2, "direction"] = "sell"
    new = _frame(B, 8, 106.30)
    new.loc[4:5, "close"] = np.nan
    result, _, _ = _run(engine, {A: old, B: new}, jit=jit)
    out = result.execution.processed_frames["df_1_1"]
    assert out.buy_price.notna().sum() == 2 and out.sell_price.notna().sum() == 1
    assert out.daily_return.abs().max() < 0.003
    assert 0.995 < out.net_value.iloc[-1] < 0.997
    if engine != "legacy":
        assert out.loc[out.stock_code.eq(B), "mark_price"].eq(106.30).all()


@pytest.mark.parametrize("timing", ["signal_close", "next_open"])
def test_cash_code_displacement_does_not_invent_sell_or_consume_foreign_sell(timing):
    planned = _frame(A, 8, 0.33)
    planned.loc[0, "direction"] = "buy"
    planned.loc[2:3, ["stock_code", "open", "close"]] = [None, np.nan, np.nan]
    planned.loc[4:, ["stock_code", "open", "close"]] = [B, 106.30, 106.30]
    planned.loc[4, "direction"] = "buy"
    planned.loc[6, "direction"] = "sell"
    result = build_position_and_returns_cash_result(
        planned,
        initial_capital=33000.0,
        execution_policy=ExecutionPolicy("next_open", timing, False, False),
        cfg=_cfg("slot"),
        quote_store=make_quote_store({A: _frame(A, 8, 0.33), B: _frame(B, 8, 106.30)}),
    )
    assert result.fills_df.side.tolist() == ["buy"]
    assert result.orders_df.side.tolist() == ["buy"]
    assert result.frame.stock_code.eq(A).all()
    assert np.allclose(result.frame.daily_return.iloc[2:], 0)
    assert result.cost_summary["sell_cnt"] == 0


def test_cash_no_cost_comparison_replays_original_security_signals():
    planned = _frame(A, 8, 0.33)
    planned.loc[0, "direction"] = "buy"
    planned.loc[4:, ["stock_code", "open", "close"]] = [B, 106.30, 106.30]
    planned.loc[4, "direction"] = "sell"
    old = _frame(A, 8, 0.33)
    old.loc[6:, ["open", "high", "low", "close", "pre_close"]] = 0.36
    quotes = make_quote_store({A: old, B: _frame(B, 8, 106.30)})
    cfg = _cfg("slot")
    kwargs = dict(
        initial_capital=33000.0,
        execution_policy=ExecutionPolicy("next_open", "signal_close", False, False),
        quote_store=quotes,
    )
    with_cost = build_position_and_returns_cash_result(planned, cfg=cfg, **kwargs)
    no_cost = build_position_and_returns_cash_result(
        planned, cfg=replace(cfg, transaction_cost=replace(cfg.transaction_cost, enable=False)), **kwargs
    )
    assert with_cost.fills_df.side.tolist() == ["buy"]
    assert with_cost.cost_summary["net_value_pre_cost"] == pytest.approx(no_cost.frame.net_value.iloc[-1])
    assert no_cost.frame.net_value.iloc[-1] > 1.08


@pytest.mark.parametrize("engine", ["legacy", "slot", "slot_broker", "broker"])
def test_terminal_report_uses_held_security_mark_without_a_sell_fill(engine):
    old = _frame(A, 2, 0.33)
    old.loc[1, ["close", "high"]] = 0.36
    result, _, _ = _run(engine, {A: old, B: _frame(B, 8, 106.30)})
    execution = result.execution
    trades = execution.trade_segments_df
    assert len(trades) == 1 and trades.stock_code.iloc[0] == A
    assert bool(trades.window_end_mark.iloc[0])
    assert pd.Timestamp(trades["卖出日"].iloc[0]) == DAYS[-1]
    assert 0.08 < trades["盈亏"].iloc[0] < 0.10
    if engine in {"slot_broker", "broker"}:
        assert execution.fills_df.side.tolist() == ["buy"]


@pytest.mark.parametrize("engine", ["legacy", "slot", "slot_broker"])
def test_invalid_close_exit_retries_on_the_old_securitys_later_open(engine):
    old = _frame(A, 4, 0.33)
    old.loc[2, ["direction", "close"]] = ["sell", np.nan]
    old.loc[3, ["open", "high", "close"]] = 0.34
    result, _, _ = _run(engine, {A: old, B: _frame(B, 8, 106.30)}, timing="signal_close")
    out = result.execution.processed_frames["df_1_1"]
    assert out.sell_price.dropna().tolist() == pytest.approx([0.34])
    assert out.loc[out.sell_price.notna(), "stock_code"].tolist() == [A]
    assert out.buy_price.dropna().tolist() == pytest.approx([0.33, 106.30])


def _block_quote(frame, idx, kind):
    if kind == "limit_down":
        frame.loc[idx, ["open", "high", "low", "close", "pre_close"]] = [8.0, 8.0, 8.0, 8.0, 10.0]
    else:
        frame.loc[idx, "volume"] = 0.0


@pytest.mark.parametrize("engine,jit", [("legacy", False), ("legacy", True), ("slot", False), ("slot_broker", False)])
@pytest.mark.parametrize("kind", ["limit_down", "zero_volume"])
@pytest.mark.parametrize("exit_mode", ["pending_open", "signal_close", "next_open"])
def test_untradable_exit_keeps_slot_and_does_not_create_rotation_costs(engine, jit, kind, exit_mode):
    old = _frame(A, 3 if exit_mode == "signal_close" else 4, 10.0)
    old.loc[2, "direction"] = "sell"
    if exit_mode == "pending_open":
        old.loc[2, "close"] = np.nan
    _block_quote(old, len(old) - 1, kind)
    timing = "next_open" if exit_mode == "next_open" else "signal_close"
    result, _, _ = _run(engine, {A: old, B: _frame(B, 8, 106.30)}, timing=timing, jit=jit)
    execution = result.execution
    assert execution.trading_frames["df_1_1"].stock_code.eq(A).all()
    out = execution.processed_frames["df_1_1"]
    assert out.stock_code.eq(A).all() and out.position.iloc[-1] == 1
    assert out.sell_price.isna().all() and out.buy_price.notna().sum() == 1
    summary = execution.cost_summary_df.iloc[0]
    assert summary.buy_cnt == 1 and summary.sell_cnt == 0
    if engine == "slot_broker":
        assert execution.fills_df.side.tolist() == ["buy"]
        reason = "limit_locked" if kind == "limit_down" else "no_trade_day"
        assert reason in execution.orders_df.reason.tolist()


@pytest.mark.parametrize("engine,jit", [("legacy", False), ("legacy", True), ("slot", False), ("slot_broker", False)])
@pytest.mark.parametrize("kind", ["limit_down", "zero_volume"])
@pytest.mark.parametrize("require_next_bar", [False, True])
def test_pending_sell_waits_through_blocked_opens_then_executes_once(engine, jit, kind, require_next_bar):
    old = _frame(A, 6, 10.0)
    old.loc[2, ["direction", "close"]] = ["sell", np.nan]
    for idx in (3, 4):
        _block_quote(old, idx, kind)
    old.loc[5, ["open", "high", "low", "close", "pre_close"]] = [9.2, 9.4, 9.2, 9.4, 10.0]
    cfg = _cfg(engine, jit=jit)
    cfg = replace(cfg, trade_constraints=replace(cfg.trade_constraints, require_next_bar=require_next_bar))
    result, _, _ = _run(
        engine, {A: old, B: _frame(B, 8, 106.30)}, timing="signal_close", jit=jit, replacement_days=(4, 6), cfg=cfg
    )
    out = result.execution.processed_frames["df_1_1"]
    assert out.loc[out.trade_date.lt(DAYS[5]), "sell_price"].isna().all()
    sold = out.loc[out.sell_price.notna()]
    assert sold.stock_code.tolist() == [A] and sold.trade_date.tolist() == [DAYS[5]]
    assert sold.sell_price.tolist() == pytest.approx([9.2])
    bought = out.loc[out.buy_price.notna()]
    assert bought.stock_code.tolist() == [A, B]
    assert bought.trade_date.tolist() == [DAYS[1], DAYS[7]]
    assert out.loc[out.trade_date.isin(DAYS[3:5]), "position"].eq(1).all()
    summary = result.execution.cost_summary_df.iloc[0]
    assert summary.buy_cnt == 2 and summary.sell_cnt == 1


@pytest.mark.parametrize("engine,jit", [("legacy", False), ("legacy", True), ("slot", False), ("slot_broker", False)])
@pytest.mark.parametrize("kind", ["limit_down", "zero_volume"])
def test_exit_constraints_follow_explicit_config_switches(engine, jit, kind):
    old = _frame(A, 4, 10.0)
    old.loc[2, ["direction", "close"]] = ["sell", np.nan]
    _block_quote(old, 3, kind)
    cfg = _cfg(engine, jit=jit)
    cfg = replace(cfg, trade_constraints=replace(cfg.trade_constraints, enable_limit=False, enable_no_trade_day=False))
    result, _, _ = _run(engine, {A: old, B: _frame(B, 8, 106.30)}, timing="signal_close", jit=jit, cfg=cfg)
    out = result.execution.processed_frames["df_1_1"]
    assert out.sell_price.dropna().tolist() == pytest.approx([8.0 if kind == "limit_down" else 10.0])
    assert out.loc[out.buy_price.notna(), "stock_code"].tolist() == [A, B]


@pytest.mark.parametrize("jit", [False, True])
@pytest.mark.parametrize("price,previous_close,name", [(18.0, 20.0, "普通股票"), (9.5, 10.0, "ST样例")])
def test_legacy_exit_uses_execution_day_previous_close_and_name(jit, price, previous_close, name):
    from backtest.allocation.allocator import _resolve_segment_end
    from backtest.netvalue.positions import add_position_and_returns_close_jit

    frame = _frame("600001.SH", 3, 10.0)
    frame["stock_name"] = ["普通股票", "普通股票", name]
    frame.loc[0, "direction"] = "buy"
    frame.loc[2, ["direction", "open", "close", "high", "low", "pre_close"]] = [
        "sell",
        price,
        price,
        price,
        price,
        previous_close,
    ]
    cfg = _cfg(jit=jit)
    meta = {column: frame[column].to_numpy() for column in ("open", "close", "volume", "pre_close")}
    meta.update(
        stock_codes=frame.stock_code.to_numpy(), stock_names=frame.stock_name.to_numpy(), sell_pos=np.array([2])
    )
    assert _resolve_segment_end(
        meta, idx=0, last_allowed_idx=2, sell_timing="signal_close", cons_cfg=cfg.trade_constraints
    ) == (2, True, False)
    if jit:
        pytest.importorskip("numba")
        out = add_position_and_returns_close_jit(frame, cfg=cfg)
    else:
        out = build_position_and_returns_close_result(
            frame, execution_policy=ExecutionPolicy("next_open", "signal_close", False, False), cfg=cfg
        ).frame
    assert out.sell_price.isna().all() and out.position.iloc[-1] == 1


@pytest.mark.parametrize("jit", [False, True])
@pytest.mark.parametrize("buy_timing", ["next_open", "signal_close"])
@pytest.mark.parametrize("blocked", ["limit_up", "zero_volume", "missing_volume"])
def test_legacy_direct_buy_obeys_actual_execution_constraints(jit, buy_timing, blocked):
    frame = _frame(A, 3, 10.0)
    frame.loc[0, "direction"] = "buy"
    entry_idx = 1 if buy_timing == "next_open" else 0
    if blocked == "limit_up":
        frame.loc[entry_idx, ["open", "close"]] = 12.0
    else:
        frame.loc[entry_idx, "volume"] = 0.0 if blocked == "zero_volume" else np.nan
    result = build_position_and_returns_close_result(
        frame, execution_policy=ExecutionPolicy(buy_timing, "signal_close", False, False), cfg=_cfg(jit=jit)
    )
    assert result.frame.buy_price.isna().all()
    assert result.frame.position.eq(0).all()
    assert result.frame.net_value.eq(1.0).all()


@pytest.mark.parametrize("engine", ["legacy", "slot"])
@pytest.mark.parametrize("supplied_previous_close", [None, 80.0])
def test_signal_close_rotation_never_uses_previous_security_close(engine, supplied_previous_close):
    frame = pd.concat([_frame(A, 2, 10.0), _frame(B, 4, 100.0).iloc[2:]], ignore_index=True)
    frame["direction"] = ["buy", "sell", "buy", ""]
    frame = frame.drop(columns="pre_close")
    if supplied_previous_close is not None:
        frame["pre_close"] = [10.0, 10.0, supplied_previous_close, 100.0]
    cfg = _cfg(engine)
    # This case specifically exercises the explicit legacy approximation and
    # still forbids borrowing another security's preceding close.
    if supplied_previous_close is None:
        cfg = replace(cfg, trade_constraints=replace(cfg.trade_constraints, require_pre_close=False))
    policy = ExecutionPolicy("signal_close", "signal_close", False, False)
    if engine == "legacy":
        result = build_position_and_returns_close_result(frame, execution_policy=policy, cfg=cfg)
    else:
        result = build_position_and_returns_cash_result(
            frame, initial_capital=33000.0, execution_policy=policy, cfg=cfg
        )
    expected = [A, B] if supplied_previous_close is None else [A]
    assert result.frame.loc[result.frame.buy_price.notna(), "stock_code"].tolist() == expected


def test_legacy_checks_only_order_attempts_and_each_pending_retry(monkeypatch):
    import backtest.netvalue.positions as positions

    calls = []
    real_check = positions.check_execution_quote_at

    def checked(meta, **kwargs):
        calls.append((kwargs["side"], kwargs["idx"]))
        return real_check(meta, **kwargs)

    monkeypatch.setattr(positions, "check_execution_quote_at", checked)
    frame = _frame(A, 8, 10.0)
    frame.loc[0, "direction"] = "buy"
    frame.loc[3, "direction"] = "sell"
    frame.loc[3:5, "volume"] = 0.0
    out = positions.add_position_and_returns_close(
        frame,
        execution_policy=ExecutionPolicy("next_open", "signal_close", False, False),
        cfg=_cfg(),
        apply_costs=False,
    )
    assert calls == [("buy", 1), ("sell", 3), ("sell", 4), ("sell", 5), ("sell", 6)]
    assert out.loc[out.sell_price.notna(), "trade_date"].tolist() == [DAYS[6]]
