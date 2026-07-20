from __future__ import annotations

import json
import sqlite3

import pytest

from core.research_campaign import (
    claim_holdout,
    complete_holdout,
    freeze_shortlist,
    get_campaign,
    initialize_campaign,
    record_attempt,
    register_candidate,
)
from tools import codex_campaign


pytestmark = pytest.mark.unit


def test_codex_campaign_cli_initializes_and_reports_status(tmp_path, capsys) -> None:
    db_path = tmp_path / "campaigns.sqlite3"

    rc = codex_campaign.main(
        [
            "--db",
            str(db_path),
            "init",
            "--campaign-id",
            "research-cli",
            "--max-candidates",
            "4",
            "--sealed-protocol-sha256",
            "1" * 64,
        ]
    )
    initialized = json.loads(capsys.readouterr().out)
    status_rc = codex_campaign.main(["--db", str(db_path), "status", "--campaign-id", "research-cli"])
    status = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert status_rc == 0
    assert initialized["max_candidates"] == 4
    assert status["status"] == "open"
    assert status["attempts"] == []


def test_codex_campaign_cli_computes_canonical_protocol_hash(tmp_path, capsys) -> None:
    protocol_path = tmp_path / "sealed.json"
    protocol_path.write_text(
        json.dumps(
            {
                "version": "sealed-v1",
                "description": "sealed",
                "promotion_target": "strategy_library.validated",
                "research_governance": {"role": "sealed_holdout"},
                "defaults": {"overrides": {"portfolio.engine": "legacy"}},
                "cases": [
                    {
                        "name": "sealed",
                        "description": "sealed",
                        "start_time": "20260102",
                        "end_time": "20260331",
                        "gate_required": True,
                        "overrides": {},
                    }
                ],
                "gates": [],
            }
        ),
        encoding="utf-8",
    )

    rc = codex_campaign.main(["protocol-hash", "--protocol", str(protocol_path)])
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert len(payload["protocol_sha256"]) == 64
    assert payload["protocol"] == str(protocol_path)


def test_campaign_enforces_candidate_budget_and_immutable_source(tmp_path) -> None:
    db_path = tmp_path / "campaigns.sqlite3"
    initialize_campaign(
        db_path,
        campaign_id="research-1",
        max_candidates=2,
        sealed_protocol_sha256="2" * 64,
        familywise_alpha=0.05,
    )

    first = register_candidate(
        db_path,
        campaign_id="research-1",
        candidate_id="candidate-a",
        source_sha256="a" * 64,
        module="strategy_library.generated.a",
    )
    same = register_candidate(
        db_path,
        campaign_id="research-1",
        candidate_id="candidate-a",
        source_sha256="a" * 64,
        module="strategy_library.generated.a",
    )

    assert first["candidate_count"] == 1
    assert same["candidate_count"] == 1
    with pytest.raises(ValueError, match="different source content"):
        register_candidate(
            db_path,
            campaign_id="research-1",
            candidate_id="candidate-a",
            source_sha256="b" * 64,
            module="strategy_library.generated.a",
        )
    with pytest.raises(ValueError, match="source content is already registered"):
        register_candidate(
            db_path,
            campaign_id="research-1",
            candidate_id="candidate-alias",
            source_sha256="a" * 64,
            module="strategy_library.generated.alias",
        )

    register_candidate(
        db_path,
        campaign_id="research-1",
        candidate_id="candidate-b",
        source_sha256="b" * 64,
        module="strategy_library.generated.b",
    )
    with pytest.raises(ValueError, match="budget exhausted"):
        register_candidate(
            db_path,
            campaign_id="research-1",
            candidate_id="candidate-c",
            source_sha256="c" * 64,
            module="strategy_library.generated.c",
        )

    record_attempt(
        db_path,
        campaign_id="research-1",
        candidate_id="candidate-a",
        source_sha256="a" * 64,
        phase="discovery",
        status="completed",
        run_ref="run-a",
        payload={"ok": True},
    )
    snapshot = get_campaign(db_path, campaign_id="research-1")
    assert snapshot["attempt_count"] == 1
    assert snapshot["attempts"][0]["payload"] == {"ok": True}
    with pytest.raises(ValueError, match="does not match registered"):
        record_attempt(
            db_path,
            campaign_id="research-1",
            candidate_id="candidate-a",
            source_sha256="f" * 64,
            phase="discovery",
            status="completed",
        )


def test_campaign_enforces_preregistered_research_contract(tmp_path) -> None:
    db_path = tmp_path / "campaigns.sqlite3"
    contract = {
        "schema_version": "codex-research-contract.v1",
        "window": {"start_time": "20240101", "end_time": "20251231"},
        "canonical_engine": "legacy",
    }
    initialized = initialize_campaign(
        db_path,
        campaign_id="contract-campaign",
        max_candidates=2,
        sealed_protocol_sha256="4" * 64,
        research_contract=contract,
    )

    assert initialized["research_contract"] == contract
    assert len(initialized["research_contract_sha256"]) == 64
    with pytest.raises(ValueError, match="does not match"):
        register_candidate(
            db_path,
            campaign_id="contract-campaign",
            candidate_id="candidate-a",
            source_sha256="a" * 64,
            module="strategy_library.generated.a",
            research_contract={**contract, "canonical_engine": "broker"},
        )
    registered = register_candidate(
        db_path,
        campaign_id="contract-campaign",
        candidate_id="candidate-a",
        source_sha256="a" * 64,
        module="strategy_library.generated.a",
        research_contract=contract,
    )
    assert registered["candidate_count"] == 1


def test_codex_campaign_cli_loads_research_contract(tmp_path, capsys) -> None:
    db_path = tmp_path / "campaigns.sqlite3"
    contract_path = tmp_path / "contract.json"
    contract_path.write_text(
        json.dumps({"canonical_engine": "legacy", "schema_version": "codex-research-contract.v1"}),
        encoding="utf-8",
    )

    rc = codex_campaign.main(
        [
            "--db",
            str(db_path),
            "init",
            "--campaign-id",
            "contract-cli",
            "--max-candidates",
            "2",
            "--sealed-protocol-sha256",
            "5" * 64,
            "--research-contract",
            str(contract_path),
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["research_contract"]["canonical_engine"] == "legacy"


def test_frozen_shortlist_allows_one_holdout_for_frozen_source(tmp_path) -> None:
    db_path = tmp_path / "campaigns.sqlite3"
    initialize_campaign(
        db_path,
        campaign_id="research-1",
        max_candidates=3,
        sealed_protocol_sha256="2" * 64,
    )
    register_candidate(
        db_path,
        campaign_id="research-1",
        candidate_id="candidate-a",
        source_sha256="a" * 64,
        module="strategy_library.generated.a",
    )
    register_candidate(
        db_path,
        campaign_id="research-1",
        candidate_id="candidate-b",
        source_sha256="b" * 64,
        module="strategy_library.generated.b",
    )
    frozen = freeze_shortlist(
        db_path,
        campaign_id="research-1",
        candidate_ids=["candidate-a"],
    )

    assert frozen["status"] == "frozen"
    with pytest.raises(ValueError, match="new candidates are not allowed"):
        register_candidate(
            db_path,
            campaign_id="research-1",
            candidate_id="candidate-c",
            source_sha256="c" * 64,
            module="strategy_library.generated.c",
        )
    with pytest.raises(ValueError, match="not in the frozen shortlist"):
        claim_holdout(
            db_path,
            campaign_id="research-1",
            candidate_id="candidate-b",
            source_sha256="b" * 64,
            protocol_sha256="2" * 64,
            validation_run_id="validation-b",
        )
    with pytest.raises(ValueError, match="pre-registered campaign hash"):
        claim_holdout(
            db_path,
            campaign_id="research-1",
            candidate_id="candidate-a",
            source_sha256="a" * 64,
            protocol_sha256="3" * 64,
            validation_run_id="validation-a-wrong-protocol",
        )
    with pytest.raises(ValueError, match="source changed"):
        claim_holdout(
            db_path,
            campaign_id="research-1",
            candidate_id="candidate-a",
            source_sha256="x" * 64,
            protocol_sha256="2" * 64,
            validation_run_id="validation-a-wrong",
        )

    claim_holdout(
        db_path,
        campaign_id="research-1",
        candidate_id="candidate-a",
        source_sha256="a" * 64,
        protocol_sha256="2" * 64,
        validation_run_id="validation-a",
    )
    claimed = get_campaign(db_path, campaign_id="research-1")
    assert claimed["holdout_evaluations"][0]["status"] == "claimed"
    with pytest.raises(ValueError, match="only once"):
        claim_holdout(
            db_path,
            campaign_id="research-1",
            candidate_id="candidate-a",
            source_sha256="a" * 64,
            protocol_sha256="2" * 64,
            validation_run_id="validation-a-again",
        )

    complete_holdout(
        db_path,
        campaign_id="research-1",
        candidate_id="candidate-a",
        decision="PASS",
    )
    snapshot = get_campaign(db_path, campaign_id="research-1")
    assert snapshot["holdout_evaluations"][0]["status"] == "completed"
    assert snapshot["holdout_evaluations"][0]["decision"] == "PASS"

    with sqlite3.connect(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM holdout_evaluations").fetchone()[0]
    assert count == 1
