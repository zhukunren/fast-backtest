from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from tools.rewrite_acceptance import main
from tools.rewrite_acceptance_compare import compare_reports
from tools.rewrite_acceptance_compare_support import PERFORMANCE_FIELDS


def _reports(*, status: str = "completed", candidate_value: float = 1.0) -> tuple[dict, dict]:
    common = {"protocol_id": "web27-test", "selected_owner_ids": ["web:alpha"]}
    payload = {
        "frame": {
            "__dataframe__": True,
            "columns": ["trade_date", "stock_code", "sum_net_value"],
            "dtypes": ["str", "str", "float64"],
            "index": [0],
            "rows": [{"trade_date": "2024-01-02", "stock_code": "AAA.SZ", "sum_net_value": 1.0}],
        }
    }
    record = {
        "owner": "web:alpha",
        "cases": {
            "warm": {
                "status": status,
                "financial_digest": "digest-a",
                "financial_digest_samples": ["digest-a"],
                "digest_stable": True,
                "financial_payload": payload,
            }
        },
    }
    baseline = {
        "report_kind": "web27_rewrite_acceptance",
        "schema_version": 1,
        "comparison_identity": common,
        "workload": {"cases": ["warm"]},
        "owners": {"web:alpha": record},
    }
    candidate = {
        **baseline,
        "owners": {
            "web:alpha": {
                **record,
                "cases": {
                    "warm": {
                        **record["cases"]["warm"],
                        "financial_payload": {
                            **payload,
                            "frame": {
                                **payload["frame"],
                                "rows": [{**payload["frame"]["rows"][0], "sum_net_value": candidate_value}],
                            },
                        },
                    }
                },
            }
        },
    }
    return baseline, candidate


def test_compare_web_reports_locates_first_date_stock_and_field_difference() -> None:
    baseline, candidate = _reports(candidate_value=1.1)
    candidate["owners"]["web:alpha"]["cases"]["warm"]["financial_digest"] = "digest-b"

    result = compare_reports(baseline, candidate, paired_runs=1, require_all_owners=True, expected_owners=["web:alpha"])

    assert result["status"] == "FAIL"
    finding = next(item for item in result["findings"] if item["code"] == "financial_digest_mismatch")
    assert finding["difference"]["location"]["trade_date"] == "2024-01-02"
    assert finding["difference"]["location"]["stock_code"] == "AAA.SZ"
    assert finding["difference"]["location"]["field"] == "sum_net_value"


def test_compare_web_reports_allows_stable_no_signal_but_rejects_failed_owner() -> None:
    baseline, candidate = _reports(status="no_signal")
    result = compare_reports(baseline, candidate, paired_runs=1, require_all_owners=True, expected_owners=["web:alpha"])
    assert result["status"] == "PASS"

    failed_baseline, failed_candidate = _reports(status="failed")
    failed = compare_reports(
        failed_baseline, failed_candidate, paired_runs=1, require_all_owners=True, expected_owners=["web:alpha"]
    )
    assert failed["status"] == "FAIL"
    assert any(item["code"] == "owner_execution_failed" for item in failed["findings"])


def test_compare_web_reports_does_not_measure_deferred_or_failed_timing() -> None:
    baseline, candidate = _reports()
    for report in (baseline, candidate):
        case = report["owners"]["web:alpha"]["cases"]["warm"]
        case["status"] = "deferred_resource"
        case["performance"] = {"wall_sec_samples": [0.10]}

    result = compare_reports(baseline, candidate, paired_runs=1, require_all_owners=True, expected_owners=["web:alpha"])

    assert result["status"] == "INCONCLUSIVE"
    assert result["performance"]["status"] == "not_provided"
    assert not any(item["code"] == "candidate_performance_regression" for item in result["findings"])
    assert result["architecture_decision"]["status"] == "DEFER"


def _measured_reports() -> tuple[dict, dict]:
    baseline, candidate = _reports()
    for side, report in (("baseline", baseline), ("candidate", candidate)):
        case = report["owners"]["web:alpha"]["cases"]["warm"]
        case["performance"] = {
            **{field: [10.0, 12.0] for field in PERFORMANCE_FIELDS},
            "stage_timings_sec_samples": {"engine_run": [4.0, 6.0], "web_export": [1.0, 1.0]},
            "sample_order": [{"side": side, "pair_index": index} for index in range(2)],
        }
    return baseline, candidate


def _compare(baseline: dict, candidate: dict) -> dict:
    return compare_reports(baseline, candidate, paired_runs=2, require_all_owners=True, expected_owners=["web:alpha"])


def test_complete_evidence_accepts_architecture_and_keeps_stage_deltas() -> None:
    baseline, candidate = _measured_reports()
    result = _compare(baseline, candidate)
    assert result["status"] == "PASS"
    assert result["architecture_decision"]["status"] == "ACCEPT"
    assert result["architecture_decision"]["stage_timings_additive"] is False
    engine = result["performance"]["stage_analysis"]["cases"][0]["stages"]["engine_run"]
    assert engine["paired_deltas_sec"] == [0.0, 0.0]


def test_overall_regression_blocks_and_ranks_stage_investigations() -> None:
    baseline, candidate = _measured_reports()
    performance = candidate["owners"]["web:alpha"]["cases"]["warm"]["performance"]
    performance["backtest_wall_sec_samples"] = [20.0, 24.0]
    performance["stage_timings_sec_samples"] = {"engine_run": [10.0, 14.0], "web_export": [2.0, 3.0]}
    result = _compare(baseline, candidate)
    assert result["status"] == "FAIL"
    decision = result["architecture_decision"]
    assert decision["status"] == "BLOCK"
    assert [item["stage"] for item in decision["investigation_priorities"]] == ["engine_run", "web_export"]
    assert decision["investigation_priorities"][0]["paired_deltas_sec"] == [6.0, 8.0]


@pytest.mark.parametrize(
    "stage_values",
    [
        None,
        {},
        {"engine_run": [4.0]},
        {"engine_run": [4.0, None]},
        {"engine_run": [4.0, True]},
        {"engine_run": [4.0, float("nan")]},
        {"engine_run": [4.0, 6.0], "extra": [1.0, 1.0]},
    ],
)
def test_missing_or_invalid_stage_evidence_defers_architecture(stage_values: object) -> None:
    baseline, candidate = _measured_reports()
    candidate["owners"]["web:alpha"]["cases"]["warm"]["performance"]["stage_timings_sec_samples"] = stage_values
    result = _compare(baseline, candidate)
    assert result["status"] == "PASS"
    assert result["architecture_decision"]["status"] == "DEFER"


def test_stage_regression_can_be_a_tradeoff_when_total_and_memory_pass() -> None:
    baseline, candidate = _measured_reports()
    candidate["owners"]["web:alpha"]["cases"]["warm"]["performance"]["stage_timings_sec_samples"]["web_export"] = [
        2.0,
        2.0,
    ]
    result = _compare(baseline, candidate)
    assert result["architecture_decision"]["status"] == "ACCEPT"
    assert result["architecture_decision"]["investigation_priorities"][0]["stage"] == "web_export"


def test_zero_stage_baseline_has_no_infinite_ratio() -> None:
    baseline, candidate = _measured_reports()
    for report in (baseline, candidate):
        report["owners"]["web:alpha"]["cases"]["warm"]["performance"]["stage_timings_sec_samples"]["web_export"] = [
            0.0,
            0.0,
        ]
    result = _compare(baseline, candidate)
    stage = result["performance"]["stage_analysis"]["cases"][0]["stages"]["web_export"]
    assert stage["ratio"] is None
    assert stage["regressed"] is False
    json.dumps(result, allow_nan=False)


def test_financial_mismatch_blocks_even_with_complete_performance() -> None:
    baseline, candidate = _measured_reports()
    candidate["owners"]["web:alpha"]["cases"]["warm"]["financial_digest"] = "different"
    assert _compare(baseline, candidate)["architecture_decision"]["status"] == "BLOCK"


@pytest.mark.parametrize(
    "order",
    [
        [{"side": "candidate", "pair_index": 1}, {"side": "candidate", "pair_index": 0}],
        [{"side": "candidate", "pair_index": 0}, {"side": "candidate", "pair_index": 0}],
        [{"side": "baseline", "pair_index": 0}, {"side": "baseline", "pair_index": 1}],
        [{"side": "candidate", "pair_index": True}, {"side": "candidate", "pair_index": 0}],
        None,
    ],
)
def test_misaligned_pairs_defer_without_claiming_paired_deltas(order: object) -> None:
    baseline, candidate = _measured_reports()
    candidate["owners"]["web:alpha"]["cases"]["warm"]["performance"]["sample_order"] = order
    result = _compare(baseline, candidate)
    assert result["status"] == "INCONCLUSIVE"
    assert result["architecture_decision"]["status"] == "DEFER"
    assert result["performance"]["stage_analysis"]["cases"][0]["stages"] == {}


def test_cold_and_warm_stay_separate_and_unmeasured_cases_defer() -> None:
    baseline, candidate = _measured_reports()
    for report in (baseline, candidate):
        cases = report["owners"]["web:alpha"]["cases"]
        cases["cold"] = deepcopy(cases["warm"])
        cases["cold"]["performance"]["stage_timings_sec_samples"]["engine_run"] = [8.0, 10.0]
    candidate["owners"]["web:alpha"]["cases"]["cold"]["performance"]["stage_timings_sec_samples"]["engine_run"] = [
        9.0,
        11.0,
    ]
    result = _compare(baseline, candidate)
    assert len(result["performance"]["stage_analysis"]["cases"]) == 2
    assert result["architecture_decision"]["investigation_priorities"][0]["case"] == "cold"
    for report in (baseline, candidate):
        del report["owners"]["web:alpha"]["cases"]["cold"]["performance"]
    assert _compare(baseline, candidate)["architecture_decision"]["status"] == "DEFER"


def test_cli_can_require_architecture_evidence_without_changing_default_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    baseline, candidate = _measured_reports()
    paths = [tmp_path / "baseline.json", tmp_path / "candidate.json"]
    arguments = ["--baseline", str(paths[0]), "--candidate", str(paths[1]), "--paired-runs", "2"]
    for path, report in zip(paths, (baseline, candidate)):
        path.write_text(json.dumps(report), encoding="utf-8")
    assert main([*arguments, "--require-architecture-evidence"]) == 0
    assert "ARCHITECTURE ACCEPT" in capsys.readouterr().out
    del candidate["owners"]["web:alpha"]["cases"]["warm"]["performance"]["stage_timings_sec_samples"]
    paths[1].write_text(json.dumps(candidate), encoding="utf-8")
    assert main(arguments) == 0
    assert main([*arguments, "--require-architecture-evidence"]) == 2
    assert "ARCHITECTURE DEFER" in capsys.readouterr().out
