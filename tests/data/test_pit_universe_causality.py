from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.allocation.allocator import build_trade_segments
from backtest.broker.runner import run_broker_portfolio
from backtest.netvalue.cash_quotes import build_cash_quote_resolver
from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs
from backtest.panel_native import ColumnStore, PanelView, PricePanel
from backtest.panel_native.selection import build_selection
from backtest.runners.batch_support import load_and_seal_panel
from config import get_config
from core.constants import COL_UNIVERSE_ELIGIBLE
from core.contracts.execution import ExecutionPolicy
from data.pit_contract import PITContractError, PITDatasetSpec, UniverseProvider
from data.universe_utils import annotate_historical_st
from strategies.cross_section import apply_cross_section
from strategies.native_kernels import StandardDateKernel

pytestmark = pytest.mark.unit


def _provider(*, future: bool = True, reverse: bool = False):
    names = ["*ST January", "Normal February"]
    if reverse:
        names.reverse()
    frame = pd.DataFrame(
        {
            "stock_code": ["600001.SH", "600001.SH", "600002.SH"],
            "effective_from": ["2024-01-01", "2024-02-01", "2024-01-01"],
            "effective_to": ["2024-01-31", None, None],
            "available_at": ["2024-01-01", "2024-02-01", "2024-01-01"],
            "active": [True, True, True],
            "stock_name": [*names, "Normal B"],
        }
    )
    if not future:
        frame = frame.drop(index=1)
    return UniverseProvider(frame, spec=PITDatasetSpec(name="universe", value_columns=("active", "stock_name")))


def _prices():
    frame = pd.DataFrame(
        {
            "stock_code": ["600001.SH", "600001.SH", "600002.SH", "600002.SH"],
            "trade_date": pd.to_datetime(["2024-01-10", "2024-02-02"] * 2),
            "open": [10.0] * 4,
            "high": [10.0] * 4,
            "low": [10.0] * 4,
            "close": [10.0] * 4,
            "volume": [1000.0] * 4,
            "stock_name": ["TODAYS_STATIC_NAME"] * 4,
            "score": [100.0, 100.0, 1.0, 1.0],
        }
    )
    return frame


@pytest.mark.parametrize("reverse", [False, True])
def test_future_name_record_cannot_change_past_eligibility(reverse):
    old = _provider(future=False, reverse=reverse)
    new = _provider(future=True, reverse=reverse)
    prices = _prices()
    before = old.annotate_panel(prices, exclude_st=True)
    after = new.annotate_panel(prices, exclude_st=True)
    january = prices.trade_date.eq(pd.Timestamp("2024-01-10"))
    pd.testing.assert_frame_equal(before.loc[january], after.loc[january])
    expected = [reverse, not reverse, True, True]
    assert after[COL_UNIVERSE_ELIGIBLE].tolist() == expected
    assert old.candidate_codes() == new.candidate_codes() == ("600001.SH", "600002.SH")
    for date in prices.trade_date.unique():
        mask = after.trade_date.eq(date) & after[COL_UNIVERSE_ELIGIBLE]
        codes = tuple(after.loc[mask, "stock_code"])
        assert new.resolve(date, exclude_st=True).stock_codes == codes
        assert tuple(new.frame_as_of(date, exclude_st=True)["stock_code"]) == codes
    pd.testing.assert_frame_equal(
        after.drop(columns=["stock_name", COL_UNIVERSE_ELIGIBLE]), prices.drop(columns=["stock_name"])
    )


def test_batch_alignment_matches_independent_bitemporal_oracle_on_unsorted_rows():
    records = pd.DataFrame(
        {
            "stock_code": ["600001.SH"] * 4,
            "effective_from": ["2024-01-01", "2024-01-15", "2024-02-01", "2024-02-01"],
            "effective_to": [None, "2024-03-10", None, "2024-03-05"],
            "available_at": ["2024-01-01", "2024-03-01", "2024-02-01", "2024-03-03"],
            "active": [True, True, True, False],
            "stock_name": ["*ST A", "Late older record", "Normal A", "Inactive A"],
        }
    )
    provider = UniverseProvider(records, spec=PITDatasetSpec(name="universe", value_columns=("active", "stock_name")))
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-03-06", "2024-01-02", "2023-12-01", "2024-03-04", "2024-03-01"]),
            "stock_code": ["600001.SH"] * 5,
            "open": 10,
            "high": 10,
            "low": 10,
            "close": 10,
            "volume": 100,
        },
        index=[9, 4, 4, 2, 8],
    )
    aligned = provider.annotate_panel(panel, exclude_st=True)
    for pos, date in enumerate(panel.trade_date):
        source = provider.frame
        visible = source.loc[
            (source.effective_from <= date)
            & (source.available_at <= date)
            & (source.effective_to.isna() | (source.effective_to >= date))
        ]
        expected = None if visible.empty else visible.sort_values(["effective_from", "available_at"]).iloc[-1]
        assert aligned["stock_name"].iloc[pos] == ("" if expected is None else expected.stock_name)
        assert aligned[COL_UNIVERSE_ELIGIBLE].iloc[pos] == (
            expected is not None and bool(expected.active) and not expected.stock_name.startswith("*ST")
        )
    assert aligned.index.equals(panel.index)


def test_runtime_applies_st_exclusion_once_and_keeps_execution_quotes(monkeypatch):
    provider = _provider()
    monkeypatch.setattr("data.market_panel.read_price_panel", lambda *args, **kwargs: _prices())
    monkeypatch.setattr(
        "backtest.runners.batch_support.get_all_stocks", lambda **kwargs: pytest.fail("PIT must not read static names")
    )
    snapshot = SimpleNamespace(universe_provider=lambda: provider)
    cfg = SimpleNamespace(
        backtest=SimpleNamespace(exclude_st=True), portfolio=SimpleNamespace(enable_group_diversify=False)
    )
    panel, _, _ = load_and_seal_panel(
        requested_codes=["600001.SH", "600002.SH"],
        start_read="20240101",
        end_read="20240203",
        cfg=cfg,
        spec=SimpleNamespace(price_columns=None),
        descriptor=SimpleNamespace(advanced=SimpleNamespace(auxiliary_data=(), reference_series=())),
        pit_snapshot=snapshot,
        strategy_data_inputs=None,
        stock_industry_map=None,
        universe_df=None,
        source="parquet",
        profile_timing=False,
        timings={},
    )
    assert panel.row_count == 4
    assert panel.universe_eligible.tolist() == [False, True, True, True]
    assert not panel.universe_eligible.flags.writeable
    resolver = build_cash_quote_resolver(panel.quote_store())
    assert resolver("600001.SH", "2024-01-10").stock_name == "*ST January"
    assert resolver("600001.SH", "2024-02-02").stock_name == "Normal February"
    assert resolver("600001.SH", "2024-01-10").close == 10.0
    selection = build_selection(
        panel,
        ColumnStore(panel),
        buy_raw=np.ones(4, dtype=bool),
        sell_raw=np.ones(4, dtype=bool),
        spec=SimpleNamespace(top_n=1, sort_spec=(("score", False),)),
        cfg=SimpleNamespace(run=SimpleNamespace(topn_candidate_factor=1)),
        execution_policy=SimpleNamespace(buy_timing="signal_close"),
        start_eval="2024-01-01",
        end_eval="2024-02-03",
    )
    assert selection.selected_rows.tolist() == [2, 1]
    assert selection.final_sell.all(), "ST exclusion must not suppress existing-position exits"


def test_missing_record_does_not_change_numeric_membership_semantics():
    frame = _provider().frame.copy()
    frame["active"] = [1, 0, 1]
    provider = UniverseProvider(frame, spec=PITDatasetSpec(name="universe", value_columns=("active",)))
    prices = _prices()
    prices.loc[0, "trade_date"] = pd.Timestamp("2023-12-01")
    annotated = provider.annotate_panel(prices)
    assert annotated[COL_UNIVERSE_ELIGIBLE].tolist() == [False, False, True, True]
    assert provider.resolve("2024-02-02").stock_codes == ("600002.SH",)


@pytest.mark.parametrize("engine", ["broker", "slot_broker"])
@pytest.mark.parametrize("source", ["pit", "panel"])
@pytest.mark.parametrize("st_on_entry", [False, True])
def test_daily_eligibility_blocks_entries_and_keeps_held_quotes_and_exits(engine, source, st_on_entry):
    dates = pd.date_range("2024-01-02", periods=5)
    code = "600001.SH"
    st_date = dates[1] if st_on_entry else dates[2]
    records = pd.DataFrame(
        {
            "stock_code": [code, code],
            "effective_from": [dates[0], st_date],
            "effective_to": [st_date - pd.Timedelta(days=1), None],
            "available_at": [dates[0], st_date],
            "active": [True, True],
            "stock_name": ["Normal", "*ST Later"],
        }
    )
    provider = UniverseProvider(records, spec=PITDatasetSpec(name="universe", value_columns=("active", "stock_name")))
    prices = pd.DataFrame(
        {
            "stock_code": code,
            "trade_date": dates,
            "open": [10, 10, 10, 9.5, 10],
            "high": 10,
            "low": [10, 10, 10, 9.5, 10],
            "close": 10,
            "volume": 1000,
            "pre_close": 10,
            "score": 1.0,
        }
    )
    if source == "pit":
        annotated = provider.annotate_panel(prices, exclude_st=True)
    else:
        names = np.where(dates < st_date, "Normal", "*ST Later")
        annotated = annotate_historical_st(prices.assign(stock_name=names))
    panel = PricePanel.from_frame(annotated)
    cfg = get_config()
    cfg = replace(
        cfg,
        portfolio=replace(
            cfg.portfolio,
            initial_capital=1000,
            lot_size=100,
            max_single_position_pct=1,
            max_positions=1,
            max_gross_exposure=1,
            cash_buffer_pct=0,
        ),
        transaction_cost=replace(cfg.transaction_cost, enable=False),
        trade_constraints=replace(
            cfg.trade_constraints, enable_no_trade_day=True, enable_limit=True, enable_volume_limit=False
        ),
    )
    policy = ExecutionPolicy(buy_timing="next_open", sell_timing="next_open", shift_t1_sell=True, allow_intraday=False)
    spec = SimpleNamespace(top_n=1, sort_spec=(("score", False),), portfolio_num_j=1, portfolio_num_i=1)
    selection = build_selection(
        panel,
        ColumnStore(panel),
        buy_raw=np.array([True, False, False, False, False]),
        sell_raw=np.array([False, False, True, False, False]),
        spec=spec,
        cfg=cfg,
        execution_policy=policy,
        start_eval=dates[0],
        end_eval=dates[-1],
    )
    quotes = panel.quote_store()
    assert selection.selected_rows.tolist() == [0]
    if engine == "broker":
        result = run_broker_portfolio(
            selection,
            quotes,
            dates,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=SimpleNamespace(enabled=False),
        )
        fills = result.fills_df
    else:
        cfg = replace(cfg, portfolio=replace(cfg.portfolio, engine="slot_broker"))
        allocation = build_trade_segments(
            selection=selection, quote_store=quotes, trade_days=dates, execution_policy=policy, cfg=cfg, spec=spec
        )
        assert allocation.diagnostics["skip_execution_ineligible"] == int(st_on_entry)
        if not st_on_entry:
            assert allocation.trading_dfs["df_1_1"].loc[2, "stock_name"] == "*ST Later"
        result = merge_net_value_result_from_trading_dfs(
            allocation.trading_dfs,
            accounting_mode="cash",
            collect_ledger_artifacts=True,
            trade_days=dates,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
            risk_cfg=SimpleNamespace(enabled=False),
            quote_store=quotes,
        )
        fills = result.portfolio_fills_df
    if st_on_entry:
        assert fills.empty
        return
    assert fills.side.tolist() == ["buy", "sell"]
    assert pd.to_datetime(fills.trade_date).tolist() == [dates[1], dates[4]]


def test_risk_accounts_recheck_daily_eligibility_for_buys_only():
    from backtest.broker.execution_contracts import build_price_meta
    from backtest.broker.risk_fill_primitives import risk_trade_rejection as broker_rejection
    from backtest.broker.slot_risk_primitives import overlay_snapshot_execution_quote
    from backtest.broker.slot_risk_primitives import risk_trade_rejection as slot_rejection
    from backtest.broker.snapshots import build_execution_state

    code = "600001.SH"
    day = pd.Timestamp("2024-02-02")
    panel = PricePanel.from_frame(annotate_historical_st(_prices().assign(stock_name="ST Alpha", pre_close=10.0)))
    quotes = panel.quote_store()
    constraints = SimpleNamespace(enable_limit=False, enable_no_trade_day=True)
    state = build_execution_state({code: build_price_meta(quotes, code)}, codes=[code], date_np=day.to_datetime64())
    broker_day = SimpleNamespace(raw_positions=state)
    positions = {day: {code: {"close": 10.0}}}
    overlay_snapshot_execution_quote(positions, quote_resolver=build_cash_quote_resolver(quotes))
    slot_day = SimpleNamespace(raw_positions=positions[day])
    for side, reason in (("buy", "execution_ineligible"), ("sell", None)):
        assert broker_rejection(broker_day, code=code, side=side, trade_constraints=constraints) == reason
        assert slot_rejection(slot_day, stock_code=code, side=side, trade_constraints=constraints) == reason


@pytest.mark.parametrize("parallel", [False, True])
def test_cross_sections_and_native_date_kernel_share_pit_mask(parallel):
    panel = PricePanel.from_frame(_provider().annotate_panel(_prices(), exclude_st=True))
    store = ColumnStore(panel)
    with ThreadPoolExecutor(max_workers=2) as pool:
        options = dict(parallel_executor=pool if parallel else None, parallel_workers=2 if parallel else 1)
        apply_cross_section(
            panel,
            store,
            [
                dict(
                    source_col="score",
                    output_col="rank",
                    method="rank",
                    pct_col="pct",
                    count_col="count",
                    ascending=False,
                ),
                dict(source_col="score", output_col="mean", method="mean"),
            ],
            **options,
        )
        apply_cross_section(
            panel, store, [dict(source_col="score", output_col="xs_rank", method="rank", ascending=False)], **options
        )
    assert np.isnan(store.column("rank")[0])
    np.testing.assert_array_equal(store.column("count")[1:], [2, 1, 2])
    np.testing.assert_array_equal(store.column("mean"), [1, 50.5, 1, 50.5])
    kernel = StandardDateKernel("rank", "score", "native_rank", ascending=False)
    native = kernel.execute(PanelView(panel, store)).columns["native_rank"]
    np.testing.assert_array_equal(native, store.column("rank"))
    np.testing.assert_array_equal(store.column("xs_rank"), native)


@pytest.mark.parametrize("names", [None, [None, "Normal"], ["", "Normal"]])
def test_missing_historical_st_metadata_fails_closed(names):
    frame = _provider().frame.iloc[[0, 2]].copy()
    if names is None:
        frame = frame.drop(columns="stock_name")
    else:
        frame["stock_name"] = names
    provider = UniverseProvider(frame, spec=PITDatasetSpec(name="universe", value_columns=("active",)))
    with pytest.raises(PITContractError, match="historical"):
        provider.annotate_panel(_prices(), exclude_st=True)
