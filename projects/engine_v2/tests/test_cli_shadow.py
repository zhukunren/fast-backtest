from __future__ import annotations

import json
from pathlib import Path

import pytest

from engine_v2.adapters.cli import (
    ShadowRunArtifacts,
    _build_shadow_diff,
    _build_shadow_suite_manifest,
    list_shadow_case_ids,
    main,
    run_shadow_case,
    run_shadow_suite,
)


pytestmark = pytest.mark.unit


def test_shadow_case_registry_is_stable() -> None:
    assert list_shadow_case_ids() == (
        "legacy_next_open_ask_spread_cash_limit_hold_divergence",
        "legacy_next_open_bid_ask_round_trip_divergence",
        "legacy_next_open_depth_vwap_hold_divergence",
        "legacy_next_open_hold",
        "legacy_next_open_neutral_orderbook_round_trip_parity",
        "legacy_next_open_round_trip",
    )


@pytest.mark.parametrize(
    "case_id",
    (
        "legacy_next_open_hold",
        "legacy_next_open_neutral_orderbook_round_trip_parity",
        "legacy_next_open_round_trip",
    ),
)
def test_v2_shadow_case_writes_expected_artifacts(tmp_path, case_id: str) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    case_dir = tmp_path / case_id
    assert artifacts.output_dir == case_dir
    assert (case_dir / "case_manifest.json").exists()
    assert (case_dir / "v1_result.json").exists()
    assert (case_dir / "v2_result.json").exists()
    assert (case_dir / "shadow_diff.json").exists()

    diff = json.loads((case_dir / "shadow_diff.json").read_text(encoding="utf-8"))
    manifest = json.loads((case_dir / "case_manifest.json").read_text(encoding="utf-8"))
    v2_result = json.loads((case_dir / "v2_result.json").read_text(encoding="utf-8"))
    assert diff["case_id"] == case_id
    assert manifest["coverage"]["legacy_surface"] == "legacy_next_open_long_only"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["trade_pattern"] in {"hold", "round_trip"}
    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["category"] == "expected_parity"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "expected_parity"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "not_yet_supported"
    assert diff["sections"]["fills"]["category"] == "not_yet_supported"
    assert diff["sections"]["rejections"]["category"] == "not_yet_supported"
    assert diff["sections"]["ledger"]["category"] == "not_yet_supported"
    assert diff["sections"]["orders"]["reason_code"] == "v1_bridge_missing_orders"
    assert diff["sections"]["orders"]["bridge_gap"]["missing_from"] == "v1_result"
    assert "orders" in diff["sections"]["orders"]["bridge_gap"]["required_v1_payload"]
    assert "execution_replay" in diff["sections"]["orders"]["bridge_gap"]["available_v2_paths"]
    assert diff["intentional_divergence_explanation"] is None
    assert "execution_replay" in v2_result
    assert "broker_report" in v2_result
    assert len(v2_result["execution_replay"]) >= 1
    assert len(v2_result["broker_report"]) >= 1


def test_shadow_suite_manifest_summarizes_coverage_contract(tmp_path) -> None:
    artifacts = run_shadow_suite(
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest_path = tmp_path / "shadow_suite_manifest.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert artifacts.case_ids == list_shadow_case_ids()
    assert manifest["selected_case_ids"] == list(list_shadow_case_ids())
    assert manifest["summary"]["case_count"] == 6
    assert manifest["summary"]["case_status_counts"] == {
        "expected_parity_verified": 3,
        "intentional_divergence_verified": 3,
    }
    assert manifest["summary"]["comparison_status_counts"] == {
        "verified": 6,
    }
    assert manifest["summary"]["comparison_type_counts"] == {
        "expected_parity": 3,
        "intentional_divergence": 3,
    }
    assert manifest["summary"]["intentional_divergence_status_counts"] == {
        "not_applicable": 3,
        "verified": 3,
    }
    assert manifest["summary"]["intentional_divergence_reason_counts"] == {
        "ask_spread_cash_limit": 1,
        "bid_ask_round_trip_spread": 1,
        "orderbook_depth_vwap": 1,
    }
    assert manifest["summary"]["bridge_gap_reason_counts"] == {
        "v1_bridge_missing_fills": 6,
        "v1_bridge_missing_ledger": 6,
        "v1_bridge_missing_orders": 6,
        "v1_bridge_missing_rejections": 6,
    }
    assert manifest["summary"]["unexpected_diff_total"] == 0
    assert manifest["summary"]["unexpected_diff_case_count"] == 0
    assert manifest["summary"]["coverage_counts"]["trade_pattern"] == {
        "hold": 3,
        "round_trip": 3,
    }
    assert manifest["summary"]["coverage_counts"]["cash_shape"] == {
        "cash_limit_partial_fill": 1,
        "full_fill": 5,
    }
    assert manifest["summary"]["coverage_counts"]["orderbook_shape"] == {
        "ask_spread": 1,
        "bid_ask_spread": 1,
        "multi_level_ask_depth_vwap": 1,
        "neutral_bid_ask": 1,
        "open_only": 2,
    }
    assert manifest["summary"]["unsupported_section_counts"] == {
        "fills": 6,
        "ledger": 6,
        "orders": 6,
        "rejections": 6,
    }
    first_case = manifest["cases"][0]
    assert first_case["case_id"] == "legacy_next_open_ask_spread_cash_limit_hold_divergence"
    assert first_case["case_status"] == "intentional_divergence_verified"
    assert first_case["comparison_status"] == "verified"
    assert first_case["intentional_divergence_status"] == "verified"
    assert first_case["coverage"]["cash_shape"] == "cash_limit_partial_fill"
    assert first_case["unsupported_reason_codes"] == {
        "fills": "v1_bridge_missing_fills",
        "ledger": "v1_bridge_missing_ledger",
        "orders": "v1_bridge_missing_orders",
        "rejections": "v1_bridge_missing_rejections",
    }
    assert first_case["unexpected_bug_checks"] == []
    assert first_case["artifacts"]["case_manifest"] == (
        "legacy_next_open_ask_spread_cash_limit_hold_divergence/case_manifest.json"
    )
    assert first_case["artifacts"]["shadow_diff"] == (
        "legacy_next_open_ask_spread_cash_limit_hold_divergence/shadow_diff.json"
    )


@pytest.mark.parametrize(
    "case_id",
    (
        "legacy_next_open_ask_spread_cash_limit_hold_divergence",
        "legacy_next_open_bid_ask_round_trip_divergence",
        "legacy_next_open_depth_vwap_hold_divergence",
    ),
)
def test_intentional_divergence_cases_are_not_counted_as_unexpected_diffs(tmp_path, case_id: str) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    case_dir = tmp_path / case_id
    diff = json.loads((case_dir / "shadow_diff.json").read_text(encoding="utf-8"))
    v2_result = json.loads((case_dir / "v2_result.json").read_text(encoding="utf-8"))
    assert artifacts.manifest["expectation"] is not None

    assert diff["unexpected_diff_count"] == 0
    assert diff["comparison_type"] == "intentional_divergence"
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "different"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "different"
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert all(
        check["status"] == "match"
        for check in diff["intentional_divergence_explanation"]["checks"]
    )

    replay_fill = next(row for row in v2_result["execution_replay"] if row["record_type"] == "fill")
    broker_fill = next(row for row in v2_result["broker_report"] if row["record_type"] == "fill")
    assert replay_fill["reference_price_source"] is not None
    assert replay_fill["liquidity_pool"] in {"ask_depth", "bid_depth"}
    assert broker_fill["depth_level_count_consumed"] >= 1
    assert broker_fill["bar_liquidity_before"] is not None


def test_shadow_diff_unsupported_sections_expose_v1_bridge_gap_contract(tmp_path) -> None:
    run_shadow_case(
        case_id="legacy_next_open_hold",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    diff = json.loads(
        (tmp_path / "legacy_next_open_hold" / "shadow_diff.json").read_text(encoding="utf-8")
    )
    expected = {
        "orders": ("v1_bridge_missing_orders", ("orders",), ("orders", "execution_replay", "broker_report")),
        "fills": ("v1_bridge_missing_fills", ("fills",), ("fills", "execution_replay", "broker_report")),
        "rejections": ("v1_bridge_missing_rejections", ("rejections",), ("rejections", "execution_replay", "broker_report")),
        "ledger": ("v1_bridge_missing_ledger", ("ledger",), ("ledger", "curve")),
    }
    for section_name, (reason_code, required_payload, available_paths) in expected.items():
        section = diff["sections"][section_name]
        assert section["category"] == "not_yet_supported"
        assert section["status"] == "unsupported"
        assert section["reason_code"] == reason_code
        assert tuple(section["bridge_gap"]["required_v1_payload"]) == required_payload
        assert tuple(section["bridge_gap"]["available_v2_paths"]) == available_paths
        assert section["bridge_gap"]["v1_current_payload"] == ["metrics", "trades", "curve"]


def test_intentional_divergence_explanation_fails_when_expected_evidence_is_missing(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_bid_ask_round_trip_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    tampered_v2 = dict(artifacts.v2_result)
    tampered_fills = [dict(fill) for fill in tampered_v2["fills"]]
    tampered_fills[1] = dict(tampered_fills[1])
    tampered_fills[1]["metadata"] = dict(tampered_fills[1]["metadata"])
    tampered_fills[1]["metadata"]["reference_price_source"] = "ask_price_1"
    tampered_v2["fills"] = tampered_fills

    diff = artifacts.shadow_diff
    rebuilt = _build_shadow_diff(
        case=artifacts.case,
        v1_result=artifacts.v1_result,
        v2_result=tampered_v2,
    )

    assert diff["unexpected_diff_count"] == 0
    assert rebuilt["unexpected_diff_count"] >= 1
    assert rebuilt["intentional_divergence_explanation"]["status"] == "failed"
    failed_check = next(
        check
        for check in rebuilt["intentional_divergence_explanation"]["checks"]
        if check["status"] == "different"
    )
    assert failed_check["category"] == "bug"


def test_shadow_suite_manifest_surfaces_unexpected_bug_checks(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_bid_ask_round_trip_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    tampered_v2 = dict(artifacts.v2_result)
    tampered_fills = [dict(fill) for fill in tampered_v2["fills"]]
    tampered_fills[1] = dict(tampered_fills[1])
    tampered_fills[1]["metadata"] = dict(tampered_fills[1]["metadata"])
    tampered_fills[1]["metadata"]["reference_price_source"] = "ask_price_1"
    tampered_v2["fills"] = tampered_fills

    tampered_artifacts = ShadowRunArtifacts(
        case=artifacts.case,
        engine_mode=artifacts.engine_mode,
        output_dir=artifacts.output_dir,
        manifest=artifacts.manifest,
        v1_result=artifacts.v1_result,
        v2_result=tampered_v2,
        shadow_diff=_build_shadow_diff(
            case=artifacts.case,
            v1_result=artifacts.v1_result,
            v2_result=tampered_v2,
        ),
    )

    manifest = _build_shadow_suite_manifest(
        case_ids=(artifacts.case.case_id,),
        engine_mode="v2_shadow",
        output_root=Path(tmp_path),
        runs=(tampered_artifacts,),
    )

    assert manifest["summary"]["case_status_counts"] == {"unexpected_diff_detected": 1}
    assert manifest["summary"]["comparison_status_counts"] == {"unexpected_diff_detected": 1}
    assert manifest["summary"]["intentional_divergence_status_counts"] == {"failed": 1}
    assert manifest["summary"]["unexpected_diff_total"] >= 1
    case_row = manifest["cases"][0]
    assert case_row["case_status"] == "unexpected_diff_detected"
    assert case_row["comparison_status"] == "unexpected_diff_detected"
    assert case_row["intentional_divergence_status"] == "failed"
    assert case_row["unexpected_bug_checks"] == [
        {
            "source": "intentional_divergence_explanation",
            "path": "fills[1].metadata.reference_price_source",
        }
    ]


def test_cli_selector_supports_v1_and_v2_modes(tmp_path) -> None:
    output_root = tmp_path / "selector"

    exit_code_v1 = main(
        [
            "--case",
            "legacy_next_open_hold",
            "--engine",
            "v1",
            "--output-dir",
            str(output_root),
        ]
    )
    assert exit_code_v1 == 0
    case_dir = output_root / "legacy_next_open_hold"
    assert (case_dir / "case_manifest.json").exists()
    assert (output_root / "shadow_suite_manifest.json").exists()
    assert (case_dir / "v1_result.json").exists()
    assert not (case_dir / "v2_result.json").exists()
    assert not (case_dir / "shadow_diff.json").exists()

    suite_manifest_v1 = json.loads((output_root / "shadow_suite_manifest.json").read_text(encoding="utf-8"))
    assert suite_manifest_v1["engine_mode"] == "v1"
    assert suite_manifest_v1["selected_case_ids"] == ["legacy_next_open_hold"]
    assert suite_manifest_v1["summary"]["case_status_counts"] == {"v1_formal_only": 1}
    assert suite_manifest_v1["summary"]["comparison_status_counts"] == {"not_run": 1}
    assert suite_manifest_v1["summary"]["intentional_divergence_status_counts"] == {"not_applicable": 1}
    assert suite_manifest_v1["cases"][0]["artifacts"]["v1_result"] == "legacy_next_open_hold/v1_result.json"
    assert suite_manifest_v1["cases"][0]["artifacts"]["v2_result"] is None
    assert suite_manifest_v1["cases"][0]["artifacts"]["shadow_diff"] is None
    assert suite_manifest_v1["cases"][0]["case_status"] == "v1_formal_only"
    assert suite_manifest_v1["cases"][0]["comparison_status"] == "not_run"
    assert suite_manifest_v1["cases"][0]["intentional_divergence_status"] == "not_applicable"

    exit_code_v2 = main(
        [
            "--case",
            "legacy_next_open_hold",
            "--engine",
            "v2",
            "--output-dir",
            str(output_root),
        ]
    )
    assert exit_code_v2 == 0
    assert (case_dir / "v2_result.json").exists()
    suite_manifest_v2 = json.loads((output_root / "shadow_suite_manifest.json").read_text(encoding="utf-8"))
    assert suite_manifest_v2["engine_mode"] == "v2"
    assert suite_manifest_v2["selected_case_ids"] == ["legacy_next_open_hold"]
    assert suite_manifest_v2["summary"]["case_status_counts"] == {"v2_only": 1}
    assert suite_manifest_v2["summary"]["comparison_status_counts"] == {"not_run": 1}
    assert suite_manifest_v2["cases"][0]["artifacts"]["v1_result"] is None
    assert suite_manifest_v2["cases"][0]["artifacts"]["v2_result"] == "legacy_next_open_hold/v2_result.json"
    assert suite_manifest_v2["cases"][0]["case_status"] == "v2_only"
    assert suite_manifest_v2["cases"][0]["comparison_status"] == "not_run"
