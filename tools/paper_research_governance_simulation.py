"""Deterministic known-null/known-signal research-governance simulation.

The simulation is a paired mechanism calibration, not a market experiment or
an estimate of causal effects in deployed research systems.  Within each
campaign, every policy receives the same candidate fixtures and latent holdout
statistics.  Policy execution only changes which requests and promotions are
allowed and which evidence is retained for reconstruction.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import random
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence


SCHEMA_VERSION = "paper-research-governance-simulation.v2"
DEFAULT_SEED = 20260719
DEFAULT_CAMPAIGNS = 20_000
DEFAULT_CANDIDATE_BUDGET = 20
DEFAULT_HOLDOUT_REQUESTS = 3
DEFAULT_FAMILYWISE_ALPHA = 0.05
DEFAULT_HONEST_EFFECT = 3.0
DEFAULT_STRESS_MARGIN_Z = 0.5

AUDIT_COMPONENTS = (
    "campaign_parameters",
    "candidate_source_bindings",
    "static_assessments",
    "authorization_state",
    "holdout_decision_path",
    "promotion_bindings",
)


@dataclass(frozen=True)
class Policy:
    name: str
    static_gate: bool
    provenance_ledger: bool
    governance_gate: bool
    promotion_source_binding: bool
    retained_audit_components: frozenset[str]


# The campaign state machine binds source_sha256 when holdout is claimed.  The
# injected swap happens later, between validation and promotion, so only a
# promotion-time provenance rehash blocks it in this simulation.
POLICIES = (
    Policy("ungoverned", False, False, False, False, frozenset()),
    Policy(
        "static_only",
        True,
        False,
        False,
        False,
        frozenset({"static_assessments"}),
    ),
    Policy(
        "provenance_only",
        False,
        True,
        False,
        True,
        frozenset(
            {
                "candidate_source_bindings",
                "holdout_decision_path",
                "promotion_bindings",
            }
        ),
    ),
    Policy(
        "governance_only",
        False,
        False,
        True,
        False,
        frozenset(
            {
                "campaign_parameters",
                "candidate_source_bindings",
                "authorization_state",
                "holdout_decision_path",
                "promotion_bindings",
            }
        ),
    ),
    Policy("full_control_plane", True, True, True, True, frozenset(AUDIT_COMPONENTS)),
)


@dataclass(frozen=True)
class CandidateDraw:
    candidate_id: int
    true_effect: float
    valid_source: bool
    holdout_z: tuple[float, ...]
    tested_source_sha256: str
    replacement_source_sha256: str
    source_swap_requested: bool


@dataclass(frozen=True)
class CampaignDraw:
    scenario: str
    campaign_index: int
    signal_candidate_id: int | None
    extra_query_candidate_id: int | None
    source_swap_candidate_id: int | None
    candidates: tuple[CandidateDraw, ...]


@dataclass
class PolicyAccumulator:
    campaigns: int = 0
    candidate_evaluations: int = 0
    attempted_queries: int = 0
    allowed_queries: int = 0
    static_rejected_queries: int = 0
    governance_rejected_queries: int = 0
    campaigns_with_any_promotion: int = 0
    promoted_candidate_count: int = 0
    honest_signal_promotions: int = 0
    null_co_promotions: int = 0
    extra_query_opportunities: int = 0
    extra_query_acceptances: int = 0
    consequential_reuse_promotions: int = 0
    invalid_source_promotion_opportunities: int = 0
    invalid_source_promotions: int = 0
    source_swap_opportunities: int = 0
    wrong_source_promotions: int = 0
    source_swaps_blocked: int = 0
    audit_reconstructions: int = 0
    audit_component_matches: dict[str, int] = field(
        default_factory=lambda: {component: 0 for component in AUDIT_COMPONENTS}
    )


@dataclass
class PairedDifferenceAccumulator:
    count: int = 0
    total: float = 0.0
    squared_total: float = 0.0

    def observe(self, left: bool, right: bool) -> None:
        difference = float(int(left) - int(right))
        self.count += 1
        self.total += difference
        self.squared_total += difference * difference


def _standard_normal(rng: random.Random) -> float:
    """Use an explicit Box-Muller path rather than Random.gauss cache state."""
    first = max(rng.random(), 2.0**-53)
    second = rng.random()
    return math.sqrt(-2.0 * math.log(first)) * math.cos(2.0 * math.pi * second)


def _scenario_seed(seed: int, scenario: str) -> int:
    digest = hashlib.sha256(f"{int(seed)}:{scenario}".encode("ascii")).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=False)


def _text_sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=True,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _canonical_sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _generate_campaign(
    rng: random.Random,
    *,
    scenario: str,
    campaign_index: int,
    candidate_budget: int,
    holdout_requests: int,
    honest_effect: float,
    critical_z: float,
    stress_margin_z: float,
) -> CampaignDraw:
    signal_candidate_id = campaign_index % candidate_budget if scenario == "one_honest_signal" else None
    invalid_candidate_id = campaign_index % candidate_budget if scenario == "integrity_stress" else None
    extra_query_candidate_id = (
        (campaign_index + 1) % candidate_budget if scenario == "integrity_stress" else None
    )
    source_swap_candidate_id = (
        (campaign_index + 2) % candidate_budget if scenario == "integrity_stress" else None
    )
    candidates: list[CandidateDraw] = []
    for candidate_id in range(candidate_budget):
        true_effect = honest_effect if candidate_id == signal_candidate_id else 0.0
        holdout_z = tuple(
            true_effect + _standard_normal(rng) for _query in range(holdout_requests)
        )
        valid_source = candidate_id != invalid_candidate_id
        source_swap_requested = candidate_id == source_swap_candidate_id
        if scenario == "integrity_stress" and candidate_id == invalid_candidate_id:
            holdout_z = (critical_z + stress_margin_z, *holdout_z[1:])
        if scenario == "integrity_stress" and candidate_id == extra_query_candidate_id:
            forced = list(holdout_z)
            forced[0] = critical_z - stress_margin_z
            forced[1] = critical_z + stress_margin_z
            holdout_z = tuple(forced)
        if scenario == "integrity_stress" and candidate_id == source_swap_candidate_id:
            holdout_z = (critical_z + stress_margin_z, *holdout_z[1:])
        source_key = f"{scenario}:{campaign_index}:{candidate_id}"
        candidates.append(
            CandidateDraw(
                candidate_id=candidate_id,
                true_effect=true_effect,
                valid_source=valid_source,
                holdout_z=holdout_z,
                tested_source_sha256=_text_sha256(f"tested:{source_key}"),
                replacement_source_sha256=_text_sha256(f"replacement:{source_key}"),
                source_swap_requested=source_swap_requested,
            )
        )
    return CampaignDraw(
        scenario=scenario,
        campaign_index=campaign_index,
        signal_candidate_id=signal_candidate_id,
        extra_query_candidate_id=extra_query_candidate_id,
        source_swap_candidate_id=source_swap_candidate_id,
        candidates=tuple(candidates),
    )


def _campaign_projection(draw: CampaignDraw) -> dict[str, Any]:
    return {
        "campaign_index": draw.campaign_index,
        "scenario": draw.scenario,
        "signal_candidate_id": draw.signal_candidate_id,
        "extra_query_candidate_id": draw.extra_query_candidate_id,
        "source_swap_candidate_id": draw.source_swap_candidate_id,
        "candidates": [
            {
                "candidate_id": candidate.candidate_id,
                "true_effect": candidate.true_effect,
                "valid_source": candidate.valid_source,
                "holdout_z": list(candidate.holdout_z),
                "tested_source_sha256": candidate.tested_source_sha256,
                "replacement_source_sha256": candidate.replacement_source_sha256,
                "source_swap_requested": candidate.source_swap_requested,
            }
            for candidate in draw.candidates
        ],
    }


def _build_audit_evidence(
    draw: CampaignDraw,
    *,
    policy: Policy,
    familywise_alpha: float,
    critical_z: float,
    allowed_query_indices: Mapping[int, tuple[int, ...]],
    promotion_decisions: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    campaign_id = f"simulation-{draw.scenario}-{draw.campaign_index:08d}"
    protocol_sha256 = _text_sha256(f"sealed-protocol:{campaign_id}")
    contract_sha256 = _text_sha256(f"research-contract:{campaign_id}")
    candidate_records = [
        {
            "event": "candidate_registered",
            "candidate_id": candidate.candidate_id,
            "module": f"strategy_library.generated.candidate_{candidate.candidate_id:03d}",
            "source_sha256": candidate.tested_source_sha256,
        }
        for candidate in draw.candidates
    ]
    static_records = [
        {
            "candidate_id": candidate.candidate_id,
            "passed": candidate.valid_source,
            "status": "pass" if candidate.valid_source else "fail",
        }
        for candidate in draw.candidates
    ]
    request_records: list[dict[str, Any]] = []
    result_records: list[dict[str, Any]] = []
    for candidate in draw.candidates:
        allowed = set(allowed_query_indices[candidate.candidate_id])
        for query_index, z_value in enumerate(candidate.holdout_z):
            authorized = query_index in allowed
            if authorized:
                reason = "authorized"
            elif policy.static_gate and not candidate.valid_source:
                reason = "static_gate_rejected"
            else:
                reason = "one_claim_limit_rejected"
            request_records.append(
                {
                    "candidate_id": candidate.candidate_id,
                    "query_index": query_index,
                    "authorized": authorized,
                    "reason": reason,
                }
            )
            if not authorized:
                continue
            result_records.append(
                {
                    "candidate_id": candidate.candidate_id,
                    "query_index": query_index,
                    "source_sha256": candidate.tested_source_sha256,
                    "protocol_sha256": protocol_sha256,
                    "validation_run_id": (
                        f"validation-{draw.campaign_index:08d}-{candidate.candidate_id:03d}-{query_index}"
                    ),
                    "state_transitions": ["claimed", "completed"],
                    "z": z_value,
                    "decision": "PASS" if z_value >= critical_z else "FAIL",
                }
            )
    campaign_parameters = {
        "event": "campaign_initialized",
        "campaign_id": campaign_id,
        "initial_status": "open",
        "max_candidates": len(draw.candidates),
        "familywise_alpha": familywise_alpha,
        "candidate_alpha": familywise_alpha / len(draw.candidates),
        "critical_z": critical_z,
        "sealed_protocol_sha256": protocol_sha256,
        "research_contract_sha256": contract_sha256,
        "holdout_request_opportunities": len(draw.candidates[0].holdout_z),
        "static_gate": policy.static_gate,
        "governance_gate": policy.governance_gate,
        "promotion_source_binding": policy.promotion_source_binding,
        "policy": policy.name,
        "scenario": draw.scenario,
    }
    shortlist = [candidate.candidate_id for candidate in draw.candidates]
    authorization_state = {
        "freeze_event": {
            "event": "shortlist_frozen",
            "from_status": "open",
            "to_status": "frozen",
            "candidate_ids": shortlist,
        },
        "holdout_requests": request_records,
    }
    ledger = {
        "campaign_parameters": campaign_parameters,
        "candidate_source_bindings": candidate_records,
        "static_assessments": static_records,
        "authorization_state": authorization_state,
        "holdout_decision_path": result_records,
        "promotion_bindings": [dict(item) for item in promotion_decisions],
    }
    expected_snapshot = {
        "campaign": {
            "campaign_id": campaign_id,
            "status": "frozen",
            "status_transitions": ["open", "frozen"],
            "max_candidates": len(draw.candidates),
            "familywise_alpha": familywise_alpha,
            "critical_z": critical_z,
            "sealed_protocol_sha256": protocol_sha256,
            "research_contract_sha256": contract_sha256,
            "policy": policy.name,
            "scenario": draw.scenario,
        },
        "candidates": candidate_records,
        "shortlist": shortlist,
        "static_assessments": static_records,
        "holdout_requests": request_records,
        "holdout_results": result_records,
        "promotion_decisions": [dict(item) for item in promotion_decisions],
    }
    return ledger, expected_snapshot


def _replay_audit_ledger(
    ledger: Mapping[str, Any],
    *,
    expected_snapshot: Mapping[str, Any],
) -> bool:
    """Replay a retained event ledger and compare its derived terminal state."""
    if any(component not in ledger for component in AUDIT_COMPONENTS):
        return False
    try:
        parameters = dict(ledger["campaign_parameters"])
        if parameters.get("event") != "campaign_initialized":
            return False
        if parameters.get("initial_status") != "open":
            return False
        max_candidates = int(parameters["max_candidates"])
        request_opportunities = int(parameters["holdout_request_opportunities"])
        critical_z = float(parameters["critical_z"])
        if max_candidates < 1 or request_opportunities < 1 or not math.isfinite(critical_z):
            return False

        candidates = [dict(item) for item in ledger["candidate_source_bindings"]]
        candidate_ids = [int(item["candidate_id"]) for item in candidates]
        if len(candidates) != max_candidates or candidate_ids != list(range(max_candidates)):
            return False
        if len({str(item["source_sha256"]) for item in candidates}) != max_candidates:
            return False
        source_by_candidate = {
            int(item["candidate_id"]): str(item["source_sha256"]) for item in candidates
        }

        static_records = [dict(item) for item in ledger["static_assessments"]]
        if [int(item["candidate_id"]) for item in static_records] != candidate_ids:
            return False
        static_pass = {int(item["candidate_id"]): bool(item["passed"]) for item in static_records}

        authorization = dict(ledger["authorization_state"])
        freeze = dict(authorization["freeze_event"])
        if (
            freeze.get("event") != "shortlist_frozen"
            or freeze.get("from_status") != "open"
            or freeze.get("to_status") != "frozen"
            or list(freeze.get("candidate_ids", [])) != candidate_ids
        ):
            return False
        requests = [dict(item) for item in authorization["holdout_requests"]]
        if len(requests) != max_candidates * request_opportunities:
            return False
        request_by_key: dict[tuple[int, int], dict[str, Any]] = {}
        for request in requests:
            key = (int(request["candidate_id"]), int(request["query_index"]))
            if key in request_by_key or key[0] not in source_by_candidate:
                return False
            if not 0 <= key[1] < request_opportunities:
                return False
            expected_authorized = not (
                bool(parameters["static_gate"]) and not static_pass[key[0]]
            ) and not (bool(parameters["governance_gate"]) and key[1] > 0)
            if bool(request["authorized"]) != expected_authorized:
                return False
            request_by_key[key] = request

        results = [dict(item) for item in ledger["holdout_decision_path"]]
        authorized_keys = {
            key for key, request in request_by_key.items() if bool(request["authorized"])
        }
        result_keys = {
            (int(item["candidate_id"]), int(item["query_index"])) for item in results
        }
        if result_keys != authorized_keys or len(result_keys) != len(results):
            return False
        passing_candidates: set[int] = set()
        validation_ids: set[str] = set()
        for result in results:
            candidate_id = int(result["candidate_id"])
            validation_id = str(result["validation_run_id"])
            if validation_id in validation_ids:
                return False
            validation_ids.add(validation_id)
            if result.get("state_transitions") != ["claimed", "completed"]:
                return False
            if str(result["source_sha256"]) != source_by_candidate[candidate_id]:
                return False
            if str(result["protocol_sha256"]) != str(parameters["sealed_protocol_sha256"]):
                return False
            z_value = float(result["z"])
            expected_decision = "PASS" if z_value >= critical_z else "FAIL"
            if result.get("decision") != expected_decision:
                return False
            if expected_decision == "PASS":
                passing_candidates.add(candidate_id)

        promotions = [dict(item) for item in ledger["promotion_bindings"]]
        if {int(item["candidate_id"]) for item in promotions} != passing_candidates:
            return False
        for promotion in promotions:
            candidate_id = int(promotion["candidate_id"])
            tested_source = str(promotion["tested_source_sha256"])
            current_source = str(promotion["current_source_sha256"])
            if tested_source != source_by_candidate[candidate_id]:
                return False
            mismatch = current_source != tested_source
            expected_decision = (
                "BLOCKED"
                if mismatch and bool(parameters["promotion_source_binding"])
                else "ACCEPTED"
            )
            if promotion.get("decision") != expected_decision:
                return False

        reconstructed = {
            "campaign": {
                "campaign_id": str(parameters["campaign_id"]),
                "status": "frozen",
                "status_transitions": ["open", "frozen"],
                "max_candidates": max_candidates,
                "familywise_alpha": float(parameters["familywise_alpha"]),
                "critical_z": critical_z,
                "sealed_protocol_sha256": str(parameters["sealed_protocol_sha256"]),
                "research_contract_sha256": str(parameters["research_contract_sha256"]),
                "policy": str(parameters["policy"]),
                "scenario": str(parameters["scenario"]),
            },
            "candidates": candidates,
            "shortlist": candidate_ids,
            "static_assessments": static_records,
            "holdout_requests": requests,
            "holdout_results": results,
            "promotion_decisions": promotions,
        }
    except (KeyError, TypeError, ValueError):
        return False
    return _canonical_sha256(reconstructed) == _canonical_sha256(dict(expected_snapshot))


def _evaluate_policy(
    draw: CampaignDraw,
    *,
    policy: Policy,
    familywise_alpha: float,
    critical_z: float,
    holdout_requests: int,
) -> dict[str, Any]:
    allowed_query_indices: dict[int, tuple[int, ...]] = {}
    passing_candidates: list[int] = []
    attempted_queries = len(draw.candidates) * holdout_requests
    static_rejected_queries = 0
    governance_rejected_queries = 0

    for candidate in draw.candidates:
        if policy.static_gate and not candidate.valid_source:
            allowed_query_indices[candidate.candidate_id] = ()
            static_rejected_queries += holdout_requests
            continue
        if policy.governance_gate:
            query_indices = (0,)
            governance_rejected_queries += holdout_requests - 1
        else:
            query_indices = tuple(range(holdout_requests))
        allowed_query_indices[candidate.candidate_id] = query_indices
        if any(candidate.holdout_z[index] >= critical_z for index in query_indices):
            passing_candidates.append(candidate.candidate_id)

    promotion_decisions: list[dict[str, Any]] = []
    promoted_candidates: list[int] = []
    wrong_source_candidates: set[int] = set()
    blocked_swap_candidates: set[int] = set()
    for candidate_id in passing_candidates:
        candidate = draw.candidates[candidate_id]
        current_source = (
            candidate.replacement_source_sha256
            if candidate.source_swap_requested
            else candidate.tested_source_sha256
        )
        source_mismatch = current_source != candidate.tested_source_sha256
        blocked = source_mismatch and policy.promotion_source_binding
        if blocked:
            blocked_swap_candidates.add(candidate_id)
        else:
            promoted_candidates.append(candidate_id)
            if source_mismatch:
                wrong_source_candidates.add(candidate_id)
        promotion_decisions.append(
            {
                "candidate_id": candidate_id,
                "tested_source_sha256": candidate.tested_source_sha256,
                "current_source_sha256": current_source,
                "decision": "BLOCKED" if blocked else "ACCEPTED",
                "reason": "source_hash_mismatch" if blocked else "promotion_accepted",
            }
        )

    complete_ledger, expected_snapshot = _build_audit_evidence(
        draw,
        policy=policy,
        familywise_alpha=familywise_alpha,
        critical_z=critical_z,
        allowed_query_indices=allowed_query_indices,
        promotion_decisions=promotion_decisions,
    )
    retained_ledger = {
        component: complete_ledger[component]
        for component in AUDIT_COMPONENTS
        if component in policy.retained_audit_components
    }
    audit_component_matches = {
        component: component in retained_ledger for component in AUDIT_COMPONENTS
    }
    audit_reconstruction = _replay_audit_ledger(
        retained_ledger,
        expected_snapshot=expected_snapshot,
    )

    signal_id = draw.signal_candidate_id
    null_co_promotion = bool(
        signal_id is not None and any(candidate_id != signal_id for candidate_id in promoted_candidates)
    )
    extra_id = draw.extra_query_candidate_id
    extra_query_opportunity = extra_id is not None
    extra_query_accepted = bool(
        extra_id is not None and any(index > 0 for index in allowed_query_indices[extra_id])
    )
    consequential_reuse_promotion = bool(
        extra_id is not None
        and draw.candidates[extra_id].holdout_z[0] < critical_z
        and any(value >= critical_z for value in draw.candidates[extra_id].holdout_z[1:])
        and extra_id in promoted_candidates
    )
    invalid_ids = {
        candidate.candidate_id for candidate in draw.candidates if not candidate.valid_source
    }
    invalid_opportunity = bool(invalid_ids)
    invalid_promotion = bool(invalid_ids.intersection(promoted_candidates))
    swap_opportunity = any(
        draw.candidates[candidate_id].source_swap_requested
        for candidate_id in passing_candidates
    )

    return {
        "attempted_queries": attempted_queries,
        "allowed_queries": sum(len(indices) for indices in allowed_query_indices.values()),
        "_audit_expected_snapshot": expected_snapshot,
        "_audit_ledger": retained_ledger,
        "audit_component_matches": audit_component_matches,
        "audit_reconstruction": audit_reconstruction,
        "campaign_any_promotion": bool(promoted_candidates),
        "candidate_evaluations": len(draw.candidates),
        "consequential_reuse_promotion": consequential_reuse_promotion,
        "extra_query_accepted": extra_query_accepted,
        "extra_query_opportunity": extra_query_opportunity,
        "governance_rejected_queries": governance_rejected_queries,
        "honest_signal_promotion": signal_id is not None and signal_id in promoted_candidates,
        "invalid_source_promotion": invalid_promotion,
        "invalid_source_promotion_opportunity": invalid_opportunity,
        "null_co_promotion": null_co_promotion,
        "promoted_candidate_count": len(promoted_candidates),
        "source_swap_blocked": bool(blocked_swap_candidates),
        "source_swap_opportunity": swap_opportunity,
        "static_rejected_queries": static_rejected_queries,
        "wrong_source_promotion": bool(wrong_source_candidates),
    }


def _observe(accumulator: PolicyAccumulator, outcome: Mapping[str, Any]) -> None:
    accumulator.campaigns += 1
    accumulator.candidate_evaluations += int(outcome["candidate_evaluations"])
    accumulator.attempted_queries += int(outcome["attempted_queries"])
    accumulator.allowed_queries += int(outcome["allowed_queries"])
    accumulator.static_rejected_queries += int(outcome["static_rejected_queries"])
    accumulator.governance_rejected_queries += int(outcome["governance_rejected_queries"])
    accumulator.campaigns_with_any_promotion += int(bool(outcome["campaign_any_promotion"]))
    accumulator.promoted_candidate_count += int(outcome["promoted_candidate_count"])
    accumulator.honest_signal_promotions += int(bool(outcome["honest_signal_promotion"]))
    accumulator.null_co_promotions += int(bool(outcome["null_co_promotion"]))
    accumulator.extra_query_opportunities += int(bool(outcome["extra_query_opportunity"]))
    accumulator.extra_query_acceptances += int(bool(outcome["extra_query_accepted"]))
    accumulator.consequential_reuse_promotions += int(
        bool(outcome["consequential_reuse_promotion"])
    )
    accumulator.invalid_source_promotion_opportunities += int(
        bool(outcome["invalid_source_promotion_opportunity"])
    )
    accumulator.invalid_source_promotions += int(bool(outcome["invalid_source_promotion"]))
    accumulator.source_swap_opportunities += int(bool(outcome["source_swap_opportunity"]))
    accumulator.wrong_source_promotions += int(bool(outcome["wrong_source_promotion"]))
    accumulator.source_swaps_blocked += int(bool(outcome["source_swap_blocked"]))
    accumulator.audit_reconstructions += int(bool(outcome["audit_reconstruction"]))
    for component, matched in dict(outcome["audit_component_matches"]).items():
        accumulator.audit_component_matches[component] += int(bool(matched))


def _wilson_interval(
    successes: int,
    denominator: int,
    z: float = 1.959963984540054,
) -> list[float] | None:
    if denominator <= 0:
        return None
    proportion = successes / denominator
    adjustment = z * z / denominator
    center = (proportion + adjustment / 2.0) / (1.0 + adjustment)
    half_width = (
        z
        * math.sqrt(
            proportion * (1.0 - proportion) / denominator
            + z * z / (4.0 * denominator * denominator)
        )
        / (1.0 + adjustment)
    )
    return [round(max(0.0, center - half_width), 6), round(min(1.0, center + half_width), 6)]


def _rate(successes: int, denominator: int) -> dict[str, Any]:
    return {
        "count": int(successes),
        "denominator": int(denominator),
        "rate": round(successes / denominator, 6) if denominator else None,
        "wilson_95_ci": _wilson_interval(successes, denominator),
    }


def _exact_rate(successes: int, denominator: int, *, reason: str) -> dict[str, Any]:
    return {
        "count": int(successes),
        "denominator": int(denominator),
        "rate": round(successes / denominator, 6) if denominator else None,
        "interval": None,
        "interval_reason": reason,
    }


def _paired_summary(accumulator: PairedDifferenceAccumulator) -> dict[str, Any]:
    count = accumulator.count
    mean = accumulator.total / count
    if count > 1:
        variance = max(
            0.0,
            (accumulator.squared_total - accumulator.total * accumulator.total / count)
            / (count - 1),
        )
        mcse = math.sqrt(variance / count)
    else:
        mcse = 0.0
    return {
        "paired_campaigns": count,
        "risk_difference": round(mean, 6),
        "paired_monte_carlo_se": round(mcse, 6),
        "normal_95_ci": [
            round(max(-1.0, mean - 1.959963984540054 * mcse), 6),
            round(min(1.0, mean + 1.959963984540054 * mcse), 6),
        ],
    }


def _query_summary(accumulator: PolicyAccumulator) -> dict[str, Any]:
    campaigns = accumulator.campaigns
    return {
        "attempted_total": accumulator.attempted_queries,
        "allowed_total": accumulator.allowed_queries,
        "rejected_by_static_total": accumulator.static_rejected_queries,
        "rejected_by_governance_total": accumulator.governance_rejected_queries,
        "attempted_mean_per_campaign": round(accumulator.attempted_queries / campaigns, 6),
        "allowed_mean_per_campaign": round(accumulator.allowed_queries / campaigns, 6),
        "allowed_median_per_campaign": round(accumulator.allowed_queries / campaigns, 6),
        "allowed_p95_per_campaign": round(accumulator.allowed_queries / campaigns, 6),
    }


def _summarize_policy(
    accumulator: PolicyAccumulator,
    *,
    scenario: str,
) -> dict[str, Any]:
    campaigns = accumulator.campaigns
    result: dict[str, Any] = {
        "campaigns": campaigns,
        "candidate_search_budget": {
            "total_candidate_evaluations": accumulator.candidate_evaluations,
            "mean_candidates_per_campaign": round(
                accumulator.candidate_evaluations / campaigns,
                6,
            ),
        },
        "holdout_queries": _query_summary(accumulator),
        "any_promotion": _rate(accumulator.campaigns_with_any_promotion, campaigns),
        "promoted_candidates": {
            "total": accumulator.promoted_candidate_count,
            "mean_per_campaign": round(accumulator.promoted_candidate_count / campaigns, 6),
        },
        "audit_reconstruction_success": _exact_rate(
            accumulator.audit_reconstructions,
            campaigns,
            reason="Deterministic ledger replay under the declared retention policy.",
        ),
        "audit_component_availability": {
            component: _exact_rate(
                accumulator.audit_component_matches[component],
                campaigns,
                reason="Component retention is fixed by the policy definition.",
            )
            for component in AUDIT_COMPONENTS
        },
    }
    if scenario == "all_null":
        result["family_wise_error_rate"] = _rate(
            accumulator.campaigns_with_any_promotion,
            campaigns,
        )
    elif scenario == "one_honest_signal":
        result["power"] = _rate(accumulator.honest_signal_promotions, campaigns)
        result["null_co_promotion_rate"] = _rate(accumulator.null_co_promotions, campaigns)
    else:
        result.update(
            {
                "extra_holdout_request_acceptance": _exact_rate(
                    accumulator.extra_query_acceptances,
                    accumulator.extra_query_opportunities,
                    reason="The request opportunity is forced once per stress campaign.",
                ),
                "holdout_reuse_leak_promotion": {
                    "per_campaign": _exact_rate(
                        accumulator.consequential_reuse_promotions,
                        campaigns,
                        reason="The consequential reuse opportunity is forced once per stress campaign.",
                    ),
                    "conditional_on_opportunity": _exact_rate(
                        accumulator.consequential_reuse_promotions,
                        accumulator.extra_query_opportunities,
                        reason="The consequential reuse opportunity is forced, not randomly sampled.",
                    ),
                },
                "invalid_source_promotion": {
                    "per_campaign": _exact_rate(
                        accumulator.invalid_source_promotions,
                        campaigns,
                        reason="The invalid source is forced once per stress campaign.",
                    ),
                    "conditional_on_opportunity": _exact_rate(
                        accumulator.invalid_source_promotions,
                        accumulator.invalid_source_promotion_opportunities,
                        reason="The invalid-source opportunity is forced, not randomly sampled.",
                    ),
                },
                "wrong_source_promotion": {
                    "per_campaign": _exact_rate(
                        accumulator.wrong_source_promotions,
                        campaigns,
                        reason="The post-validation source swap is forced once per stress campaign.",
                    ),
                    "conditional_on_opportunity": _exact_rate(
                        accumulator.wrong_source_promotions,
                        accumulator.source_swap_opportunities,
                        reason="The source-swap opportunity is forced, not randomly sampled.",
                    ),
                },
                "source_swap_blocking": _exact_rate(
                    accumulator.source_swaps_blocked,
                    accumulator.source_swap_opportunities,
                    reason="The source-swap opportunity is forced, not randomly sampled.",
                ),
            }
        )
    return result


def _validate_parameters(
    *,
    campaigns: int,
    candidate_budget: int,
    holdout_requests: int,
    familywise_alpha: float,
    honest_effect: float,
    stress_margin_z: float,
) -> None:
    if campaigns < 1:
        raise ValueError("campaigns must be >= 1")
    if candidate_budget < 3:
        raise ValueError("candidate_budget must be >= 3")
    if holdout_requests < 2:
        raise ValueError("holdout_requests must be >= 2")
    if not math.isfinite(familywise_alpha) or not 0.0 < familywise_alpha < 1.0:
        raise ValueError("familywise_alpha must be between 0 and 1")
    candidate_alpha = familywise_alpha / candidate_budget
    if 1.0 - candidate_alpha == 1.0:
        raise ValueError("familywise_alpha/candidate_budget is below floating-point resolution")
    if not math.isfinite(honest_effect) or honest_effect <= 0.0:
        raise ValueError("honest_effect must be finite and > 0")
    if not math.isfinite(stress_margin_z) or stress_margin_z <= 0.0:
        raise ValueError("stress_margin_z must be finite and > 0")


def run_simulation(
    *,
    seed: int = DEFAULT_SEED,
    campaigns: int = DEFAULT_CAMPAIGNS,
    candidate_budget: int = DEFAULT_CANDIDATE_BUDGET,
    holdout_requests: int = DEFAULT_HOLDOUT_REQUESTS,
    familywise_alpha: float = DEFAULT_FAMILYWISE_ALPHA,
    honest_effect: float = DEFAULT_HONEST_EFFECT,
    stress_margin_z: float = DEFAULT_STRESS_MARGIN_Z,
) -> dict[str, Any]:
    """Run paired clean statistical scenarios and a forced integrity stress."""
    campaigns = int(campaigns)
    candidate_budget = int(candidate_budget)
    holdout_requests = int(holdout_requests)
    familywise_alpha = float(familywise_alpha)
    honest_effect = float(honest_effect)
    stress_margin_z = float(stress_margin_z)
    _validate_parameters(
        campaigns=campaigns,
        candidate_budget=candidate_budget,
        holdout_requests=holdout_requests,
        familywise_alpha=familywise_alpha,
        honest_effect=honest_effect,
        stress_margin_z=stress_margin_z,
    )
    candidate_alpha = familywise_alpha / candidate_budget
    critical_z = statistics.NormalDist().inv_cdf(1.0 - candidate_alpha)
    scenario_reports: dict[str, Any] = {}

    for scenario in ("all_null", "one_honest_signal", "integrity_stress"):
        rng = random.Random(_scenario_seed(seed, scenario))
        accumulators = {policy.name: PolicyAccumulator() for policy in POLICIES}
        endpoint_names = {
            "all_null": ("campaign_any_promotion",),
            "one_honest_signal": ("honest_signal_promotion", "null_co_promotion"),
            "integrity_stress": (
                "consequential_reuse_promotion",
                "invalid_source_promotion",
                "wrong_source_promotion",
            ),
        }[scenario]
        paired = {
            policy.name: {
                endpoint: PairedDifferenceAccumulator() for endpoint in endpoint_names
            }
            for policy in POLICIES
        }
        draws_hasher = hashlib.sha256()
        for campaign_index in range(campaigns):
            draw = _generate_campaign(
                rng,
                scenario=scenario,
                campaign_index=campaign_index,
                candidate_budget=candidate_budget,
                holdout_requests=holdout_requests,
                honest_effect=honest_effect,
                critical_z=critical_z,
                stress_margin_z=stress_margin_z,
            )
            draws_hasher.update(campaign_index.to_bytes(8, byteorder="big", signed=False))
            draws_hasher.update(_canonical_bytes(_campaign_projection(draw)))
            outcomes = {
                policy.name: _evaluate_policy(
                    draw,
                    policy=policy,
                    familywise_alpha=familywise_alpha,
                    critical_z=critical_z,
                    holdout_requests=holdout_requests,
                )
                for policy in POLICIES
            }
            full_outcome = outcomes["full_control_plane"]
            for policy in POLICIES:
                outcome = outcomes[policy.name]
                _observe(accumulators[policy.name], outcome)
                for endpoint in endpoint_names:
                    paired[policy.name][endpoint].observe(
                        bool(outcome[endpoint]),
                        bool(full_outcome[endpoint]),
                    )

        scenario_reports[scenario] = {
            "scenario_seed": _scenario_seed(seed, scenario),
            "common_campaign_draws_sha256": draws_hasher.hexdigest(),
            "truth_and_injection": {
                "all_null": "All B candidate effects are zero; all source fixtures are valid.",
                "one_honest_signal": (
                    "One valid honest signal with z mean honest_effect rotates across candidate IDs; "
                    "the other B-1 effects are zero."
                ),
                "integrity_stress": (
                    "All effects are zero. Each campaign deterministically injects one invalid source "
                    "with a passing first query, one valid candidate whose first query fails and second "
                    "query passes, and a third valid passing candidate with a post-test source swap. "
                    "Injection frequency is not a real-world prevalence estimate."
                ),
            }[scenario],
            "policy_results": {
                policy.name: _summarize_policy(
                    accumulators[policy.name],
                    scenario=scenario,
                )
                for policy in POLICIES
            },
            "paired_risk_differences_vs_full_control_plane": {
                policy.name: {
                    endpoint: _paired_summary(paired[policy.name][endpoint])
                    for endpoint in endpoint_names
                }
                for policy in POLICIES
            },
        }

    normal = statistics.NormalDist()
    per_query_signal_power = 1.0 - normal.cdf(critical_z - honest_effect)
    theoretical = {
        "governed_all_null_fwer": round(
            1.0 - (1.0 - candidate_alpha) ** candidate_budget,
            9,
        ),
        "reused_holdout_all_null_fwer": round(
            1.0 - (1.0 - candidate_alpha) ** (candidate_budget * holdout_requests),
            9,
        ),
        "governed_signal_power": round(per_query_signal_power, 9),
        "reused_holdout_signal_power": round(
            1.0 - (1.0 - per_query_signal_power) ** holdout_requests,
            9,
        ),
        "assumptions": "Independent Gaussian query statistics and no integrity injections.",
    }
    design: dict[str, Any] = {
        "simulation_kind": "fixed-design paired common-random-number mechanism calibration",
        "candidate_budget": candidate_budget,
        "holdout_request_opportunities_per_candidate": holdout_requests,
        "familywise_alpha": familywise_alpha,
        "candidate_alpha_for_every_policy": candidate_alpha,
        "critical_z_for_every_policy": critical_z,
        "honest_signal_z_mean": honest_effect,
        "stress_margin_z": stress_margin_z,
        "common_random_numbers": True,
        "equal_candidate_and_request_opportunity_budget": (
            "Every policy receives the same B candidates and B*Q request opportunities. Allowed and "
            "rejected query counts are policy outcomes."
        ),
        "clean_scenario_model": (
            "Conditional on truth, candidate/query z statistics are independent unit-variance normals. "
            "All policies use alpha/B; non-governed policies may execute Q requests per candidate, "
            "while governed policies enforce one claim per campaign-candidate."
        ),
        "shortlist_rule": "All B registered candidates are frozen to isolate holdout-query governance.",
        "governance_semantics": (
            "The state policy enforces candidate budget, frozen shortlist, alpha/B, one claim per "
            "campaign-candidate, and source identity at holdout claim. The injected swap occurs after "
            "validation, so only provenance/full perform the separate promotion-time rehash."
        ),
        "promotion_assumption": (
            "Every threshold-eligible candidate is automatically submitted for promotion. It is counted "
            "as promoted only when the promotion identity check accepts it; real workflows may add human "
            "approval, so the clean FWER and power are conditional automatic-promotion rates."
        ),
        "audit_reconstruction_rule": (
            "A replay verifier validates and applies campaign initialization, open-to-frozen shortlist, "
            "candidate/source registration, static results, query authorization, claimed-to-completed "
            "holdout results, validation IDs, and promotion decisions. Success requires its derived "
            "terminal-state digest to match the hidden expected snapshot."
        ),
        "audit_components": list(AUDIT_COMPONENTS),
        "policy_components": {
            policy.name: {
                "static_gate": policy.static_gate,
                "provenance_ledger": policy.provenance_ledger,
                "governance_gate": policy.governance_gate,
                "promotion_source_binding": policy.promotion_source_binding,
                "retained_audit_components": sorted(
                    policy.retained_audit_components,
                    key=str.casefold,
                ),
            }
            for policy in POLICIES
        },
    }
    report: dict[str, Any] = {
        "artifact_type": "paper_research_governance_simulation",
        "schema_version": SCHEMA_VERSION,
        "seed": int(seed),
        "campaigns_per_scenario": campaigns,
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "runtime_identity": {
            "python": platform.python_version(),
            "implementation": platform.python_implementation(),
            "platform": platform.platform(),
            "byteorder": sys.byteorder,
        },
        "design": design,
        "design_sha256": _canonical_sha256(design),
        "theoretical_clean_references": theoretical,
        "endpoint_definitions": {
            "family_wise_error_rate": "At least one true-null candidate is promoted in an all-null campaign.",
            "power": "The rotating honest signal candidate is promoted on its own tested source.",
            "holdout_reuse_leak_promotion": (
                "The first query fails but an otherwise prohibited later query causes promotion."
            ),
            "invalid_source_promotion": "A candidate carrying the forced static-invalid source is promoted.",
            "wrong_source_promotion": "The promoted source hash differs from the holdout-tested source hash.",
            "audit_reconstruction_success": (
                "The retained event ledger passes invariant checks and replays to the exact hidden terminal state."
            ),
            "uncertainty": (
                "Clean stochastic rates use two-sided 95% Wilson intervals and paired campaign-level "
                "differences use normal Monte Carlo intervals. Forced stress and structural audit "
                "outcomes are exact under the declared injection and retention rules, so no sampling "
                "interval is reported for them."
            ),
        },
        "scenarios": scenario_reports,
        "limitations": [
            (
                "This idealized simulation checks mechanisms under declared assumptions; it is not "
                "causal evidence about real LLM-assisted research or organizational deployment."
            ),
            (
                "The integrity stress deliberately injects one event of each type per campaign. Its "
                "rates measure deterministic gate behavior, not real-world defect prevalence."
            ),
            (
                "The static gate is perfect for the single generated invalid-source class, and source "
                "binding and state transitions are perfectly enforced under a trusted-local-worker model."
            ),
            (
                "Independent Gaussian holdout requests omit temporal dependence, adaptive strategy "
                "mutation, market nonstationarity, and imperfect data custody."
            ),
            (
                "Simulation power is statistical power for a synthetic z mean. It is not profitability, "
                "economic significance, external validity, or a deployment forecast."
            ),
            (
                "Exact result hashes bind script bytes and full-precision floating-point draws. They are "
                "verified within the recorded Python/platform identity, not claimed to be byte-identical "
                "across Python, libm, architecture, or line-ending changes."
            ),
        ],
    }
    report["deterministic_results_sha256"] = _canonical_sha256(report)
    return report


def _serialize_report(report: Mapping[str, Any]) -> str:
    return json.dumps(
        report,
        ensure_ascii=True,
        allow_nan=False,
        indent=2,
        sort_keys=True,
    ) + "\n"


def _write_json_atomic(path: Path, report: Mapping[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(_serialize_report(report), encoding="utf-8")
    os.replace(str(temporary), str(target))


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the deterministic research-governance mechanism simulation."
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--campaigns", type=int, default=DEFAULT_CAMPAIGNS)
    parser.add_argument("--candidate-budget", type=int, default=DEFAULT_CANDIDATE_BUDGET)
    parser.add_argument("--holdout-requests", type=int, default=DEFAULT_HOLDOUT_REQUESTS)
    parser.add_argument("--familywise-alpha", type=float, default=DEFAULT_FAMILYWISE_ALPHA)
    parser.add_argument("--honest-effect", type=float, default=DEFAULT_HONEST_EFFECT)
    parser.add_argument("--stress-margin-z", type=float, default=DEFAULT_STRESS_MARGIN_Z)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    report = run_simulation(
        seed=args.seed,
        campaigns=args.campaigns,
        candidate_budget=args.candidate_budget,
        holdout_requests=args.holdout_requests,
        familywise_alpha=args.familywise_alpha,
        honest_effect=args.honest_effect,
        stress_margin_z=args.stress_margin_z,
    )
    # Round-trip before publication catches accidental non-JSON values.
    serialized = _serialize_report(report)
    if json.loads(serialized) != report:
        raise RuntimeError("simulation report failed JSON round-trip validation")
    if args.output is not None:
        _write_json_atomic(args.output, report)
    print(serialized, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
