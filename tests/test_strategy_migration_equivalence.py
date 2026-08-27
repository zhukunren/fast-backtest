from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.strategy_migration_equivalence import promote_equivalence
from tools.strategy_migration_web_runtime_pair import build_runtime_pair_report


pytestmark = pytest.mark.unit


def _owner(name: str, *, status: str = "captured", value: str = "a") -> dict:
    return {
        "owner": name,
        "source_path": name,
        "config_path": "web/strategy_library/demo/config.ini",
        "source_sha256": value * 64,
        "config_sha256": "b" * 64,
        "run_identity": {
            "data_identity": {"dataset_id": "fixture"},
            "window": {"start": "20250102", "end": "20250331"},
            "calendar_identity": "calendar",
            "universe_identity": "universe",
            "sort_spec": ["-score"],
            "thresholds": {"top_n": 1},
            "signal_timing": "after_close_next_open",
            "engine": "legacy",
        },
        "migration_status": status,
        "stage_digest": {stage: "1" * 64 for stage in ("features", "market", "raw_signal", "topn")},
        "financial_digest": "2" * 64,
    }


def _matrix(path: Path, owner: dict) -> None:
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "kind": "strategy_migration_matrix",
                "scope": "web_strategy_library",
                "run_identity": {"scope": "per_owner"},
                "owners": [owner],
            }
        ),
        encoding="utf-8",
    )


def test_runtime_pair_report_requires_exact_stage_and_financial_digests(tmp_path: Path) -> None:
    baseline = tmp_path / "baseline.json"
    candidate = tmp_path / "candidate.json"
    _matrix(baseline, _owner("web/strategy_library/demo/strategy.py"))
    _matrix(candidate, _owner("web/strategy_library/demo/strategy.py"))

    report = build_runtime_pair_report(baseline, candidate, tmp_path / "pair.json")

    assert report["runtime_equivalence"] is True
    assert report["passed_count"] == 1


def test_equivalence_promotion_marks_only_exact_candidate_owner(tmp_path: Path) -> None:
    baseline = tmp_path / "baseline.json"
    candidate = tmp_path / "candidate.json"
    _matrix(baseline, _owner("web/strategy_library/demo/strategy.py"))
    _matrix(candidate, _owner("web/strategy_library/demo/strategy.py"))
    pair = tmp_path / "pair.json"
    build_runtime_pair_report(baseline, candidate, pair)

    promoted = promote_equivalence(baseline, candidate, pair, tmp_path / "promoted.json")

    assert promoted["scope"] == "web_strategy_library"
    assert promoted["owners"][0]["migration_status"] == "equivalent"
    assert promoted["evidence"]["equivalence"]["kind"] == "web_typed_runtime_exact_v1"


def test_equivalence_promotion_rejects_digest_drift(tmp_path: Path) -> None:
    baseline = tmp_path / "baseline.json"
    candidate = tmp_path / "candidate.json"
    _matrix(baseline, _owner("web/strategy_library/demo/strategy.py"))
    drifted = _owner("web/strategy_library/demo/strategy.py")
    drifted["financial_digest"] = "3" * 64
    _matrix(candidate, drifted)
    pair = tmp_path / "pair.json"
    pair.write_text(
        json.dumps(
            {
                "kind": "strategy_migration_web_runtime_pair",
                "scope": "web_strategy_library",
                    "owner_count": 1,
                    "failed_count": 0,
                    "runtime_equivalence": True,
                    "decision_program_equivalence": True,
                    "results": [{"owner": "web/strategy_library/demo/strategy.py", "stage_equal": True, "financial_equal": True}],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="exact equivalence differs"):
        promote_equivalence(baseline, candidate, pair, tmp_path / "promoted.json")
