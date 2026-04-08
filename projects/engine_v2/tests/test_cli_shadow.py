from __future__ import annotations

import json

import pytest

from engine_v2.adapters.cli import list_shadow_case_ids, main, run_shadow_case


pytestmark = pytest.mark.unit


def test_shadow_case_registry_is_stable() -> None:
    assert list_shadow_case_ids() == (
        "legacy_next_open_hold",
        "legacy_next_open_round_trip",
    )


@pytest.mark.parametrize(
    "case_id",
    (
        "legacy_next_open_hold",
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
    v2_result = json.loads((case_dir / "v2_result.json").read_text(encoding="utf-8"))
    assert diff["case_id"] == case_id
    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["category"] == "expected_parity"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "expected_parity"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "not_yet_supported"
    assert diff["sections"]["fills"]["category"] == "not_yet_supported"
    assert diff["sections"]["rejections"]["category"] == "not_yet_supported"
    assert diff["sections"]["ledger"]["category"] == "not_yet_supported"
    assert "execution_replay" in v2_result
    assert "broker_report" in v2_result
    assert len(v2_result["execution_replay"]) >= 1
    assert len(v2_result["broker_report"]) >= 1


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
    assert (case_dir / "v1_result.json").exists()
    assert not (case_dir / "v2_result.json").exists()
    assert not (case_dir / "shadow_diff.json").exists()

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
