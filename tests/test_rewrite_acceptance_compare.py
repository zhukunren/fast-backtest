from __future__ import annotations

from tools.rewrite_acceptance_compare import compare_reports


def _reports(*, status: str = "completed", candidate_value: float = 1.0) -> tuple[dict, dict]:
    common = {
        "protocol_id": "web27-test",
        "selected_owner_ids": ["web:alpha"],
    }
    payload = {
        "frame": {
            "__dataframe__": True,
            "columns": ["trade_date", "stock_code", "sum_net_value"],
            "dtypes": ["str", "str", "float64"],
            "index": [0],
            "rows": [
                {
                    "trade_date": "2024-01-02",
                    "stock_code": "AAA.SZ",
                    "sum_net_value": 1.0,
                }
            ],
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

    result = compare_reports(
        baseline,
        candidate,
        paired_runs=1,
        require_all_owners=True,
        expected_owners=["web:alpha"],
    )

    assert result["status"] == "FAIL"
    finding = next(item for item in result["findings"] if item["code"] == "financial_digest_mismatch")
    assert finding["difference"]["location"]["trade_date"] == "2024-01-02"
    assert finding["difference"]["location"]["stock_code"] == "AAA.SZ"
    assert finding["difference"]["location"]["field"] == "sum_net_value"


def test_compare_web_reports_allows_stable_no_signal_but_rejects_failed_owner() -> None:
    baseline, candidate = _reports(status="no_signal")
    result = compare_reports(
        baseline,
        candidate,
        paired_runs=1,
        require_all_owners=True,
        expected_owners=["web:alpha"],
    )
    assert result["status"] == "PASS"

    failed_baseline, failed_candidate = _reports(status="failed")
    failed = compare_reports(
        failed_baseline,
        failed_candidate,
        paired_runs=1,
        require_all_owners=True,
        expected_owners=["web:alpha"],
    )
    assert failed["status"] == "FAIL"
    assert any(item["code"] == "owner_execution_failed" for item in failed["findings"])


def test_compare_web_reports_does_not_measure_deferred_or_failed_timing() -> None:
    baseline, candidate = _reports()
    for report in (baseline, candidate):
        case = report["owners"]["web:alpha"]["cases"]["warm"]
        case["status"] = "deferred_resource"
        case["performance"] = {
            "wall_sec_samples": [0.10],
        }

    result = compare_reports(
        baseline,
        candidate,
        paired_runs=1,
        require_all_owners=True,
        expected_owners=["web:alpha"],
    )

    assert result["status"] == "INCONCLUSIVE"
    assert result["performance"]["status"] == "not_provided"
    assert not any(
        item["code"] == "candidate_performance_regression"
        for item in result["findings"]
    )
