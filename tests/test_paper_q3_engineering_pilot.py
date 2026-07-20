from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from tools import paper_local_model_experiment as local
from tools import paper_model_checkpoint_manifest as manifests
from tools import paper_q3_engineering_pilot as pilot
from tools import paper_q3_experiment as q3


class FakeGenerator:
    def __init__(self) -> None:
        self.calls = 0

    def generate(self, prompt: str, *, seed: int):
        self.calls += 1
        source = f"PASS_{self.calls}"
        return json.dumps({"strategy_name": "pilot", "hypothesis": "pilot", "code": source}), {
            "seed": seed
        }


def _hash(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def _report(source: str, endpoint: str) -> dict[str, object]:
    return {
        "endpoint": endpoint,
        "source_sha256": _hash(source),
        "passed": True,
        "runtime": {"checks": {}, "endpoints": {endpoint: {"passed": True}}},
        "static": {"syntax_ok": True, "security_ok": True, "domain_static_report": {"issues": []}},
    }


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def test_excluded_pilot_runs_chain_and_is_idempotent(tmp_path: Path) -> None:
    tasks_path = tmp_path / "tasks.json"
    _write_json(tasks_path, {"tasks": [{"id": "q01", "request": "formal"}]})
    protocol_path = tmp_path / "protocol.json"
    _write_json(
        protocol_path,
        {
            "task_design": {
                "task_sha256": q3._sha256_file(tasks_path),
                "planned_task_count": 1,
                "replicates_per_task": 2,
            },
            "model_policy": {"current_provider_calls_authorized": False},
        },
    )
    amendment_path = tmp_path / "amendment.json"
    amendment: dict[str, object] = {
        "artifact_type": "q3_confirmatory_protocol_amendment",
        "schema_version": 1,
        "status": "pending_required_bindings",
        "amends_protocol": {
            "path": protocol_path.resolve().relative_to(q3.ROOT.resolve()).as_posix(),
            "sha256": q3._sha256_file(protocol_path),
        },
        "authorization_scope": {
            "local_open_weight_model_runs_authorized": True,
            "opaque_remote_provider_calls_authorized": False,
        },
        "engineering_pilot": {
            "allowed_before_final_freeze": True,
            "formal_q3_task_ids_allowed": False,
        },
        "implementation_bindings": {},
    }
    amendment["amendment_sha256"] = q3._stable_hash(amendment)
    _write_json(amendment_path, amendment)

    checkpoint = tmp_path / "checkpoint"
    checkpoint.mkdir()
    _write_json(checkpoint / "config.json", {"model_type": "fixture"})
    _write_json(checkpoint / "tokenizer.json", {"version": "1"})
    (checkpoint / "model.safetensors").write_bytes(b"weights")
    settings = local.GenerationSettings()
    manifest = manifests.build_manifest(
        model_id="org/model",
        checkpoint_path=checkpoint,
        requested_revision="a" * 40,
        max_new_tokens=settings.max_new_tokens,
        temperature=settings.temperature,
        top_p=settings.top_p,
        created_at_utc="2026-07-19T00:00:00+00:00",
        environment={"fixture": True},
    )
    manifest_path = tmp_path / "manifest.json"
    _write_json(manifest_path, manifest)
    generator = FakeGenerator()

    summary = pilot.run_pilot(
        protocol_path=protocol_path,
        amendment_path=amendment_path,
        tasks_path=tasks_path,
        output_root=tmp_path / "output",
        model_path=checkpoint,
        model_id="org/model",
        model_manifest_path=manifest_path,
        settings=settings,
        generator=generator,
        diagnostic_evaluator=lambda source: _report(source, "diagnostic"),
        confirmation_evaluator=lambda source: _report(source, "confirmation"),
    )

    assert summary["status"] == "completed_excluded"
    assert summary["included_in_confirmatory_denominator"] is False
    assert len(summary["confirmation_rows"]) == 3
    assert generator.calls == 2
    repeated = pilot.run_pilot(
        protocol_path=protocol_path,
        amendment_path=amendment_path,
        tasks_path=tasks_path,
        output_root=tmp_path / "output",
        model_path=checkpoint,
        model_id="org/model",
        model_manifest_path=manifest_path,
        settings=settings,
        generator=pytest.fail,
        diagnostic_evaluator=lambda _source: pytest.fail("must not re-evaluate"),
        confirmation_evaluator=lambda _source: pytest.fail("must not re-evaluate"),
    )
    assert repeated == summary


def test_pilot_rejects_formal_task_overlap() -> None:
    amendment = {
        "engineering_pilot": {
            "allowed_before_final_freeze": True,
            "formal_q3_task_ids_allowed": False,
        }
    }
    with pytest.raises(q3.ExperimentContractError, match="overlaps"):
        pilot._assert_pilot_is_excluded(
            amendment=amendment,
            formal_tasks=[{"id": pilot.PILOT_TASK["id"], "request": "different"}],
        )
