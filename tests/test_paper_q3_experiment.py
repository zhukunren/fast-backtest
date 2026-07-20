from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools import paper_model_checkpoint_manifest as manifests
import tools.paper_q3_experiment as q3


def _tasks(count: int = 4) -> list[dict[str, str]]:
    return [
        {"id": f"q{index:02d}", "request": f"request {index}", "category": "test"}
        for index in range(1, count + 1)
    ]


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _relative_to_root(path: Path) -> str:
    return path.resolve().relative_to(q3.ROOT.resolve()).as_posix()


def _amendment_payload(
    *,
    protocol_path: Path,
    status: str,
    ready: bool,
    bindings: dict[str, dict[str, object]],
    campaigns: list[dict[str, object]],
) -> dict[str, object]:
    blockers = [] if ready else ["implementation_bindings", "model_campaigns"]
    payload: dict[str, object] = {
        "artifact_type": "q3_confirmatory_protocol_amendment",
        "schema_version": 1,
        "amendment_id": "test-amendment",
        "status": status,
        "amends_protocol": {
            "path": _relative_to_root(protocol_path),
            "sha256": q3._sha256_file(protocol_path),
        },
        "authorization_scope": {
            "local_open_weight_model_runs_authorized": True,
            "opaque_remote_provider_calls_authorized": False,
        },
        "analysis_plan_binding": (
            _bound_artifact(protocol_path)
            if ready
            else {"path": "paper/control_plane/q3_analysis_plan.json", "sha256": None, "status": "pending"}
        ),
        "endpoint_amendment": {
            "task_specific_semantic_endpoint": {
                "status": "frozen_rubric" if ready else "pending_frozen_rubric"
            }
        },
        "engineering_pilot": {"status": "completed_excluded" if ready else "pending"},
        "implementation_bindings": bindings,
        "model_campaigns": campaigns,
        "model_load_settings": manifests.model_load_settings_payload(),
        "planned_schedule": {
            "path": _relative_to_root(protocol_path.parent / "schedule.json"),
            "seed": 7,
            "status": "not_created",
        },
        "execution_freeze_gate": {
            "ready_for_schedule": ready,
            "formal_model_generation_allowed": ready,
            "blocking_fields": blockers,
        },
    }
    payload["amendment_sha256"] = q3._stable_hash(payload)
    return payload


def _protocol_fixture(tmp_path: Path) -> tuple[Path, Path]:
    tasks_path = tmp_path / "tasks.json"
    _write_json(tasks_path, {"tasks": _tasks(2)})
    protocol_path = tmp_path / "protocol.json"
    _write_json(
        protocol_path,
        {
            "task_design": {
                "task_sha256": q3._sha256_file(tasks_path),
                "planned_task_count": 2,
                "replicates_per_task": 2,
            },
            "model_policy": {
                "current_provider_calls_authorized": False,
                "minimum_identifiable_model_families_for_primary_submission": 2,
            },
        },
    )
    return protocol_path, tasks_path


def _bound_artifact(path: Path) -> dict[str, object]:
    return {
        "path": _relative_to_root(path),
        "sha256": q3._sha256_file(path),
        "status": "bound",
    }


def test_counterbalanced_schedule_is_seeded_and_balanced_within_every_task() -> None:
    first = q3.generate_counterbalanced_schedule(_tasks(), replicates=2, seed=7)
    second = q3.generate_counterbalanced_schedule(_tasks(), replicates=2, seed=7)

    assert first == second
    assert [block.sequence for block in first] == list(range(1, 9))
    for task in _tasks():
        orders = {block.order for block in first if block.task_id == task["id"]}
        assert orders == {q3.ONE_SHOT_ARMS, tuple(reversed(q3.ONE_SHOT_ARMS))}


def test_prompt_gives_both_arms_the_same_real_v1_interface() -> None:
    task = _tasks(1)[0]
    interface = q3.build_prompt(task, arm="interface_one_shot")
    contract = q3.build_prompt(task, arm="contract_one_shot")

    exact_import = "from trading.signal_guardrails import finalize_signals, preprocess_ohlcv"
    exact_binding = "Strategy = create_strategy_class"
    assert exact_import in interface and exact_import in contract
    assert exact_binding in interface and exact_binding in contract
    assert "strategy_name" in interface and 'sort_spec=["-score"]' in interface
    assert "must parse with json.loads" in interface
    assert "triple-quoted strings" in interface
    assert "receives no format-repair attempt" in contract
    assert "negative periods" not in interface
    assert "negative periods" in contract


def test_run_cell_preserves_transport_attempt_and_does_not_retry_usable_timeout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []

    def fake_attempt(**kwargs):
        attempt_dir = kwargs["attempt_dir"]
        attempt_dir.mkdir(parents=True)
        result = {
            "started_at_utc": "2026-07-19T00:00:00+00:00",
            "finished_at_utc": "2026-07-19T00:00:01+00:00",
            "returncode": 124,
            "timed_out": True,
            "transport_failure": True,
            "usable_response": True,
            "response": {"code": "def trade_function(df): return df.copy()"},
            "evaluation": {"full_conformance": False},
        }
        (attempt_dir / "attempt.json").write_text(json.dumps(result), encoding="utf-8")
        calls.append(attempt_dir)
        return result

    monkeypatch.setattr(q3, "run_attempt", fake_attempt)
    terminal = q3.run_cell(
        cell_dir=tmp_path / "cell",
        prompt="prompt",
        schema=tmp_path / "schema.json",
        workspace=tmp_path / "workspace",
        model="model",
        provider_type="provider",
        timeout_sec=1,
        transport_retries=1,
    )

    assert terminal["attempt_count"] == 1
    assert terminal["selected_attempt"] == 1
    assert terminal["first_attempt_cli_success"] is False
    assert len(calls) == 1


def test_run_cell_retries_only_transport_failure_without_usable_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outcomes = [
        {
            "returncode": 1,
            "timed_out": False,
            "transport_failure": True,
            "usable_response": False,
            "response": {},
            "evaluation": {},
        },
        {
            "returncode": 0,
            "timed_out": False,
            "transport_failure": False,
            "usable_response": True,
            "response": {"code": "def trade_function(df): return df.copy()"},
            "evaluation": {"full_conformance": True},
        },
    ]

    def fake_attempt(**kwargs):
        attempt_dir = kwargs["attempt_dir"]
        attempt_dir.mkdir(parents=True)
        payload = {
            "started_at_utc": "2026-07-19T00:00:00+00:00",
            "finished_at_utc": "2026-07-19T00:00:01+00:00",
            **outcomes.pop(0),
        }
        (attempt_dir / "attempt.json").write_text(json.dumps(payload), encoding="utf-8")
        return payload

    monkeypatch.setattr(q3, "run_attempt", fake_attempt)
    terminal = q3.run_cell(
        cell_dir=tmp_path / "cell",
        prompt="prompt",
        schema=tmp_path / "schema.json",
        workspace=tmp_path / "workspace",
        model="model",
        provider_type="provider",
        timeout_sec=1,
        transport_retries=1,
    )

    assert terminal["attempt_count"] == 2
    assert terminal["selected_attempt"] == 2
    assert terminal["first_attempt_usable"] is False
    assert terminal["usable_terminal_record"] is True


def test_existing_attempt_without_terminal_record_fails_closed(tmp_path: Path) -> None:
    stale = tmp_path / "cell" / "attempts" / "a01"
    stale.mkdir(parents=True)

    with pytest.raises(q3.ExperimentContractError, match="manual audit"):
        q3.run_cell(
            cell_dir=tmp_path / "cell",
            prompt="prompt",
            schema=tmp_path / "schema.json",
            workspace=tmp_path / "workspace",
            model="model",
            provider_type="provider",
            timeout_sec=1,
            transport_retries=1,
        )


def test_pending_amendment_preserves_remote_denial_and_blocks_schedule(tmp_path: Path) -> None:
    protocol_path, tasks_path = _protocol_fixture(tmp_path)
    amendment_path = tmp_path / "amendment.json"
    bindings = {
        binding_id: {"path": path, "sha256": None, "status": "pending"}
        for binding_id, path in {
            "experiment_runner": "tools/paper_q3_experiment.py",
            "runtime_oracle": "tools/paper_runtime_conformance.py",
            "local_model_adapter": "tools/paper_local_model_experiment.py",
            "checkpoint_manifest_generator": "tools/paper_model_checkpoint_manifest.py",
        }.items()
    }
    _write_json(
        amendment_path,
        _amendment_payload(
            protocol_path=protocol_path,
            status="pending_required_bindings",
            ready=False,
            bindings=bindings,
            campaigns=[],
        ),
    )

    amendment = q3.load_protocol_amendment(amendment_path, protocol_path=protocol_path)
    q3.assert_execution_authorized(amendment, execution_kind="local_open_weight")
    with pytest.raises(q3.ExperimentContractError, match="not authorized"):
        q3.assert_execution_authorized(amendment, execution_kind="opaque_remote_provider")
    with pytest.raises(q3.ExperimentContractError, match="not frozen"):
        q3.write_schedule(
            tmp_path / "schedule.json",
            protocol_path=protocol_path,
            amendment_path=amendment_path,
            tasks_path=tasks_path,
        )
    assert not (tmp_path / "schedule.json").exists()


def test_schedule_binds_ready_amendment_and_rejects_later_amendment_change(tmp_path: Path) -> None:
    protocol_path, tasks_path = _protocol_fixture(tmp_path)
    amendment_path = tmp_path / "amendment.json"
    binding_paths = {
        "experiment_runner": Path(q3.__file__),
        "runtime_oracle": q3.ROOT / "tools" / "paper_runtime_conformance.py",
        "local_model_adapter": q3.ROOT / "tools" / "paper_local_model_experiment.py",
        "checkpoint_manifest_generator": q3.ROOT / "tools" / "paper_model_checkpoint_manifest.py",
    }
    bindings = {name: _bound_artifact(path) for name, path in binding_paths.items()}
    campaigns: list[dict[str, object]] = []
    for index, family in enumerate(("family-a", "family-b"), start=1):
        checkpoint_path = tmp_path / f"checkpoint-{index}"
        checkpoint_path.mkdir()
        _write_json(checkpoint_path / "config.json", {"model_type": "fixture"})
        _write_json(checkpoint_path / "tokenizer.json", {"version": "1"})
        (checkpoint_path / "model.safetensors").write_bytes(f"weights-{index}".encode("ascii"))
        revision = str(index) * 40
        metadata_path = checkpoint_path / ".cache" / "huggingface" / "download" / "config.metadata"
        metadata_path.parent.mkdir(parents=True)
        metadata_path.write_text(f"{revision}\netag\n123\n", encoding="utf-8")
        manifest_path = tmp_path / f"manifest-{index}.json"
        decoding_settings = manifests.decoding_settings_payload(
            max_new_tokens=1400,
            temperature=0.2,
            top_p=0.95,
        )
        manifest_payload = manifests.build_manifest(
            model_id=f"org/model-{index}",
            checkpoint_path=checkpoint_path,
            requested_revision="main",
            max_new_tokens=1400,
            temperature=0.2,
            top_p=0.95,
            created_at_utc="2026-07-19T00:00:00+00:00",
            environment={"fixture": True},
        )
        _write_json(manifest_path, manifest_payload)
        campaigns.append(
            {
                "status": "frozen",
                "model_id": f"org/model-{index}",
                "model_family": family,
                "checkpoint_path": _relative_to_root(checkpoint_path),
                "checkpoint_path_available": True,
                "checkpoint_content_sha256": manifest_payload["checkpoint"]["content_sha256"],
                "manifest_path": _relative_to_root(manifest_path),
                "manifest_file_sha256": q3._sha256_file(manifest_path),
                "manifest_sha256": manifest_payload["manifest_sha256"],
                "requested_revision": "main",
                "resolved_revision": revision,
                "decoding_settings": decoding_settings,
            }
        )
    _write_json(
        amendment_path,
        _amendment_payload(
            protocol_path=protocol_path,
            status="frozen_for_execution",
            ready=True,
            bindings=bindings,
            campaigns=campaigns,
        ),
    )

    schedule_path = tmp_path / "schedule.json"
    payload = q3.write_schedule(
        schedule_path,
        protocol_path=protocol_path,
        amendment_path=amendment_path,
        tasks_path=tasks_path,
        seed=7,
    )
    assert payload["schema_version"] == 2
    assert payload["amendment_sha256"] == q3._sha256_file(amendment_path)
    assert len(
        q3.load_schedule(
            schedule_path,
            protocol_path=protocol_path,
            amendment_path=amendment_path,
            tasks_path=tasks_path,
        )
    ) == 4

    with pytest.raises(q3.ExperimentContractError, match="seed differs"):
        q3.write_schedule(
            schedule_path,
            protocol_path=protocol_path,
            amendment_path=amendment_path,
            tasks_path=tasks_path,
            seed=8,
        )

    shortened = json.loads(schedule_path.read_text(encoding="utf-8"))
    shortened["blocks"].pop()
    shortened["block_count"] = len(shortened["blocks"])
    shortened["one_shot_cell_count"] = len(shortened["blocks"]) * len(q3.ONE_SHOT_ARMS)
    shortened.pop("allocation_sha256")
    shortened["allocation_sha256"] = q3._stable_hash(shortened)
    _write_json(schedule_path, shortened)
    with pytest.raises(q3.ExperimentContractError, match="coverage is invalid"):
        q3.load_schedule(
            schedule_path,
            protocol_path=protocol_path,
            amendment_path=amendment_path,
            tasks_path=tasks_path,
        )
    _write_json(schedule_path, payload)

    amendment = json.loads(amendment_path.read_text(encoding="utf-8"))
    amendment["change_note"] = "post-schedule mutation"
    amendment.pop("amendment_sha256")
    amendment["amendment_sha256"] = q3._stable_hash(amendment)
    _write_json(amendment_path, amendment)
    with pytest.raises(q3.ExperimentContractError, match="different protocol amendment"):
        q3.load_schedule(
            schedule_path,
            protocol_path=protocol_path,
            amendment_path=amendment_path,
            tasks_path=tasks_path,
        )


def test_exact_requested_commit_is_an_accepted_resolved_revision(tmp_path: Path) -> None:
    protocol_path, tasks_path = _protocol_fixture(tmp_path)
    amendment_path = tmp_path / "amendment.json"
    bindings = {
        name: _bound_artifact(path)
        for name, path in {
            "experiment_runner": Path(q3.__file__),
            "runtime_oracle": q3.ROOT / "tools" / "paper_runtime_conformance.py",
            "local_model_adapter": q3.ROOT / "tools" / "paper_local_model_experiment.py",
            "checkpoint_manifest_generator": q3.ROOT / "tools" / "paper_model_checkpoint_manifest.py",
        }.items()
    }
    campaigns: list[dict[str, object]] = []
    revision = "a" * 40
    decoding_settings = manifests.decoding_settings_payload(
        max_new_tokens=1400,
        temperature=0.2,
        top_p=0.95,
    )
    for index, family in enumerate(("family-a", "family-b"), start=1):
        checkpoint_path = tmp_path / f"checkpoint-{index}"
        checkpoint_path.mkdir()
        _write_json(checkpoint_path / "config.json", {"model_type": "fixture"})
        _write_json(checkpoint_path / "tokenizer.json", {"version": "1"})
        (checkpoint_path / "model.safetensors").write_bytes(f"weights-{index}".encode("ascii"))
        manifest_path = tmp_path / f"manifest-{index}.json"
        manifest_payload = manifests.build_manifest(
            model_id=f"org/model-{index}",
            checkpoint_path=checkpoint_path,
            requested_revision=revision,
            max_new_tokens=1400,
            temperature=0.2,
            top_p=0.95,
            created_at_utc="2026-07-19T00:00:00+00:00",
            environment={"fixture": True},
        )
        assert manifest_payload["source"]["resolved_revisions_from_local_metadata"] == []
        _write_json(manifest_path, manifest_payload)
        campaigns.append(
            {
                "status": "frozen",
                "model_id": f"org/model-{index}",
                "model_family": family,
                "checkpoint_path": _relative_to_root(checkpoint_path),
                "checkpoint_path_available": True,
                "checkpoint_content_sha256": manifest_payload["checkpoint"]["content_sha256"],
                "manifest_path": _relative_to_root(manifest_path),
                "manifest_file_sha256": q3._sha256_file(manifest_path),
                "manifest_sha256": manifest_payload["manifest_sha256"],
                "requested_revision": revision,
                "resolved_revision": revision,
                "decoding_settings": decoding_settings,
            }
        )
    _write_json(
        amendment_path,
        _amendment_payload(
            protocol_path=protocol_path,
            status="frozen_for_execution",
            ready=True,
            bindings=bindings,
            campaigns=campaigns,
        ),
    )

    schedule_path = tmp_path / "schedule.json"
    payload = q3.write_schedule(
        schedule_path,
        protocol_path=protocol_path,
        amendment_path=amendment_path,
        tasks_path=tasks_path,
        seed=7,
    )
    assert payload["block_count"] == 4
