from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from core.exceptions import ValidationError
from core.external_validation import EXPECTED_ENGINE_IDS, external_validation_json_schema, validate_external_validation_report
from tools import validate_external_validation_report as validator_cli


pytestmark = [pytest.mark.unit, pytest.mark.external_evidence]


def _valid_payload(*, trusted_external: bool = False) -> dict[str, object]:
    engines = sorted(EXPECTED_ENGINE_IDS, key=str.casefold)
    return {
        "schema_version": 1,
        "status": "deferred_external_data",
        "status_detail": "Synthetic dry-run only; trusted provider evidence is not available.",
        "candidate_commit": "a" * 40,
        "config_sha256": "b" * 64,
        "market_snapshot": {
            "provider": "synthetic-fixture",
            "snapshot_id": "qi-60-minimal",
            "market": "A-share",
            "date_start": "2025-01-02",
            "date_end": "2025-01-03",
            "adjustment": "pre-adjusted",
            "timezone": "Asia/Shanghai",
            "schema_id": "ohlcv-v1",
            "sha256": "c" * 64,
            "size_bytes": 128,
            "row_count": 10,
            "trusted_external": trusted_external,
        },
        "engine_comparisons": [
            {
                "engine_id": engine_id,
                "baseline_engine_id": "legacy",
                "final_net_value": 1.0,
                "trade_count": 0,
                "net_value_max_abs_diff": 0.0,
                "fill_count_diff": 0,
                "allowed_difference_reasons": [],
            }
            for engine_id in engines
        ],
        "broker_reconciliation": {
            "order_count": 0,
            "fill_count": 0,
            "rejected_order_count": 0,
            "cancelled_order_count": 0,
            "fee_total": 0.0,
            "fee_max_abs_diff": 0.0,
            "trading_calendar_basis": "synthetic-bday-calendar",
            "price_basis": "synthetic-daily-open-close",
        },
        "resource_measurements": [
            {
                "engine_id": engine_id,
                "repetitions": 2,
                "elapsed_seconds": [0.01, 0.01],
                "peak_rss_mib": [64.0, 64.0],
                "aggregate": "median",
            }
            for engine_id in engines
        ],
    }


def test_synthetic_external_validation_dry_run_is_deferred_and_deterministic() -> None:
    payload = _valid_payload()

    first = validate_external_validation_report(payload)
    second = validate_external_validation_report(copy.deepcopy(payload))

    assert first == second
    assert first.status == "deferred_external_data"
    assert first.market_snapshot.trusted_external is False
    assert {item.engine_id for item in first.engine_comparisons} == EXPECTED_ENGINE_IDS


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda payload: payload["market_snapshot"].update(provider=""), "provider"),
        (lambda payload: payload["market_snapshot"].update(sha256="bad"), "sha256"),
        (
            lambda payload: payload["market_snapshot"].update(
                date_start="2025-02-01", date_end="2025-01-01"
            ),
            "date_start",
        ),
        (lambda payload: payload.update(candidate_commit="working-tree"), "candidate_commit"),
    ],
)
def test_external_validation_identity_fields_fail_closed(mutate, message: str) -> None:
    payload = _valid_payload()
    mutate(payload)

    with pytest.raises(ValidationError, match=message):
        validate_external_validation_report(payload)


def test_synthetic_input_cannot_claim_completed_external_validation() -> None:
    payload = _valid_payload()
    payload["status"] = "completed_offline_engineering_evidence"

    with pytest.raises(ValidationError, match="cannot complete external validation"):
        validate_external_validation_report(payload)


def test_engine_comparison_rejects_non_finite_values() -> None:
    payload = _valid_payload()
    payload["engine_comparisons"][0]["final_net_value"] = float("inf")

    with pytest.raises(ValidationError, match="engine comparison values must be finite"):
        validate_external_validation_report(payload)


def test_engine_and_resource_matrices_require_each_builtin_engine_once() -> None:
    payload = _valid_payload()
    payload["engine_comparisons"] = payload["engine_comparisons"][:-1]

    with pytest.raises(ValidationError, match="each built-in engine exactly once"):
        validate_external_validation_report(payload)

    payload = _valid_payload()
    payload["resource_measurements"][0]["repetitions"] = 3
    with pytest.raises(ValidationError, match="lengths must equal repetitions"):
        validate_external_validation_report(payload)


def test_external_validation_schema_and_cli_accept_synthetic_dry_run(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    schema = external_validation_json_schema()
    assert schema["title"] == "ExternalValidationReport"
    assert set(schema["required"]) >= {
        "candidate_commit",
        "market_snapshot",
        "engine_comparisons",
        "broker_reconciliation",
        "resource_measurements",
    }

    report_path = tmp_path / "report.json"
    schema_path = tmp_path / "schema.json"
    report_path.write_text(json.dumps(_valid_payload()), encoding="utf-8")

    assert validator_cli.main([str(report_path), "--schema-out", str(schema_path)]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output == {
        "candidate_commit": "a" * 40,
        "ok": True,
        "status": "deferred_external_data",
        "trusted_external": False,
    }
    assert json.loads(schema_path.read_text(encoding="utf-8"))["title"] == "ExternalValidationReport"
