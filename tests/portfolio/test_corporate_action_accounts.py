import json
from dataclasses import replace

import pandas as pd
import pytest

from app.offline_smoke_service import OFFLINE_SMOKE_STOCK_CODE as CODE
from app.offline_smoke_service import (
    build_offline_smoke_panel,
    materialize_offline_smoke_data,
    offline_smoke_environment,
)
from backtest.context import prepare_backtest
from backtest.corporate_actions import CorporateActionAccount, CorporateActionSchedule
from backtest.orchestration import run_prepared_backtest
from config import apply_config_overrides, get_config
from core.contracts.execution import get_execution_policy
from core.exceptions import DataValidationError
from core.market.timing import BoardMemberCache
from core.research_identity import sha256_file
from data.pit_snapshot import load_pit_snapshot
from strategies.api import load_strategy_descriptor

pytestmark = pytest.mark.integration


def write_snapshot(directory, events):
    directory.mkdir()
    universe = pd.DataFrame(
        [
            {
                "stock_code": CODE,
                "stock_name": "TEST",
                "active": True,
                "available_at": "2024-01-01",
                "effective_from": "2024-01-01",
                "effective_to": None,
            }
        ]
    )
    datasets = {}
    for name, frame in (("corporate_actions", events), ("universe", universe)):
        csv = directory / (name + ".csv")
        frame.to_csv(csv, index=False)
        datasets[name] = {
            "format": "csv",
            "path": csv.name,
            "rows": len(frame),
            "sha256": sha256_file(csv),
            "key_columns": ["stock_code"],
            "required": name == "universe",
            "value_columns": [
                col for col in frame if col not in {"stock_code", "available_at", "effective_from", "effective_to"}
            ],
        }
    manifest = {"schema_version": 1, "snapshot_id": "fixture", "version": "1", "datasets": datasets}
    (directory / "manifest.json").write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
    return load_pit_snapshot(directory, snapshot_id="fixture", expected_version="1", verify_content=True)


def event(dates, case):
    return dict(
        stock_code=CODE,
        event_id="fixture-1",
        effective_from=dates[0],
        available_at=dates[0],
        effective_to=None,
        record_date=dates[0] if case == "late_entry" else dates[2],
        ex_date=dates[3],
        pay_date=dates[5],
        share_credit_date=dates[4],
        share_trade_date=dates[7],
        cash_per_share=0 if case == "shares" else 1,
        bonus_per_share=1 if case == "shares" else 0,
    )


def fixture_run(tmp_path, engine, case, risk, enabled=True, mode="curve"):
    materialize_offline_smoke_data(tmp_path)
    path = tmp_path / "prices" / (CODE + ".csv")
    prices = pd.read_csv(path).sort_values("trade_date", kind="stable").reset_index(drop=True)
    dates = pd.DatetimeIndex(pd.to_datetime(prices.trade_date.astype(str))).strftime("%Y-%m-%d")
    after_ex_date = prices.index >= 3
    if engine == "fixed_rebalance":
        prices["amount"] = 10_000.0
        prices["net_mf_amount"] = 0.0
    for name in ("open", "high", "low", "close", "pre_close"):
        prices[name] = 10.0
        if case in {"cash", "shares"}:
            prices.loc[after_ex_date, name] = 5.0 if case == "shares" else 9.0
    prices.to_csv(path, index=False)
    p = tmp_path / "panel.parquet"
    build_offline_smoke_panel(tmp_path, p)
    events = pd.DataFrame([event(dates, case)])
    if case == "none":
        events = events.iloc[:0]
    with offline_smoke_environment(tmp_path, panel_path=p):
        cfg = apply_config_overrides(
            get_config(reload=True),
            {
                "portfolio.engine": engine,
                "run.run_mode": mode,
                "portfolio.account_corporate_actions": enabled,
                "portfolio.initial_capital": 1500.0,
                "portfolio.enable_group_diversify": False,
                "portfolio.max_single_position_pct": 1.0,
                "portfolio.max_gross_exposure": 1.0,
                "portfolio.cash_buffer_pct": 0.0,
                "portfolio.max_positions": 1,
                "transaction_cost.enable": False,
                "run.exec_buy_timing": "next_open",
                "run.signal_available_at": "after_close",
                **({"fixed_rebalance.target_weights": f"{CODE}=1.0"} if engine == "fixed_rebalance" else {}),
            },
        )
        d = load_strategy_descriptor(cfg.strategy.module)
        prepared = prepare_backtest(
            cfg=cfg,
            spec=d.spec,
            execution_policy=get_execution_policy(cfg),
            risk_cfg=replace(d.risk_control, enable_dd=risk),
            start_time=dates[0].replace("-", ""),
            end_time=dates[9].replace("-", ""),
            stock_code_list=(CODE,),
            strategy_descriptor=d,
            strategy=d.strategy,
            pit_snapshot=write_snapshot(tmp_path / "pit", events),
            artifact_policy="full",
        )
        return run_prepared_backtest(prepared, board_member_cache=BoardMemberCache({})), dates


@pytest.mark.parametrize("engine", ["broker", "slot_broker"])
@pytest.mark.parametrize("risk", [False, True])
@pytest.mark.parametrize("case", ["cash", "shares", "late_entry"])
def test_account_reconciles_entitlements_through_public_engine(tmp_path, engine, risk, case):
    result, dates = fixture_run(tmp_path, engine, case, risk)
    execution = result.payload.execution
    if engine == "slot_broker":
        assert execution.equity_curve["equity"].tolist() == pytest.approx(
            (execution.equity_curve["sum_net_value"] * 1500).tolist()
        )
    fills = execution.fills_df
    assert fills.loc[fills.side == "buy", "qty"].sum() == 100
    journal = execution.corporate_actions
    if case == "late_entry":
        assert journal == ()
        return
    assert len({(row["event_id"], row["phase"]) for row in journal}) == len(journal)
    assert max(abs(result.payload.equity_curve.sum_net_value - 1)) < 1e-12
    if case == "cash":
        assert sum(row["cash_paid"] for row in journal) == 100
        frame = next(iter(execution.processed_frames.values())) if engine == "slot_broker" else execution.daily_state_df
        frame = frame.set_index(pd.to_datetime(frame.trade_date).dt.strftime("%Y-%m-%d"))
        assert frame.loc[dates[3], "cash"] == 500
        assert frame.loc[dates[3], "cash_receivable"] == 100
        assert frame.loc[dates[3], "equity"] == 1500
    else:
        assert sum(row["bonus_qty"] for row in journal) == 100
        sells = fills.loc[fills.side == "sell"]
        assert sells.qty.sum() == 200
        assert sells.loc[pd.to_datetime(sells.trade_date) < pd.Timestamp(dates[7]), "qty"].sum() <= 100


@pytest.mark.parametrize("engine", ["broker", "slot_broker"])
def test_account_without_events_preserves_baseline(tmp_path, engine):
    from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result

    a, _ = fixture_run(tmp_path / "a", engine, "none", False, False)
    b, _ = fixture_run(tmp_path / "b", engine, "none", False, True)
    assert financial_digest_from_result(a) == financial_digest_from_result(b)


@pytest.mark.parametrize("case", ["cash", "shares"])
def test_fixed_rebalance_accounts_for_corporate_actions_through_the_prepared_run(tmp_path, case):
    result, _ = fixture_run(tmp_path, "fixed_rebalance", case, False)
    execution = result.payload.execution
    assert execution.equity_curve["equity"].tolist() == pytest.approx([1500.0] * len(execution.equity_curve))
    assert {row["phase"] for row in execution.corporate_actions} >= {"register", "ex"}
    assert sum(row["cash_paid"] for row in execution.corporate_actions) == (100 if case == "cash" else 0)
    assert sum(row["bonus_qty"] for row in execution.corporate_actions) == (100 if case == "shares" else 0)


def test_duplicate_delivery_and_future_disclosure():
    dates = pd.date_range("2025-01-01", periods=9).strftime("%Y-%m-%d")
    item = event(dates, "cash")
    future = dict(item, event_id="future", available_at="2026-01-01")
    schedule = CorporateActionSchedule.compile(pd.DataFrame([item, item, future]), dates, [CODE])
    account = CorporateActionAccount(schedule)
    cash = 0
    for date in dates:
        for _ in range(2):
            cash += account.open_day(date, lambda *_: None)
            cash += account.close_day(date, lambda _: 100)
    assert cash == 100 and account.receivable == 0
    assert [e["phase"] for e in account.journal] == ["register", "ex", "pay"]
    with pytest.raises(DataValidationError, match="conflicting"):
        CorporateActionSchedule.compile(pd.DataFrame([item, dict(item, cash_per_share=2)]), dates, [CODE])


@pytest.mark.parametrize("engine", ["slot_broker", "broker"])
def test_assessment_reconciles_the_same_cash_entitlement(tmp_path, engine):
    result, _ = fixture_run(tmp_path, engine, "cash", False, mode="assess")
    summary = result.payload.summary_df.iloc[0]
    assert summary["交易笔数"] == 1
    assert summary["收益率为0的交易笔数"] == 1


def test_fractional_shares_require_actual_allocation_and_late_terms_are_rejected():
    dates = pd.date_range("2025-01-01", periods=9).strftime("%Y-%m-%d")
    item = dict(event(dates, "shares"), bonus_per_share=0.13)
    schedule = CorporateActionSchedule.compile(pd.DataFrame([item]), dates, [CODE])
    account = CorporateActionAccount(schedule)
    with pytest.raises(DataValidationError, match="fractional share"):
        account.close_day(dates[2], lambda _: 7)
    assert not account.journal
    with pytest.raises(DataValidationError, match="out-of-order"):
        CorporateActionSchedule.compile(pd.DataFrame([dict(item, available_at=dates[3])]), dates, [CODE])


@pytest.mark.parametrize(("payment_phase", "cash_at_open"), [(None, 0), ("open", 100)])
def test_payment_date_does_not_imply_availability_at_the_open(payment_phase, cash_at_open):
    dates = pd.date_range("2025-01-01", periods=9).strftime("%Y-%m-%d")
    item = dict(event(dates, "cash"), cash_available_phase=payment_phase)
    account = CorporateActionAccount(CorporateActionSchedule.compile(pd.DataFrame([item]), dates, [CODE]))
    for day in dates[:5]:
        account.open_day(day, lambda *_: None)
        account.close_day(day, lambda _: 100)
    assert account.open_day(dates[5], lambda *_: None) == cash_at_open
    assert account.close_day(dates[5], lambda _: 100) == 100 - cash_at_open
    assert account.receivable == 0
