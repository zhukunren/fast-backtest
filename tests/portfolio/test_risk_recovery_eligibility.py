"""Cross-engine risk restoration on a trading day when membership changes."""

from dataclasses import replace
from types import MappingProxyType

import numpy as np
import pandas as pd
import pytest

from backtest.constraints import RiskQuotePolicy
from backtest.decisions import DecisionBatch, DecisionIdentity
from backtest.engines.contracts import EngineRequest, EngineRuntimeConfig, EngineServices, EngineSpec, RunSpec
from backtest.engines.registry import default_engine_catalog
from backtest.result import LedgerExecutionArtifacts
from config import apply_config_overrides, get_config
from core.constants import COL_UNIVERSE_ELIGIBLE
from core.contracts.execution import ExecutionPolicy
from core.exceptions import DataValidationError
from core.panel.storage import PricePanel
from data.universe_utils import annotate_historical_st
from strategies.spec import get_strategy_risk_config, get_strategy_spec
from tests.support.panel_native_fixtures import make_panel_selection
from tests.support.slot_broker_engine import DummyStrategy

pytestmark = pytest.mark.integration
DATES = pd.bdate_range("2024-01-02", periods=7)
CODE = "600001.SH"
RISK_REPLAY_ENGINES = ("broker", "slot", "slot_broker")


def _run_recovery(engine, recovery_name, *, filter_st=True, volume=1_000_000.0, volume_limit=False, no_trade_day=True):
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
            "volume": volume,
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
            "trade_constraints.enable_no_trade_day": no_trade_day,
            "trade_constraints.enable_limit": True,
            "trade_constraints.enable_volume_limit": volume_limit,
            "trade_constraints.max_participation_rate": 0.1,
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
            engine,
            execution.calculation,
            EngineRuntimeConfig.from_app_config(cfg, require_buy_eligibility=filter_st),
            get_strategy_spec(module=strategy),
        ),
        DecisionBatch(DecisionIdentity("risk_recovery"), selection, panel.quote_store(), DATES),
        ExecutionPolicy("next_open", "next_open", True, False),
        risk,
        EngineServices(),
    )
    return catalog.compose(engine, execution=execution).run(request).execution


@pytest.mark.parametrize("engine", ["broker", "slot_broker"])
@pytest.mark.parametrize("missing_day", [1, 2, 4])
@pytest.mark.parametrize("volume_limit", [False, True])
def test_volume_capacity_is_independent_of_no_trade_day_filter(engine, missing_day, volume_limit):
    volumes = np.full(len(DATES), 1_000_000.0)
    volumes[missing_day] = np.nan
    execution = _run_recovery(engine, "Normal", volume=volumes, volume_limit=volume_limit, no_trade_day=False)
    if missing_day == 1 and volume_limit:
        assert execution.fills_df.empty
        assert execution.risk_fills_df.empty
        skipped = execution.orders_df.loc[execution.orders_df.reason.eq("volume_limit")]
        assert pd.to_datetime(skipped.trade_date).tolist() == [DATES[1]]
        assert execution.equity_curve.sum_net_value.eq(1.0).all()
        return

    assert execution.fills_df.qty.tolist() == [10000]
    risk_fills = execution.risk_fills_df
    expected_sell = DATES[3] if missing_day == 2 and volume_limit else DATES[2]
    expected_buy = DATES[5] if missing_day == 4 and volume_limit else DATES[4]
    assert pd.to_datetime(risk_fills.trade_date).tolist() == [expected_sell, expected_buy]
    assert risk_fills.side.tolist() == ["sell", "buy"]
    assert risk_fills.qty.tolist() == [5000, 4800]
    assert risk_fills.cash_after.tolist() == pytest.approx([49000.0, 520.0])
    events = execution.risk_control_events_df
    limited = events.loc[events.reason.eq("volume_limit")]
    assert pd.to_datetime(limited.trade_date).tolist() == ([DATES[missing_day]] if volume_limit else [])


def _assert_risk_account(execution, *, buy_day):
    if isinstance(execution, LedgerExecutionArtifacts):
        fills = execution.risk_fills_df
        assert fills.side.tolist() == ["sell", "buy"]
        assert pd.to_datetime(fills.trade_date).tolist() == [DATES[2], buy_day]
        assert fills.qty.tolist() == [5000, 4800]
        assert fills.price.tolist() == pytest.approx([9.8, 10.1])
        assert fills.cash_after.tolist() == pytest.approx([49000.0, 520.0])
        assert fills.shares_after.tolist() == [5000, 9800]
    else:
        (slot,) = execution.processed_frames.values()
        assert pd.to_datetime(slot.loc[slot.risk_sell_count.eq(1), "trade_date"]).tolist() == [DATES[2]]
        assert pd.to_datetime(slot.loc[slot.risk_buy_count.eq(1), "trade_date"]).tolist() == [buy_day]
        recovery = slot.loc[pd.to_datetime(slot.trade_date).eq(DATES[4])].iloc[0]
        assert (recovery.shares, recovery.cash) == pytest.approx(
            (9800, 520.0) if buy_day == DATES[4] else (5000, 49000.0)
        )
    assert execution.equity_curve.sum_net_value.tolist() == pytest.approx([1.0, 1.0, 0.98, 0.98, 0.995, 0.995, 0.995])


@pytest.mark.parametrize("engine", RISK_REPLAY_ENGINES)
@pytest.mark.parametrize(("recovery_name", "filter_st"), [("Normal", True), ("*ST Later", True), ("*ST Later", False)])
def test_risk_restoration_obeys_execution_day_eligibility(engine, recovery_name, filter_st):
    execution = _run_recovery(engine, recovery_name, filter_st=filter_st)
    blocked = filter_st and recovery_name == "*ST Later"
    _assert_risk_account(execution, buy_day=DATES[5] if blocked else DATES[4])
    events = execution.risk_control_events_df
    rejected = events.loc[events["reason"].eq("execution_ineligible")]
    assert pd.to_datetime(rejected.trade_date).tolist() == ([DATES[4]] if blocked else [])


@pytest.mark.parametrize("engine", RISK_REPLAY_ENGINES)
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
        execution = _run_recovery(engine, "*ST Later", filter_st=filter_st)
        _assert_risk_account(execution, buy_day=DATES[5] if filter_st else DATES[4])


@pytest.mark.parametrize("invalid", [np.ones(len(DATES), dtype=int), np.ones(len(DATES) - 1, dtype=bool)])
def test_engine_rejects_an_invalid_buy_eligibility_column(invalid, monkeypatch):
    original = PricePanel.quote_store

    def with_invalid_eligibility(panel, columns=None):
        quotes = original(panel, columns)
        malformed = {**quotes.columns, COL_UNIVERSE_ELIGIBLE: invalid}
        return replace(quotes, columns=MappingProxyType(malformed))

    monkeypatch.setattr(PricePanel, "quote_store", with_invalid_eligibility)
    with pytest.raises(DataValidationError, match="boolean buy eligibility value per quote row"):
        _run_recovery("broker", "*ST Later")


@pytest.mark.parametrize("invalid", [None, np.nan, 1, "False"])
def test_required_risk_buy_eligibility_is_boolean(invalid):
    policy = RiskQuotePolicy(trade_constraints=None, require_buy_eligibility=True)
    quote = {"volume": 100.0, "execution_close": 10.0, "buy_eligible": invalid}
    with pytest.raises(DataValidationError, match="boolean buy_eligible"):
        policy.rejection(quote, stock_code=CODE, side="buy")
    assert policy.rejection(quote, stock_code=CODE, side="sell") is None
