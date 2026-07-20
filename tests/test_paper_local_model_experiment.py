from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from tools import paper_local_model_experiment as local
from tools import paper_model_checkpoint_manifest as manifests
from tools import paper_q3_experiment as q3


GOOD_CODE = """\
import pandas as pd
from trading.signal_guardrails import finalize_signals, preprocess_ohlcv
def trade_function(df):
    df = preprocess_ohlcv(df.copy())
    df['score'] = 1.0
    cond = pd.Series(False, index=df.index).fillna(False)
    return finalize_signals(df, cond, cond)
"""


class FakeGenerator:
    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)

    def generate(self, prompt: str, *, seed: int):
        return self.responses.pop(0), {"seed": seed, "input_tokens": 1, "output_tokens": 1}


def _response(code: str = GOOD_CODE) -> str:
    return json.dumps({"strategy_name": "fixture", "hypothesis": "fixture", "code": code})


def _evaluator(code: str):
    return {
        "endpoint": "diagnostic",
        "source_sha256": hashlib.sha256(code.encode("utf-8")).hexdigest(),
        "passed": "PASS" in code,
        "static": {"syntax_ok": True, "security_ok": True, "domain_static_report": {"issues": []}},
        "runtime": {
            "checks": {
                "importability": {
                    "passed": "PASS" in code,
                    "error": None if "PASS" in code else {"message": "failed"},
                }
            }
        },
    }


def test_parse_structured_response_requires_exact_fields() -> None:
    parsed, error = local.parse_structured_response("prefix " + _response() + " suffix")
    assert not error and parsed["code"] == GOOD_CODE

    parsed, error = local.parse_structured_response(json.dumps({"code": GOOD_CODE}))
    assert parsed == {} and error


def test_one_shot_attempt_preserves_raw_response_and_report(tmp_path: Path) -> None:
    result = local.run_generation_attempt(
        attempt_dir=tmp_path / "a01",
        prompt="prompt",
        seed=7,
        generator=FakeGenerator([_response("PASS")]),
        model_id="model-a",
        model_manifest_sha256="a" * 64,
        evaluator=_evaluator,
    )

    assert result["usable_response"] is True
    assert result["diagnostic_report"]["passed"] is True
    assert (tmp_path / "a01" / "raw_response.txt").is_file()
    assert (tmp_path / "a01" / "attempt.json").is_file()


def test_bounded_repair_reuses_initial_source_and_stops_after_pass(tmp_path: Path) -> None:
    block = q3.Block(
        sequence=1,
        task_id="q01",
        replicate=1,
        order=q3.ONE_SHOT_ARMS,
    )
    initial_dir = q3._cell_dir(
        tmp_path,
        model_id="model-a",
        arm="contract_one_shot",
        task_id="q01",
        replicate=1,
    )
    initial = {
        "response": {"code": "FAIL"},
        "source_sha256": "b" * 64,
        "diagnostic_report": _evaluator("FAIL"),
    }
    local._write_json(initial_dir / "cell.json", initial)

    rows = local.run_bounded_repairs(
        blocks=[block],
        tasks=[{"id": "q01", "request": "request"}],
        output_root=tmp_path,
        model_id="model-a",
        model_manifest_sha256="a" * 64,
        generator=FakeGenerator([_response("PASS")]),
        maximum_repairs=2,
        evaluator=_evaluator,
    )

    assert rows == [
        {
            "block_id": "q01|r01",
            "task_id": "q01",
            "replicate": 1,
            "repairs_used": 1,
            "diagnostic_passed": True,
        }
    ]
    terminal = json.loads(
        (
            q3._cell_dir(
                tmp_path,
                model_id="model-a",
                arm=q3.REPAIR_ARM,
                task_id="q01",
                replicate=1,
            )
            / "cell.json"
        ).read_text(encoding="utf-8")
    )
    assert terminal["initial_source_sha256"] == "b" * 64
    assert terminal["final_source"] == "PASS"


def test_adapter_validates_checkpoint_files_path_and_decoding_settings(tmp_path: Path) -> None:
    checkpoint = tmp_path / "checkpoint"
    checkpoint.mkdir()
    (checkpoint / "config.json").write_text('{"model_type":"fixture"}', encoding="utf-8")
    (checkpoint / "tokenizer.json").write_text('{"version":"1"}', encoding="utf-8")
    (checkpoint / "model.safetensors").write_bytes(b"weights")
    settings = local.GenerationSettings()
    payload = manifests.build_manifest(
        model_id="org/fixture",
        checkpoint_path=checkpoint,
        requested_revision="main",
        max_new_tokens=settings.max_new_tokens,
        temperature=settings.temperature,
        top_p=settings.top_p,
        created_at_utc="2026-07-19T00:00:00+00:00",
        environment={"fixture": True},
    )
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")

    validated = local._validate_manifest(
        manifest_path,
        expected_model_id="org/fixture",
        expected_model_path=checkpoint,
        expected_decoding_settings=settings.as_manifest_payload(),
        verify_checkpoint_files=True,
    )
    assert validated["manifest_sha256"] == payload["manifest_sha256"]

    with pytest.raises(q3.ExperimentContractError, match="decoding settings"):
        local._validate_manifest(
            manifest_path,
            expected_model_id="org/fixture",
            expected_model_path=checkpoint,
            expected_decoding_settings=local.GenerationSettings(max_new_tokens=100).as_manifest_payload(),
            verify_checkpoint_files=True,
        )


def test_generation_settings_fail_closed_instead_of_clamping() -> None:
    with pytest.raises(manifests.CheckpointManifestError, match="max_new_tokens"):
        local.GenerationSettings(max_new_tokens=0)
    with pytest.raises(manifests.CheckpointManifestError, match="temperature"):
        local.GenerationSettings(temperature=float("nan"))


def _source_hash(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def _write_candidate(
    output_root: Path,
    *,
    block: q3.Block,
    arm: str,
    source: str,
    diagnostic_passed: bool = True,
) -> None:
    cell_dir = q3._cell_dir(
        output_root,
        model_id="model-a",
        arm=arm,
        task_id=block.task_id,
        replicate=block.replicate,
    )
    if arm == q3.REPAIR_ARM:
        payload = {
            "final_source": source,
            "final_source_sha256": _source_hash(source),
            "diagnostic_report": {
                "endpoint": "diagnostic",
                "source_sha256": _source_hash(source),
                "passed": diagnostic_passed,
            },
        }
    else:
        payload = {
            "response": {"code": source},
            "source_sha256": _source_hash(source),
            "diagnostic_report": {
                "endpoint": "diagnostic",
                "source_sha256": _source_hash(source),
                "passed": diagnostic_passed,
            },
        }
    local._write_json(cell_dir / "cell.json", payload)


def _confirmation_report(source: str, *, endpoint: str = "confirmation") -> dict[str, object]:
    return {
        "artifact_type": "paper_strategy_runtime_conformance",
        "schema_version": 3,
        "endpoint": endpoint,
        "source_sha256": _source_hash(source),
        "endpoint_passed": True,
        "passed": True,
        "runtime": {
            "endpoint": endpoint,
            "endpoint_passed": True,
            "passed": True,
            "endpoints": {endpoint: {"passed": True}},
        },
    }


def test_confirmation_phase_waits_for_all_candidates_and_deduplicates_sources(
    tmp_path: Path,
) -> None:
    block = q3.Block(sequence=1, task_id="q01", replicate=1, order=q3.ONE_SHOT_ARMS)
    _write_candidate(tmp_path, block=block, arm="interface_one_shot", source="SOURCE_A")
    _write_candidate(tmp_path, block=block, arm="contract_one_shot", source="SOURCE_B")
    _write_candidate(tmp_path, block=block, arm=q3.REPAIR_ARM, source="SOURCE_B")
    calls: list[str] = []

    def evaluator(source: str) -> dict[str, object]:
        calls.append(source)
        return _confirmation_report(source)

    rows = local.run_confirmation_schedule(
        blocks=[block],
        output_root=tmp_path,
        model_id="model-a",
        model_manifest_sha256="a" * 64,
        experiment_bindings={"protocol_file_sha256": "b" * 64},
        evaluator=evaluator,
    )

    assert len(rows) == 3
    assert calls == ["SOURCE_A", "SOURCE_B"]
    assert all(row["all_required_endpoints_passed"] for row in rows)
    contract_record = json.loads(
        (
            q3._cell_dir(
                tmp_path,
                model_id="model-a",
                arm="contract_one_shot",
                task_id="q01",
                replicate=1,
            )
            / "confirmation.json"
        ).read_text(encoding="utf-8")
    )
    repair_record = json.loads(
        (
            q3._cell_dir(
                tmp_path,
                model_id="model-a",
                arm=q3.REPAIR_ARM,
                task_id="q01",
                replicate=1,
            )
            / "confirmation.json"
        ).read_text(encoding="utf-8")
    )
    assert contract_record["confirmation_claim_path"] == repair_record["confirmation_claim_path"]

    repeated = local.run_confirmation_schedule(
        blocks=[block],
        output_root=tmp_path,
        model_id="model-a",
        model_manifest_sha256="a" * 64,
        experiment_bindings={"protocol_file_sha256": "b" * 64},
        evaluator=lambda _source: pytest.fail("frozen confirmation claim must be reused"),
    )
    assert repeated == rows


def test_confirmation_phase_makes_no_claim_until_every_terminal_exists(tmp_path: Path) -> None:
    block = q3.Block(sequence=1, task_id="q01", replicate=1, order=q3.ONE_SHOT_ARMS)
    _write_candidate(tmp_path, block=block, arm="interface_one_shot", source="SOURCE_A")
    calls: list[str] = []

    with pytest.raises(q3.ExperimentContractError, match="all terminal candidates must exist"):
        local.run_confirmation_schedule(
            blocks=[block],
            output_root=tmp_path,
            model_id="model-a",
            model_manifest_sha256="a" * 64,
            evaluator=lambda source: calls.append(source) or _confirmation_report(source),
        )
    assert calls == []
    assert not (tmp_path / "model-a" / "confirmation_claims").exists()


def test_confirmation_claim_fails_closed_on_endpoint_mismatch(tmp_path: Path) -> None:
    source = "SOURCE_A"
    claim = local.run_confirmation_claim(
        claim_dir=tmp_path / "claim",
        source=source,
        candidate_bindings=[
            {
                "arm": "interface_one_shot",
                "block_id": "q01|r01",
                "task_id": "q01",
                "replicate": 1,
                "terminal_sha256": "c" * 64,
            }
        ],
        model_id="model-a",
        model_manifest_sha256="a" * 64,
        experiment_bindings={},
        evaluator=lambda value: _confirmation_report(value, endpoint="diagnostic"),
    )

    assert claim["confirmation_passed"] is False
    assert claim["report_binding_errors"] == ["report endpoint is not confirmation"]
    assert (tmp_path / "claim" / "request.json").is_file()
    assert (tmp_path / "claim" / "report.json").is_file()
