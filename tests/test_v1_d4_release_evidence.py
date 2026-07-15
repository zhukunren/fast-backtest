from __future__ import annotations

import pandas as pd
import pytest

from tools.run_v1_d4_release_evidence import (
    _apply_deviation_ledger,
    _compare_canonical,
    _frame_evidence,
    _ratio_ci95,
)


pytestmark = pytest.mark.unit


def test_frame_evidence_normalizes_legacy_zero_by_zero_placeholder() -> None:
    assert _frame_evidence(pd.DataFrame()) is None

    schema_only = _frame_evidence(pd.DataFrame(columns=["trade_date", "stock_code"]))

    assert schema_only is not None
    assert schema_only["rows"] == 0
    assert schema_only["columns"] == ["trade_date", "stock_code"]


def test_canonical_comparison_ignores_contract_version_and_uses_float_tolerance() -> None:
    baseline = {
        "scalars": {"schema_version": 1, "final_net_value": 1.12345678901},
        "frames": {},
    }
    candidate = {
        "scalars": {"schema_version": 2, "final_net_value": 1.12345678902},
        "frames": {},
    }

    comparison = _compare_canonical(baseline, candidate)

    assert comparison == {"ok": True, "classification": "consistent", "deviations": []}


def test_canonical_comparison_fails_closed_for_missing_result_frame() -> None:
    comparison = _compare_canonical(
        {"scalars": {}, "frames": {"equity_curve": {"rows": 1}}},
        {"scalars": {}, "frames": {}},
    )

    assert comparison["ok"] is False
    assert comparison["classification"] == "blocking"
    assert comparison["deviations"] == [
        {
            "kind": "frame_missing",
            "name": "equity_curve",
            "baseline": True,
            "candidate": False,
        }
    ]


def test_paired_ratio_confidence_interval_contains_sample_mean() -> None:
    ratios = [0.98, 0.99, 1.0, 1.01, 1.02]

    interval = _ratio_ci95(ratios)

    assert interval is not None
    assert interval[0] < sum(ratios) / len(ratios) < interval[1]


def test_deviation_ledger_requires_declared_invariant() -> None:
    deviation = {
        "kind": "frame_missing",
        "name": "execution.daily_state",
        "baseline": False,
        "candidate": True,
    }
    ledger = {
        "entries": [
            {
                "id": "S0-ART-001",
                "classification": "approved_fix",
                "closed": True,
                "engines": ["broker"],
                "match": deviation,
                "candidate_equals": "equity_curve",
            }
        ]
    }
    comparison = {"deviations": [deviation]}
    candidate = {
        "frames": {
            "equity_curve": {"canonical_sha256": "same"},
            "execution.daily_state": {"canonical_sha256": "same"},
        }
    }

    approved = _apply_deviation_ledger(
        comparison,
        engine="broker",
        baseline={"frames": {}},
        candidate=candidate,
        ledger=ledger,
    )
    candidate["frames"]["execution.daily_state"]["canonical_sha256"] = "different"
    blocked = _apply_deviation_ledger(
        comparison,
        engine="broker",
        baseline={"frames": {}},
        candidate=candidate,
        ledger=ledger,
    )

    assert approved["ok"] is True
    assert approved["classification"] == "approved_fix"
    assert blocked["ok"] is False
    assert blocked["classification"] == "blocking"
