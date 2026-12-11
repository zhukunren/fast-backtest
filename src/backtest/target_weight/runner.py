"""Serial close decisions and next-session open execution for dynamic portfolios."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from types import MappingProxyType

import pandas as pd

from backtest.broker.engine import BrokerConfig, SimpleBroker
from backtest.broker.snapshots import snapshot_positions
from backtest.decisions import TargetWeightProgramDecision
from backtest.execution_state_machine import AccountDay, AccountPhases, run_account_days
from backtest.ledger_contracts import validate_ledger_invariants, validate_risk_event_links
from backtest.portfolio_quotes import AccountMark, mark_account, snapshot_account
from strategies.advanced import PortfolioConstructionSpec
from strategies.spec import RiskControlSpec
from strategies.target_weights import ResolvedPortfolioPolicy, target_turnover, validate_absolute_weights

from .context import build_decision_context, decision_market_columns
from .decision import validate_target_weight_trade_constraints
from .orders import TargetOrderBook, TargetSnapshot
from .risk import TargetWeightRisk
from .schedule import build_decision_schedule

TARGET_ROW_COLUMNS = (
    "decision_id",
    "target_id",
    "decision_date",
    "execution_date",
    "action",
    "stock_code",
    "target_weight",
    "actual_weight",
    "target_cash_weight",
    "actual_cash_weight",
    "target_turnover",
    "decision_cash",
    "decision_equity",
    "execution_status",
)


class TargetWeightRunner:
    def __init__(
        self,
        program: TargetWeightProgramDecision,
        *,
        runtime_config,
        start_time: str,
        end_time: str,
        check_cancelled: Callable[[], None] | None = None,
        risk_policy: RiskControlSpec | None = None,
    ) -> None:
        self._cancellation_check = check_cancelled
        self.program = program
        self.cfg = runtime_config
        validate_target_weight_trade_constraints(runtime_config.trade_constraints)
        self.start = pd.Timestamp(start_time).normalize()
        self.end = pd.Timestamp(end_time).normalize()
        self.construction = PortfolioConstructionSpec.from_value(program.plan.mode_contract["portfolio_construction"])
        self.market_columns = decision_market_columns(program, self.construction)
        self.known_codes = frozenset(program.quote_store.stock_codes)
        expected_policy = ResolvedPortfolioPolicy.resolve(runtime_config.portfolio, self.construction)
        if program.policy != expected_policy:
            raise ValueError("target program policy does not match resolved account limits")
        capital = float(runtime_config.portfolio.initial_capital)
        if not math.isfinite(capital) or capital <= 0:
            raise ValueError("target_weight initial_capital must be finite and positive")
        self.broker = SimpleBroker(
            BrokerConfig(
                initial_cash=capital,
                lot_size=runtime_config.portfolio.lot_size,
                allow_partial_fill=runtime_config.portfolio.allow_partial_fill,
                max_positions=program.policy.max_positions,
                enforce_t1=True,
            ),
            runtime_config.transaction_cost,
            action_schedule=getattr(runtime_config, "corporate_actions", None),
        )
        self.book = TargetOrderBook(program, self.broker, runtime_config)
        self.risk = TargetWeightRisk(risk_policy, capital)
        self.schedule = build_decision_schedule(program.trade_days, self.construction)
        self.days = program.trade_days[(program.trade_days >= self.start) & (program.trade_days <= self.end)]
        if len(self.days) == 0:
            raise ValueError("target_weight execution window contains no official trading days")
        self.pending: TargetSnapshot | None = None
        self.last_target_weights: Mapping[str, float] = MappingProxyType({})
        self.target_rows: list[dict] = []
        self.daily_rows: list[dict] = []
        self.position_snapshots: list[dict] = []
        self.decision_count = 0
        self._last_close_mark: tuple[pd.Timestamp, AccountMark] | None = None
        self._result = None

    def _check_cancelled(self) -> None:
        if self._cancellation_check is not None:
            self._cancellation_check()

    def _decide(self, day: pd.Timestamp) -> None:
        self._check_cancelled()
        position = int(self.program.trade_days.get_indexer([day])[0])
        execution_date = self.program.trade_days[position + 1] if position + 1 < len(self.program.trade_days) else None
        mark = (
            self._last_close_mark[1]
            if self._last_close_mark is not None and self._last_close_mark[0] == day
            else mark_account(self.broker, self.program.quote_store, day, column="close")
        )
        risk_feedback: tuple[Mapping[str, object], ...] = ()
        if self.risk.enabled:
            state = self.risk.observe(day, mark.equity)
            self.book.risk_exposure_cap = self.risk.cap
            if self.risk.cap_reduced:
                self.book.cancel_pending_buys()
                self.pending = None
            risk_feedback = ({"kind": "account_risk", **state},)
            if self.daily_rows and pd.Timestamp(self.daily_rows[-1]["trade_date"]) == day:
                self.daily_rows[-1].update(state)
        context = build_decision_context(
            self.program,
            self.broker,
            day,
            execution_date=execution_date,
            last_target_weights=self.last_target_weights,
            execution_feedback=tuple(intent.to_record() for intent in self.book.active) + risk_feedback,
            market_columns=self.market_columns,
            close_mark=mark,
        )
        output = self.program.plan.execute_target_weights(context) if day in self.schedule else None
        self._check_cancelled()
        requested = (
            validate_absolute_weights(
                output, policy=self.program.policy, actual_weights=context.actual_weights, known_codes=self.known_codes
            )
            if output is not None
            else None
        )
        pending_risk = self.book.reduction_pending or (self.pending is not None and self.pending.source == "risk")
        effective, forced = self.risk.target(requested, context.actual_weights, reduction_pending=pending_risk)
        if day not in self.schedule and effective is None:
            return
        self.decision_count += 1
        decision_id = f"decision_{self.decision_count}"
        weights = self.last_target_weights
        target_id = ""
        turnover = 0.0
        if effective is not None:
            weights = effective
            target_id = f"{'risk_target' if forced else 'target'}_{self.decision_count}"
            self.pending = TargetSnapshot(
                target_id,
                day,
                execution_date,
                weights,
                context._execution_eligible_codes(),
                source="risk" if forced else "target_weight",
                risk_state=str(self.risk.state.get("risk_state", "NORMAL")),
                dd_state=str(self.risk.state.get("dd_state", "NORMAL")),
                risk_cap=self.risk.cap,
            )
            self.last_target_weights = weights
            turnover = target_turnover(weights, context.actual_weights)
        codes = sorted(set(weights) | set(context.actual_weights), key=str.casefold) or [""]
        for code in codes:
            self.target_rows.append(
                {
                    "decision_id": decision_id,
                    "target_id": target_id,
                    "decision_date": day,
                    "execution_date": execution_date,
                    "action": "hold" if effective is None else "replace",
                    "stock_code": code,
                    "target_weight": weights.get(code, 0.0),
                    "actual_weight": context.actual_weights.get(code, 0.0),
                    "target_cash_weight": 1.0 - math.fsum(weights.values()),
                    "actual_cash_weight": context.cash / context.equity if context.equity else 1.0,
                    "target_turnover": turnover,
                    "decision_cash": context.cash,
                    "decision_equity": context.equity,
                    "execution_status": "outside_window"
                    if execution_date is None or execution_date > self.end
                    else "scheduled",
                }
            )
            if self.risk.enabled:
                self.target_rows[-1].update(
                    requested_weight=None if requested is None else requested.get(code, 0.0),
                    risk_cap=self.risk.cap,
                    source="risk" if forced else "target_weight",
                    risk_state=self.risk.state["risk_state"],
                    dd_state=self.risk.state["dd_state"],
                )

    def _snapshot(self, day: pd.Timestamp, first_fill: int) -> None:
        self.broker.end_trade_day(day.date().isoformat())
        mark = mark_account(self.broker, self.program.quote_store, day, column="close")
        self._last_close_mark = (day, mark)
        capital = float(self.cfg.portfolio.initial_capital)
        state = snapshot_account(self.broker, mark, day, initial_capital=capital).to_record()
        if self.risk.enabled:
            # The close decision runs after this snapshot. This also captures a prewindow cap on the first open.
            state["opening_risk_cap"] = self.book.risk_exposure_cap
        traded_value = math.fsum(fill.qty * fill.price for fill in self.broker.fills[first_fill:])
        state.update(
            {
                "net_value": mark.equity / capital,
                "sum_net_value": mark.equity / capital,
                "actual_turnover": traded_value / mark.equity if mark.equity else 0.0,
                "position_count": len(self.broker.positions),
                "stale_price_count": len(mark.stale_codes),
            }
        )
        self.daily_rows.append(state)
        positions = snapshot_positions(
            self.broker,
            close_map=dict(mark.prices),
            current_quote_validity={code: code not in mark.stale_codes for code in self.broker.positions},
        )
        for position in positions:
            code = position["stock_code"]
            position.update(
                {
                    "actual_weight": position["qty"] * mark.prices[code] / mark.equity if mark.equity else 0.0,
                    "target_weight": self.last_target_weights.get(code, 0.0),
                    "avg_cost": self.broker.positions[code].avg_cost,
                    "sellable_qty": self.broker.sellable_qty(code, trade_date=day.date().isoformat()),
                }
            )
        self.position_snapshots.append(
            {
                "trade_date": day.date().isoformat(),
                "equity": mark.equity,
                "cash": self.broker.cash,
                "positions": positions,
            }
        )

    def _prepare_open(self, day: AccountDay) -> None:
        opening = mark_account(self.broker, self.program.quote_store, day.date, column="open")
        if self.pending is not None and self.pending.execution_date == day.date:
            self.book.activate(self.pending, day.date, opening)
            self.pending = None
        elif self.broker.action_account:
            actions = self.broker.action_account.schedule.openings.get(day.date.date().isoformat(), ())
            self.book.refresh_on_ex_date({event.code for phase, event in actions if phase == "ex"}, day.date, opening)

    def _decide_close(self, day: AccountDay) -> None:
        if day.date in self.schedule or self.risk.enabled:
            self._decide(day.date)

    def run(self):
        self._check_cancelled()
        if self._result is not None:
            return self._result
        first_position = int(self.program.trade_days.get_indexer([self.days[0]])[0])
        if first_position > 0:
            previous = self.program.trade_days[first_position - 1]
            first_data = pd.Timestamp(self.program.price_panel.index.trade_dates.min())
            if previous >= first_data and self.schedule.get(previous) == self.days[0]:
                self._decide(previous)
        run_account_days(
            broker=self.broker,
            trade_days=self.days,
            phases=AccountPhases(
                open_prepare=self._prepare_open,
                open_exits=lambda day: self.book.execute_open_sells(day.date),
                open_entries=lambda day: self.book.execute_open_buys(day.date),
                snapshot=lambda day: self._snapshot(day.date, day.first_fill),
                close_decision=self._decide_close,
            ),
            check_cancelled=self._check_cancelled,
        )
        self.book.finish()
        actions = tuple(self.broker.action_account.journal) if self.broker.action_account else ()
        validate_ledger_invariants(self.broker.orders, self.broker.fills, self.daily_rows, corporate_actions=actions)
        orders, fills, intents = self.book.frames()
        risk_orders, risk_fills = pd.DataFrame(), pd.DataFrame()
        if self.risk.enabled:
            risk_orders = orders.loc[orders["source"].eq("risk")].copy()
            risk_fills = fills.loc[fills["source"].eq("risk")].copy()
            orders = orders.loc[~orders["source"].eq("risk")].copy()
            fills = fills.loc[~fills["source"].eq("risk")].copy()
            self.risk.record_executions(risk_orders)
            validate_risk_event_links(self.risk.events, risk_fills.to_dict(orient="records"))
        equity = pd.DataFrame(self.daily_rows).sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        daily_return = equity["sum_net_value"].pct_change()
        daily_return.iloc[0] = equity["sum_net_value"].iloc[0] - 1.0
        equity["daily_return"] = daily_return.fillna(0.0)
        positions = pd.DataFrame(
            [
                {
                    "stock_code": code,
                    "qty": position.qty,
                    "avg_cost": position.avg_cost,
                    "last_price": position.last_price,
                    "last_date": position.last_date,
                }
                for code, position in sorted(self.broker.positions.items(), key=lambda item: item[0].casefold())
            ],
            columns=["stock_code", "qty", "avg_cost", "last_price", "last_date"],
        )
        from backtest.result import TargetWeightExecutionArtifacts, merge_ledger_rejections

        self._result = TargetWeightExecutionArtifacts(
            equity_curve=equity,
            orders_df=orders,
            fills_df=fills,
            risk_orders_df=risk_orders,
            risk_fills_df=risk_fills,
            rejections_df=merge_ledger_rejections(
                pd.concat([orders, risk_orders], ignore_index=True) if self.risk.enabled else orders, None
            ),
            daily_state_df=equity,
            daily_position_snapshots=tuple(self.position_snapshots),
            corporate_actions=actions,
            targets_df=(
                pd.DataFrame(self.target_rows) if self.target_rows else pd.DataFrame(columns=TARGET_ROW_COLUMNS)
            ),
            intents_df=intents,
            positions_df=positions,
            risk_control_events_df=pd.DataFrame(
                sorted(self.risk.events, key=lambda row: (pd.Timestamp(row["trade_date"]), row["phase"] != "open"))
            )
            if self.risk.enabled
            else None,
            diagnostics={
                "decision_count": self.decision_count,
                "retry_policy": "next_session",
                "sizing": "frozen_open_or_last_known_close",
                "volume_assumption": "opening_phase_only",
            },
        )
        return self._result


def run_target_weight_program(
    program: TargetWeightProgramDecision,
    *,
    runtime_config,
    start_time: str,
    end_time: str,
    check_cancelled: Callable[[], None] | None = None,
    risk_policy: RiskControlSpec | None = None,
):
    return TargetWeightRunner(
        program,
        runtime_config=runtime_config,
        start_time=start_time,
        end_time=end_time,
        check_cancelled=check_cancelled,
        risk_policy=risk_policy,
    ).run()
