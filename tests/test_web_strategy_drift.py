from __future__ import annotations

import json

import pytest

from tools.audit_web_strategy_drift import (
    DEFAULT_BASELINE,
    build_drift_report,
    compare_drift_baseline,
)


pytestmark = pytest.mark.integration


def test_web_strategy_drift_report_has_complete_canonical_coverage() -> None:
    report = build_drift_report()

    assert report["status"] == "ok"
    assert report["counts"] == {
        "web_owners": 27,
        "canonical_missing": 0,
        "in_sync": 8,
        "source_drift": 14,
        "logic_drift": 5,
        "drift": 19,
    }
    assert [row["name"] for row in report["rows"]] == sorted(
        (row["name"] for row in report["rows"]),
        key=str.casefold,
    )
    assert all(row["canonical"] for row in report["rows"])
    assert report["similarity"]["min"] is not None
    assert report["similarity"]["max"] == pytest.approx(1.0)


def test_web_strategy_drift_report_matches_frozen_baseline() -> None:
    report = build_drift_report()
    baseline = json.loads(DEFAULT_BASELINE.read_text(encoding="utf-8"))

    assert compare_drift_baseline(report, baseline) == []


def test_web_strategy_drift_baseline_comparison_detects_changed_rows() -> None:
    report = build_drift_report()
    baseline = {**report, "rows": list(report["rows"])}
    baseline["rows"][0] = {**baseline["rows"][0], "status": "in_sync"}

    assert compare_drift_baseline(report, baseline) == ["rows"]
