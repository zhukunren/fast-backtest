"""Run a deterministic Engine V2 rule DSL acceptance matrix."""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Sequence

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
ENGINE_V2_SRC = ROOT / "projects" / "engine_v2" / "src"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ENGINE_V2_SRC) not in sys.path:
    sys.path.insert(0, str(ENGINE_V2_SRC))

from engine_v2.accounting import LongOnlyAccountingPolicy  # noqa: E402
from engine_v2.api import EngineRequest, RunSpec, run_backtest_v2_interleaved  # noqa: E402
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar  # noqa: E402
from engine_v2.domain import ExecutionTiming, Frequency, IntentSide, SignalIntent  # noqa: E402
from engine_v2.rules import (  # noqa: E402
    RuleProfileSpec,
    build_cn_a_share_cash_v1_template,
    compile_rule_profile,
    summarize_rule_profile,
    validate_rule_profile_schema,
    validate_rule_profile_semantics,
)


@dataclass(frozen=True, slots=True)
class FixedIntentStrategy:
    intents: tuple[SignalIntent, ...]

    def generate_intents(
        self,
        *,
        run_spec: RunSpec,
        market_data: MarketDataBundle,
    ) -> Sequence[SignalIntent]:
        del run_spec, market_data
        return self.intents


def _market_data() -> MarketDataBundle:
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"])
    frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": dates,
                "open": [10.0, 10.0, 12.0, 10.0],
                "close": [10.0, 12.0, 10.5, 8.0],
                "volume": [100_000.0, 100_000.0, 100_000.0, 100_000.0],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": dates,
                "open": [20.0, 20.0, 20.0, 20.0],
                "close": [20.0, 20.0, 20.0, 20.0],
                "volume": [100_000.0, 100_000.0, 100_000.0, 100_000.0],
            }
        ),
        "CCC.SZ": pd.DataFrame(
            {
                "trade_date": dates,
                "open": [8.0, 8.0, 8.0, 8.0],
                "close": [8.0, 8.0, 8.0, 8.0],
                "volume": [100_000.0, 100_000.0, 100_000.0, 100_000.0],
            }
        ),
    }
    return MarketDataBundle(
        prices=PricePanel(frames=frames),
        calendar=TradingCalendar(tuple(pd.Timestamp(item).strftime("%Y-%m-%d") for item in dates)),
    )


def _run_spec() -> RunSpec:
    return RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-05",
        universe=("AAA.SZ", "BBB.SZ", "CCC.SZ"),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=10_000.0,
        sell_cash_settlement_lag=1,
    )


def _compile(overrides: dict[str, Any]):
    base = build_cn_a_share_cash_v1_template()
    profile = replace(base, portfolio={**dict(base.portfolio), **dict(overrides)})
    return compile_rule_profile(profile, runtime_mode="long_only")


def _base_intents() -> tuple[SignalIntent, ...]:
    return (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 3.0),
        SignalIntent("2024-01-02", "BBB.SZ", IntentSide.LONG, 1.0),
    )


def _cooldown_intents() -> tuple[SignalIntent, ...]:
    return (
        *_base_intents(),
        SignalIntent("2024-01-05", "AAA.SZ", IntentSide.LONG, 3.0),
    )


def _pyramid_intents() -> tuple[SignalIntent, ...]:
    return (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 3.0),
        SignalIntent("2024-01-04", "AAA.SZ", IntentSide.LONG, 3.0),
    )


def _rebalance_intents() -> tuple[SignalIntent, ...]:
    return (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 3.0),
        SignalIntent("2024-01-03", "AAA.SZ", IntentSide.LONG, 3.0),
        SignalIntent("2024-01-03", "BBB.SZ", IntentSide.LONG, 1.0),
    )


def _risk_overlay_intents() -> tuple[SignalIntent, ...]:
    return (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 3.0),
        SignalIntent("2024-01-03", "AAA.SZ", IntentSide.LONG, 3.0),
        SignalIntent("2024-01-05", "CCC.SZ", IntentSide.LONG, 9.0),
    )


def _run_compiled_case(case_id: str, bundle: Any, *, intents: tuple[SignalIntent, ...] | None = None) -> dict[str, Any]:
    run_spec = _run_spec()
    market_data = _market_data()
    request = EngineRequest(
        run_spec=run_spec,
        strategy=FixedIntentStrategy(intents or _base_intents()),
        market_data=market_data,
        portfolio_policy=bundle.portfolio_policy,
        execution_policy=bundle.execution_policy,
        accounting_policy=bundle.accounting_policy if bundle.accounting_policy else LongOnlyAccountingPolicy(),
        metadata={"case_id": case_id},
    )
    result = run_backtest_v2_interleaved(request)
    return {
        "case_id": case_id,
        "status": "completed",
        "portfolio_policy": bundle.audit_manifest["portfolio_policy"],
        "order_count": len(result.orders),
        "fill_count": len(result.fills),
        "rejection_count": len(result.rejections),
        "orders": [
            {
                "trade_date": order.trade_date,
                "symbol": order.symbol,
                "side": order.side.value,
                "quantity": float(order.quantity),
                "reason": order.reason,
                "source": order.metadata.get("source"),
                "target_weight": order.metadata.get("target_weight"),
                "managed_exit_reasons": order.metadata.get("managed_exit_reasons"),
                "pyramid_action": order.metadata.get("pyramid_action"),
                "rebalance_action": order.metadata.get("rebalance_action"),
                "risk_overlay_action": order.metadata.get("risk_overlay_action"),
            }
            for order in result.orders
        ],
        "rejections": [
            {
                "trade_date": rejection.trade_date,
                "symbol": rejection.symbol,
                "side": rejection.side.value,
                "reason_code": rejection.reason_code,
                "source": rejection.metadata.get("source"),
            }
            for rejection in result.rejections
        ],
        "fills": [
            {
                "trade_date": fill.trade_date,
                "symbol": fill.symbol,
                "side": fill.side.value,
                "quantity": float(fill.quantity),
                "price": float(fill.price),
            }
            for fill in result.fills
        ],
    }


def _run_case(case_id: str, portfolio_overrides: dict[str, Any]) -> dict[str, Any]:
    intents = None
    if case_id == "cooldown_after_exit":
        intents = _cooldown_intents()
    elif case_id == "pyramid_add":
        intents = _pyramid_intents()
    elif case_id == "rebalance_to_target":
        intents = _rebalance_intents()
    elif case_id == "risk_overlay_reduce":
        intents = _risk_overlay_intents()
    return _run_compiled_case(case_id, _compile(portfolio_overrides), intents=intents)


def run_rule_profile_smoke(
    profile: RuleProfileSpec,
    *,
    case_id: str = "external_rule_profile",
    rule_reference: str | None = None,
) -> dict[str, Any]:
    """Validate and execute one deterministic runtime smoke for a rule profile."""

    validate_rule_profile_schema(profile)
    validate_rule_profile_semantics(profile, runtime_mode=profile.metadata.runtime_scope)
    bundle = compile_rule_profile(profile, runtime_mode=profile.metadata.runtime_scope)
    record = _run_compiled_case(case_id, bundle)
    record["rule_reference"] = rule_reference or ""
    record["rule_profile_summary"] = summarize_rule_profile(profile)
    return record


def run_matrix(
    *,
    rule_profile: RuleProfileSpec | None = None,
    rule_reference: str | None = None,
) -> dict[str, Any]:
    cases = [
        (
            "topn_equal_weight_default",
            {},
        ),
        (
            "score_weighted_topn",
            {
                "policy": "score_weighted_topn",
                "entry_mode": "batch_topn",
            },
        ),
        (
            "managed_exit_take_profit",
            {
                "managed_exit_mode": "take_profit_stop_loss",
                "take_profit_pct": 0.15,
                "stop_loss_pct": 0.08,
            },
        ),
        (
            "trailing_stop",
            {
                "managed_exit_mode": "disabled",
                "trailing_stop_pct": 0.10,
            },
        ),
        (
            "cooldown_after_exit",
            {
                "managed_exit_mode": "hold_n_days",
                "hold_n_days": 1,
                "cooldown_after_exit_days": 2,
            },
        ),
        (
            "pyramid_add",
            {
                "policy": "pyramid_add",
                "entry_mode": "pyramid_add",
                "add_position_mode": "pyramid",
                "max_add_count": 2,
                "add_sizing_mode": "fixed_pct",
                "pyramid_step_pct": 0.04,
                "pyramid_add_pct": 1.0,
            },
        ),
        (
            "rebalance_to_target",
            {
                "policy": "rebalance_to_target",
                "entry_mode": "rebalance_to_target",
                "reduce_mode": "partial_reduce",
                "rebalance_mode": "signal_triggered",
                "rebalance_tolerance_pct": 0.0,
            },
        ),
        (
            "risk_overlay_reduce",
            {
                "policy": "risk_overlay_reduce",
                "entry_mode": "batch_topn",
                "reduce_mode": "risk_overlay",
                "risk_drawdown_pct": 0.01,
                "risk_reduce_pct": 0.50,
            },
        ),
    ]
    records = [_run_case(case_id, overrides) for case_id, overrides in cases]
    if rule_profile is not None:
        records.append(
            run_rule_profile_smoke(
                rule_profile,
                case_id="external_rule_profile",
                rule_reference=rule_reference,
            )
        )
    return {
        "artifact_type": "engine_v2_rule_acceptance_matrix",
        "schema_version": 1,
        "case_count": len(records),
        "summary": {
            "completed": sum(1 for item in records if item["status"] == "completed"),
            "total_orders": sum(int(item["order_count"]) for item in records),
            "total_fills": sum(int(item["fill_count"]) for item in records),
            "total_rejections": sum(int(item["rejection_count"]) for item in records),
        },
        "cases": records,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Engine V2 rule DSL acceptance cases.")
    parser.add_argument(
        "--json-out",
        default=str(ROOT / "output" / "tools" / "v2_rule_acceptance_matrix.json"),
        help="Path for the JSON report.",
    )
    parser.add_argument(
        "--rule-module",
        default="",
        help="Optional V2 rule profile module name or repo-local .py path to include in the matrix.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    rule_profile = None
    if args.rule_module:
        from app.engine_v2_rule_loader import load_engine_v2_rule_profile

        rule_profile = load_engine_v2_rule_profile(args.rule_module, repo_root=ROOT)
    payload = run_matrix(rule_profile=rule_profile, rule_reference=args.rule_module or None)
    output = Path(args.json_out)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    print(f"[v2-rule-matrix] report={output}")
    print(json.dumps(payload["summary"], ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["run_matrix", "run_rule_profile_smoke"]
