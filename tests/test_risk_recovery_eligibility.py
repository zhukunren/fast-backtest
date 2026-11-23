"""Cross-engine risk restoration on a trading day when membership changes."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from backtest.constraints import RiskQuotePolicy
from backtest.decisions import DecisionBatch, DecisionIdentity
from backtest.engines.contracts import EngineRequest, EngineRuntimeConfig, EngineServices, EngineSpec, RunSpec
from backtest.engines.registry import default_engine_catalog
from config import apply_config_overrides, get_config
from core.exceptions import DataValidationError
from core.execution_policy import ExecutionPolicy
from data.universe_utils import annotate_historical_st
from strategies.spec import get_strategy_risk_config, get_strategy_spec
from tests_support.panel_native_fixtures import make_panel_selection
from tests_support.slot_broker_engine import DummyStrategy

pytestmark = pytest.mark.integration
DATES = pd.bdate_range("2024-01-02", periods=7)
CODE = "600001.SH"


def _run_recovery(engine, recovery_name, *, filter_st=True):
    closes = [10.0, 10.0, 9.8, 9.8, 10.1, 10.1, 10.1]
    opens = [10.0, *closes[:-1]]
    prices = pd.DataFrame(
        {
            "trade_date": DATES,
            "stock_code": CODE,
            "stock_name": ["Normal"] * 4 + [recovery_name, "Normal", "Normal"],
            "open": opens,
            "high": [max(o, c) for o, c in zip(opens, closes)],
            "low": [min(o, c) for o, c in zip(opens, closes)],
            "close": closes,
            "pre_close": opens,
            "volume": 1_000_000.0,
            "direction": ["buy", "", "", "", "", "", ""],
        }
    )
    if filter_st:
        prices = annotate_historical_st(prices)
    panel, selection = make_panel_selection({CODE: prices}, prices.iloc[:1][["trade_date", "stock_code", "direction"]])
    cfg = apply_config_overrides(
        get_config(),
        {
            "backtest.exclude_st": filter_st,
            "run.quiet": True,
            "portfolio.engine": engine,
            "portfolio.initial_capital": 100_000.0,
            "portfolio.lot_size": 100,
            "portfolio.max_positions": 1,
            "portfolio.max_single_position_pct": 1.0,
            "portfolio.max_gross_exposure": 1.0,
            "portfolio.cash_buffer_pct": 0.0,
            "portfolio.rebalance_on_reentry": False,
            "transaction_cost.enable": False,
            "trade_constraints.enable_no_trade_day": True,
            "trade_constraints.enable_limit": True,
            "trade_constraints.enable_volume_limit": False,
        },
    )
    strategy = DummyStrategy()
    risk = replace(
        get_strategy_risk_config(module=strategy),
        enable_nv=True,
        enable_dd=False,
        nv_warn=0.99,
        nv_danger=0.9,
        nv_clear=0.8,
        nv_ratios=(1.0, 0.5, 0.3, 0.0),
    )
    catalog = default_engine_catalog()
    execution = catalog.resolve(engine, "curve")
    request = EngineRequest(
        RunSpec(str(DATES[0].date()), str(DATES[-1].date())),
        EngineSpec(
            engine, execution.calculation, EngineRuntimeConfig.from_app_config(cfg), get_strategy_spec(module=strategy)
        ),
        DecisionBatch(DecisionIdentity("risk_recovery"), selection, panel.quote_store(), DATES),
        ExecutionPolicy("next_open", "next_open", True, False),
        risk,
        EngineServices(),
    )
    return catalog.compose(engine, execution=execution).run(request).execution


@pytest.mark.parametrize("engine", ["broker", "slot_broker"])
@pytest.mark.parametrize(("recovery_name", "filter_st"), [("Normal", True), ("*ST Later", True), ("*ST Later", False)])
def test_risk_restoration_obeys_execution_day_eligibility(engine, recovery_name, filter_st):
    execution = _run_recovery(engine, recovery_name, filter_st=filter_st)
    fills = execution.risk_fills_df
    blocked = filter_st and recovery_name == "*ST Later"
    assert fills.side.tolist() == ["sell", "buy"]
    assert pd.to_datetime(fills.trade_date).tolist() == [DATES[2], DATES[5] if blocked else DATES[4]]
    assert fills.qty.tolist() == [5000, 4800]
    assert fills.price.tolist() == pytest.approx([9.8, 10.1])
    assert fills.cash_after.tolist() == pytest.approx([49000.0, 520.0])
    assert fills.shares_after.tolist() == [5000, 9800]
    assert execution.equity_curve.sum_net_value.tolist() == pytest.approx([1.0, 1.0, 0.98, 0.98, 0.995, 0.995, 0.995])
    events = execution.risk_control_events_df
    rejected = events.loc[events["reason"].eq("execution_ineligible")]
    assert pd.to_datetime(rejected.trade_date).tolist() == ([DATES[4]] if blocked else [])


@pytest.mark.parametrize("engine", ["broker", "slot_broker"])
@pytest.mark.parametrize(("day_index", "filter_st"), [(4, True), (2, True), (4, False)])
def test_lost_eligibility_in_a_risk_quote(engine, day_index, filter_st, monkeypatch):
    date = DATES[day_index]
    if engine == "broker":
        from backtest.broker import risk_fills

        original = risk_fills.positions_by_date

        def positions_with_missing_field(snapshots):
            positions = original(snapshots)
            positions[date][CODE].pop("buy_eligible", None)
            return positions

        monkeypatch.setattr(risk_fills, "positions_by_date", positions_with_missing_field)
    else:
        from backtest.netvalue import cash_quotes

        exact_quote = cash_quotes._exact_quote

        def quote_with_missing_field(index, position):
            quote = exact_quote(index, position)
            return replace(quote, buy_eligible=None) if index.dates[position] == date.to_datetime64() else quote

        monkeypatch.setattr(cash_quotes, "_exact_quote", quote_with_missing_field)

    if filter_st and day_index == 4:
        with pytest.raises(DataValidationError, match="buy_eligible"):
            _run_recovery(engine, "*ST Later", filter_st=filter_st)
    else:
        fills = _run_recovery(engine, "*ST Later", filter_st=filter_st).risk_fills_df
        assert pd.to_datetime(fills.trade_date).tolist() == [DATES[2], DATES[5] if filter_st else DATES[4]]


@pytest.mark.parametrize("invalid", [None, np.nan, 1, "False"])
def test_required_risk_buy_eligibility_is_boolean(invalid):
    policy = RiskQuotePolicy(trade_constraints=None, require_buy_eligibility=True)
    quote = {"volume": 100.0, "execution_close": 10.0, "buy_eligible": invalid}
    with pytest.raises(DataValidationError, match="boolean buy_eligible"):
        policy.rejection(quote, stock_code=CODE, side="buy")
    assert policy.rejection(quote, stock_code=CODE, side="sell") is None
