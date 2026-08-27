from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.benchmark_v1_financial_digest import compare_financial_snapshots
from tools.strategy_migration_digest import compare_manifests
from tools.strategy_migration_capture import capture_offline_smoke, capture_strategy_on_offline_smoke


def test_capture_offline_smoke_produces_captured_not_equivalent_bundle(tmp_path: Path) -> None:
    result = capture_offline_smoke(tmp_path / "capture")

    assert result["status"] == "captured"
    assert result["equivalent"] is False
    captured = json.loads(Path(result["captured_matrix"]).read_text(encoding="utf-8"))
    owner = captured["owners"][0]
    assert owner["migration_status"] == "captured"
    assert owner["stage_digest"]
    assert len(owner["financial_digest"]) == 64
    assert captured["evidence"]


def test_capture_replay_has_stable_stage_and_financial_digests(tmp_path: Path) -> None:
    first = capture_offline_smoke(tmp_path / "first")
    second = capture_offline_smoke(tmp_path / "second")

    stage_comparison = compare_manifests(
        tmp_path / "first" / "stage_evidence" / "manifest.json",
        tmp_path / "second" / "stage_evidence" / "manifest.json",
    )
    financial_comparison = compare_financial_snapshots(
        tmp_path / "first" / "financial_evidence" / "manifest.json",
        tmp_path / "second" / "financial_evidence" / "manifest.json",
    )

    assert stage_comparison["equal"] is True
    assert financial_comparison["equal"] is True
    assert first["stage_overall_digest"] == second["stage_overall_digest"]
    assert first["financial_digest"] == second["financial_digest"]


def test_capture_supports_second_stock_local_builtin_owner(tmp_path: Path) -> None:
    result = capture_strategy_on_offline_smoke(
        tmp_path / "breakout",
        module="strategy_library.builtin.breakout_20",
    )

    assert result["owner"] == "strategy_library/builtin/breakout_20.py"
    assert result["status"] == "captured"
    captured = json.loads(Path(result["captured_matrix"]).read_text(encoding="utf-8"))
    assert captured["owners"][0]["run_identity"]["sort_spec"] == ["-score"]


def test_capture_rejects_index_timing_as_unsupported_fixture(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unsupported_on_fixture"):
        capture_strategy_on_offline_smoke(
            tmp_path / "unsupported",
            module="strategy_library.builtin.codex_focus_medium_frontier_ge2",
        )
