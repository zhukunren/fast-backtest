from __future__ import annotations

import hashlib
import json
import math

import pytest

from tools._support.performance import rewrite_acceptance_final_returns as returns

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("value", [None, True, "1.5", float("nan"), float("inf")])
def test_final_return_requires_a_real_finite_number(value):
    with pytest.raises(ValueError, match="missing or non-finite"):
        returns._final_return({"metrics": {"final_net_value": value}})


def test_final_return_uses_the_standard_final_nav_minus_one():
    result = returns._final_return({"metrics": {"final_net_value": 1.25}})
    assert result["final_cumulative_return"] == 0.25
    assert result["final_cumulative_return_hex"] == (0.25).hex()


@pytest.mark.parametrize(
    "flags",
    [
        ["--require-architecture-evidence"],
        ["--financial-only"],
        ["--owners", "web:alpha"],
        ["--extend-case", "web:alpha:cold"],
    ],
)
def test_lightweight_cli_rejects_full_acceptance_claims_and_owner_subsets(flags):
    from tools.rewrite_acceptance import main

    with pytest.raises(SystemExit) as exc:
        main(
            [
                "--web-protocol",
                "protocol.json",
                "--baseline-root",
                "old",
                "--candidate-root",
                "new",
                "--final-returns-only",
                "--json-out",
                "report.json",
                *flags,
            ]
        )
    assert exc.value.code == 2


def _contract():
    return {
        "owners": [
            {
                "id": f"web:owner_{i:02}",
                "name": f"owner_{i:02}",
                "baseline": {"effective_window": {"start_time": "20240101", "end_time": "20261023"}},
                "candidate": {"effective_window": {"start_time": "20240101", "end_time": "20261023"}},
            }
            for i in range(29)
        ]
    }


@pytest.mark.parametrize("scenario", ["equal", "one_ulp_difference", "missing"])
def test_all_29_owners_are_compared_once_without_a_performance_claim(tmp_path, monkeypatch, scenario):
    protocol = _contract()
    path = tmp_path / "protocol.json"
    path.write_text(json.dumps(protocol), encoding="utf-8")
    monkeypatch.setattr(returns, "load_web_protocol", lambda _: protocol)
    monkeypatch.setattr(returns, "verify_source_snapshot", lambda *args: None)
    monkeypatch.setattr(returns, "_protocol_data_paths", lambda *args: {})
    calls = []

    def run(**kwargs):
        calls.append((kwargs["owner"]["id"], kwargs["side"]))
        value = 1.25
        if kwargs["side"] == "candidate" and kwargs["owner"]["id"] == "web:owner_00":
            if scenario == "one_ulp_difference":
                value = math.nextafter(value, math.inf)
            elif scenario == "missing":
                value = None
        return {
            "status": "completed",
            "final_net_value": value,
            "max_drawdown": 0.1 if kwargs["side"] == "baseline" else 0.9,
        }

    report = returns.capture_final_returns(
        tmp_path / "report.json",
        protocol_path=path,
        baseline_root=tmp_path / "old",
        candidate_root=tmp_path / "new",
        run_side=run,
    )
    assert len(calls) == 58
    assert report["performance_evaluated"] is False
    assert report["full_financial_equivalence_evaluated"] is False
    assert report["summary"]["total"] == 29
    if scenario == "equal":
        assert report["ok"] is True and report["summary"]["exact_equal"] == 29
    elif scenario == "one_ulp_difference":
        assert report["status"] == "FAIL" and report["summary"]["mismatched"] == 1
    else:
        assert report["status"] == "INCONCLUSIVE" and report["summary"]["incomplete"] == 1


def test_saved_results_require_matching_contract_and_payload_integrity(tmp_path, monkeypatch):
    owner = {"id": "web:alpha", "name": "alpha", "baseline": {"source_sha256": "source", "config_sha256": "config"}}
    protocol = {"owners": [owner]}
    monkeypatch.setattr(returns, "load_web_protocol", lambda _: protocol)
    root = tmp_path / "prior" / "paired_samples"
    prior_path = root.parent / "protocol/web29_protocol.json"
    prior_path.parent.mkdir(parents=True)
    prior_path.write_text(json.dumps(protocol), encoding="utf-8")
    sample = root / "cold/alpha/pair_000/baseline/sample.json"
    sample.parent.mkdir(parents=True)
    payload = {"metrics": {"final_net_value": 1.5}}
    payload_path = sample.with_name("financial_payload.json")
    payload_path.write_text(json.dumps(payload), encoding="utf-8")
    digest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    record = {
        "owner": "web:alpha",
        "side": "baseline",
        "status": "completed",
        "protocol_sha256": returns._sha256_file(prior_path),
        "source_identity": {"actual_source_sha256": "source", "config_sha256": "config", "import_isolation_ok": True},
        "financial_payload_path": str(payload_path),
        "financial_digest": digest,
    }
    sample.write_text(json.dumps(record), encoding="utf-8")
    # This helper needs only the cached contract shape; source validation is
    # performed by the outer real acceptance runner.
    result = returns._reuse_side(protocol, owner, "baseline", [root])
    assert result["final_cumulative_return"] == 0.5
    payload_path.write_text('{"metrics":{"final_net_value":9}}', encoding="utf-8")
    with pytest.raises(ValueError, match="integrity failure"):
        returns._reuse_side(protocol, owner, "baseline", [root])


def test_resume_reuses_only_the_matching_completed_side(tmp_path):
    owner = {
        "id": "web:alpha",
        "name": "alpha",
        "baseline": {
            "source_sha256": "source",
            "config_sha256": "config",
            "effective_window": {"start_time": "20240101"},
        },
    }
    path = tmp_path / "alpha/baseline/worker_result.json"
    path.parent.mkdir(parents=True)
    capture = {
        "status": "completed",
        "scope": "final_cumulative_return_only",
        "import_isolation_ok": True,
        **returns._final_return({"metrics": {"final_net_value": 1.5}}),
        "performance_evaluated": False,
    }
    path.write_text(json.dumps(capture), encoding="utf-8")
    result = {
        **capture,
        "origin": "new_return_only_backtest",
        "evidence": [str(path.resolve())],
        "source_identity": {"actual_source_sha256": "source", "config_sha256": "config"},
        "capture_sha256": returns._sha256_file(path),
    }
    report = {
        "report_kind": "web29_final_return_acceptance",
        "scope": "final_cumulative_return_only",
        "protocol_sha256": "protocol",
        "owners": [
            {
                "owner": owner["id"],
                "name": owner["name"],
                "window": owner["baseline"]["effective_window"],
                "baseline": result,
                "candidate": {"status": "deferred_resource"},
            }
        ],
    }
    kwargs = dict(protocol_hash="protocol", owner=owner, output_root=tmp_path)
    resumed = returns._reuse_checkpoint(report, side="baseline", **kwargs)
    assert resumed["resumed_completed_side"] is True
    assert returns._reuse_checkpoint(report, side="candidate", **kwargs) is None
    capture["final_net_value"] = 9
    path.write_text(json.dumps(capture), encoding="utf-8")
    with pytest.raises(ValueError, match="payload mismatch"):
        returns._reuse_checkpoint(report, side="baseline", **kwargs)
