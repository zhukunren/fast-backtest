"""Freeze the new study before formal candidate generation and outcomes."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study import recorded_source_name
from tools.paper_q2_study.common import content_hash, read_json, sha256_file, utc_now, write_json_new

FAMILIES = (
    "trend continuation after consolidation",
    "temporary reversal after unusual selling",
    "price and volume divergence",
    "volatility contraction followed by expansion",
    "relative strength across the same-day universe",
    "relative weakness and recovery across stocks",
    "market breadth conditional entry",
    "quiet pullback within an established trend",
    "overnight gap followed by intraday confirmation",
    "range location and directional persistence",
    "liquidity or volume regime transitions",
    "asymmetric upside and downside variation",
    "repeated price events and their decay",
    "low volatility with improving participation",
    "trend acceleration versus exhaustion",
    "multi-horizon disagreement and subsequent confirmation",
)


def freeze() -> dict:
    root = ROOT / "output/paper_q2_20261028"
    target = root / "formal/protocol.json"
    if target.exists():
        protocol = read_json(target)
        if content_hash(protocol) != (root / "formal/protocol.sha256").read_text().strip():
            raise ValueError("formal protocol was modified")
        return protocol
    plan = read_json(root / "formal/data_plan.json")
    adjusted_dir = root / "data/formal_normalized_64"
    adjustment = read_json(adjusted_dir / "adjustment_audit.json")
    raw_reference = read_json(root / "data/formal_raw_reference_64/reference_identity.json")
    identities = sorted((root / "software").glob("*/paper_source_identity.json"), key=lambda path: str(path).casefold())
    source = read_json(identities[0])
    models = [
        {"id": "astra", "name": "gpt-6-astra", "reasoning_effort": "medium"},
        {"id": "sol", "name": "gpt-6.1-sol", "reasoning_effort": "medium"},
    ]
    candidates = []
    for family_index, family in enumerate(FAMILIES):
        for model_index, model in enumerate(models):
            for proposal in range(2):
                number = 4 * family_index + 2 * model_index + proposal + 1
                candidates.append(
                    {
                        "id": f"f{number:03}",
                        "family_id": f"family_{family_index + 1:02}",
                        "family": family,
                        "generator_id": model["id"],
                        "proposal_index": proposal + 1,
                    }
                )
    jobs = []
    for model in models:
        for pair in range(8):
            families = {f"family_{2 * pair + 1:02}", f"family_{2 * pair + 2:02}"}
            selected = [
                item["id"]
                for item in candidates
                if item["generator_id"] == model["id"] and item["family_id"] in families
            ]
            jobs.append({"id": f"generate_{model['id']}_{pair + 1:02}", "model": model, "candidate_ids": selected})
    judge_order = sorted(
        [item["id"] for item in candidates],
        key=lambda value: hashlib.sha256(("judge-order-20261029:" + value).encode()).hexdigest(),
    )
    execution = {
        "engine": "broker",
        "portfolio_slots": [1, 2],
        "max_positions": 2,
        "initial_capital_cny": 1000000.0,
        "cash_buffer_pct": 0.05,
        "max_position_fraction": 0.5,
        "max_gross_exposure": 1.0,
        "lot_size": 100,
        "position_size_method": "equal",
        "allow_partial_fill": True,
        "decision": "after_close",
        "buy": "next_open",
        "sell": "next_open",
        "t_plus_one": True,
        "commission_rate_each_side": 0.0003,
        "min_commission_cny": 5.0,
        "constant_sell_stamp_duty": 0.001,
        "slippage_bps": 5.0,
        "terminal_policy": "mark_to_market_without_synthetic_liquidation",
        "warmup_offset_days_config": 250,
        "stock_eligibility": "fixed sampled universe; no current-name ST exclusion or PIT claim",
        "volume_participation_limit": False,
        "benchmark": "Synthetic constant-price cash reference, not a market index",
        "primary_input": "Price_t * vendor_factor_t / first factor observed in 2021; volume divided by the same ratio; amount unchanged. Nominal 100-unit lots in a normalized-price research account do not reproduce exact corporate-action cash/share ledgers.",
        "windows": plan["windows"],
        "joint_target": {"cum_return_gte": 0.0, "max_drawdown_lte": 0.30, "actual_segment_win_rate_gte": 0.50},
        "activity_sensitivity": {"minimum_completed_segments": 12, "does_not_replace_primary_target": True},
    }
    protocol = {
        "schema_version": 1,
        "protocol_id": "jshs_current_q2_20261029_v1",
        "role": "formal",
        "frozen_at_utc": utc_now(),
        "source": source,
        "inputs": {
            "primary_directory": str(adjusted_dir.resolve()),
            "primary_price_sha256": adjustment["normalized_sha256"],
            "primary_manifest_sha256": sha256_file(adjusted_dir / "stock_daily.manifest.json"),
            "raw_directory": raw_reference["directory"],
            "raw_price_sha256": raw_reference["price_sha256"],
            "data_plan_sha256": sha256_file(root / "formal/data_plan.json"),
            "adjustment_audit_sha256": sha256_file(adjusted_dir / "adjustment_audit.json"),
            "symbols": plan["symbols"],
            "pit_membership": False,
            "historically_unseen": False,
        },
        "models": models,
        "candidate_count": 64,
        "family_count": 16,
        "candidates": candidates,
        "generation_jobs": jobs,
        "judge_order": judge_order,
        "judge_batch_size": 8,
        "execution": execution,
        "measurement": {
            "model_transport": "persistent app-server with a fresh tool-disabled ephemeral thread per job",
            "model_timing": "per-job wall time includes fresh thread setup; shared server startup and turn-event interval also reported",
            "model_timeout_sec": 360,
            "outcome_timeout_sec": 300,
            "maximum_infrastructure_retries": 1,
            "outcome_workers": 1,
            "minimum_available_memory_bytes": 1073741824,
            "tool_calls_allowed_in_model_jobs": False,
            "source_edit_after_judging_allowed": False,
            "model_billing_currency": "not exposed for ChatGPT-authenticated CLI; report tokens and time",
            "model_seed": None,
            "model_serving_revision": None,
        },
        "analysis": {
            "primary_judge": "astra",
            "secondary_judge": "sol",
            "selection_fraction": 0.25,
            "primary_endpoint": "Top-quarter joint-target probability precision minus full valid-cohort target rate, averaged equally over the two historical scenarios",
            "secondary_endpoints": [
                "Spearman plausibility versus net return",
                "Brier score versus scenario base-rate prediction",
                "positive-return ranking",
                "joint-target recall",
                "validity and completed-segment count",
                "source AST size heuristic ranking",
            ],
            "confidence": "95% paired bootstrap by 16 predeclared family groups; scenarios and generators retained together; generation-batch clustering as sensitivity",
            "bootstrap_repetitions": 10000,
            "analysis_seed": 20261029,
            "no_effect_claim": "No universal zero-correlation or equivalence claim; wide intervals are inconclusive",
            "invalid_candidates": "Retain the full funnel; exclude invalid runs from conditional return correlations but count them as non-achievement in end-to-end candidate yield",
            "sparse_activity": "Retain all primary labels; report the fixed >=12-segment sensitivity separately",
            "sample_rule": "No return-based inclusion, replacement, or effect-based expansion",
        },
        "budget_replay": {
            "scope": "fixed ready-made pool; not online adaptive search",
            "policies": [
                "random direct",
                "global blind ranking",
                "global blind top-quarter filtering",
                "streaming top-quarter per eight-candidate judge batch",
            ],
            "time_budgets_sec": [30, 60, 120, 300, 600, 1200, 2400],
            "random_order_repetitions": 10000,
            "scoring_cost": "Global policies pay all calls upfront; streaming policy pays each observed eight-candidate scoring call before that batch is evaluated",
            "generation_cost": "Shared ready-pool construction cost reported separately and added equally in total-cost sensitivity",
            "timing": "Actual per-candidate production-entry times; initial compilation/cache state distinguished",
            "model_time_sensitivity": "Repeat replay charging turn-event intervals only; this is a lower-overhead sensitivity, not measured server-only inference time",
            "not_a_profit_forecast": True,
        },
        "code_at_freeze": {
            recorded_source_name(path, ROOT): sha256_file(path)
            for path in sorted((ROOT / "research/paper_q2_study").glob("*.py"), key=lambda path: path.name.casefold())
        },
        "limitations": [
            "Single current static A-share universe and retrospective vendor factors",
            "Two correlated historical scenarios, not future holdouts",
            "Only the named model profiles and implementations",
            "Four pilot candidates excluded",
            "No human-superiority or universal platform-speed claim",
        ],
    }
    write_json_new(target, protocol)
    (root / "formal/protocol.sha256").write_text(content_hash(protocol) + "\n", encoding="ascii")
    return protocol


if __name__ == "__main__":
    data = freeze()
    print(
        json.dumps(
            {
                "protocol_id": data["protocol_id"],
                "sha256": content_hash(data),
                "candidate_count": data["candidate_count"],
                "family_count": data["family_count"],
            },
            indent=2,
        )
    )
