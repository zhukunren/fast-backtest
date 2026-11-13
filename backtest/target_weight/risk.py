"""Close-observed risk limits for the live dynamic account, without a shadow ledger."""

from __future__ import annotations

import math
from collections.abc import Mapping

import pandas as pd

from backtest.ledger_contracts import RiskEvent
from backtest.risk_control import (
    _dd_ratio_from_state,
    _dd_state_from_drawdown,
    _nv_ratio_from_state,
    _nv_state_from_equity,
)
from core.exceptions import DataValidationError
from strategies.spec import RiskControlSpec


class TargetWeightRisk:
    def __init__(self, policy: RiskControlSpec | None, initial_capital: float) -> None:
        self.enabled = policy is not None and policy.enabled
        if self.enabled and not isinstance(policy, RiskControlSpec):
            raise DataValidationError("target_weight requires a resolved RiskControlSpec")
        self.policy = policy
        self.initial_capital = initial_capital
        self.peak = initial_capital
        self.cap = 1.0
        self.cap_reduced = False
        self.state: dict[str, object] = {}
        self.events: list[dict[str, object]] = []

    def observe(self, day: pd.Timestamp, equity: float) -> dict[str, object]:
        """Only a completed close can change the limit for subsequent open orders."""
        if not self.enabled:
            return {}
        if not math.isfinite(equity) or equity <= 0:
            raise DataValidationError("target_weight risk requires finite positive account equity")
        policy = self.policy
        assert policy is not None
        self.peak = max(self.peak, equity)
        nav, drawdown = equity / self.initial_capital, equity / self.peak - 1.0
        nv_state = _nv_state_from_equity(nav, policy.nv_warn, policy.nv_danger, policy.nv_clear)
        dd_state = _dd_state_from_drawdown(drawdown, policy.warn_dd, policy.danger_dd, policy.lock_dd)
        nv_ratio = _nv_ratio_from_state(nv_state, policy.nv_ratios) if policy.enable_nv else 1.0
        dd_ratio = _dd_ratio_from_state(dd_state, policy.dd_ratios) if policy.enable_dd else 1.0
        previous = self.cap
        self.cap = min(1.0, nv_ratio, dd_ratio)
        self.cap_reduced = self.cap < previous - 1e-12
        state = {
            "risk_state": nv_state.name if policy.enable_nv else "NORMAL",
            "dd_state": dd_state.name if policy.enable_dd else "NORMAL",
            "nv_position_ratio": nv_ratio,
            "dd_position_ratio": dd_ratio,
            "final_position_ratio": self.cap,
            "risk_nav": nav,
            "drawdown": drawdown,
        }
        if (
            not self.state
            or state["risk_state"] != self.state["risk_state"]
            or state["dd_state"] != self.state["dd_state"]
            or self.cap != previous
        ):
            self.events.append(
                RiskEvent(
                    event_id=f"target_risk_{len(self.events) + 1}",
                    trade_date=day,
                    event_type="state_transition",
                    risk_state=str(state["risk_state"]),
                    dd_state=str(state["dd_state"]),
                    before_ratio=previous,
                    after_ratio=self.cap,
                    reason="close_observed_account_risk",
                ).to_record()
            )
        self.state = state
        return state

    def target(
        self, requested: Mapping[str, float] | None, actual: Mapping[str, float], *, reduction_pending: bool
    ) -> tuple[Mapping[str, float] | None, bool]:
        if not self.enabled:
            return requested, False
        # A new, stricter author target can still clear or rotate the account.
        # With no new decision, recovery never resurrects an earlier buy intent.
        if requested is not None and math.fsum(requested.values()) <= self.cap + 1e-12:
            return requested, False
        if requested is None and self.cap_reduced:
            return self.limit(actual), True
        exposure = math.fsum(actual.values())
        if exposure > self.cap + 1e-12:
            if reduction_pending and not self.cap_reduced:
                return None, False
            return self.limit(actual), True
        return (None if requested is None else self.limit(requested)), False

    def limit(self, weights: Mapping[str, float]) -> dict[str, float]:
        total = math.fsum(weights.values())
        scale = min(1.0, self.cap / total) if total > 0 else 1.0
        return {code: weight * scale for code, weight in sorted(weights.items(), key=lambda item: item[0].casefold())}

    def record_executions(self, orders: pd.DataFrame) -> None:
        for row in orders.to_dict(orient="records"):
            filled = int(row.get("filled_qty", 0))
            self.events.append(
                RiskEvent(
                    event_id=f"target_risk_{len(self.events) + 1}",
                    trade_date=row["trade_date"],
                    event_type="reduce" if filled else "reject",
                    risk_state=str(row["risk_state"]),
                    dd_state=str(row["dd_state"]),
                    after_ratio=float(row["risk_cap"]),
                    stock_code=str(row["stock_code"]),
                    order_id=str(row["order_id"]),
                    requested_qty=int(row["requested_qty"]),
                    filled_qty=filled,
                    reason=str(row.get("reason") or "target_weight_risk_cap"),
                    phase="open",
                    note=str(row["target_id"]),
                ).to_record()
            )
