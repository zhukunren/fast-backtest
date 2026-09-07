from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests_support.factor_web_fixture import build_factor_artifacts, build_factor_owner, write_json
from web.domains.factors.generation import FACTOR_WEB_RELEASE_ID, FactorGenerationStore
from web.shared.generations import GenerationError


def test_factor_generation_publish_is_immutable_and_domain_isolated(tmp_path: Path) -> None:
    factor_dir = build_factor_owner(tmp_path / "library")
    source = build_factor_artifacts(tmp_path, factor_dir)
    store = FactorGenerationStore(factor_dir)
    snapshot = store.publish("generation-1", source)
    assert snapshot.release_id == FACTOR_WEB_RELEASE_ID
    assert store.resolve_current().generation_id == "generation-1"
    assert store.list_ready() == ("generation-1",)
    assert store.latest_attempt() == {
        "schema_version": 1,
        "release_id": FACTOR_WEB_RELEASE_ID,
        "generation_id": "generation-1",
        "status": "completed",
        "activated": True,
        "error": "",
    }
    with pytest.raises(GenerationError, match="already exists"):
        store.publish("generation-1", source)


def test_failed_factor_generation_does_not_move_current_pointer(tmp_path: Path) -> None:
    factor_dir = build_factor_owner(tmp_path / "library")
    source = build_factor_artifacts(tmp_path, factor_dir)
    store = FactorGenerationStore(factor_dir)
    store.publish("generation-1", source)
    original_pointer = store.current_pointer_path.read_bytes()
    write_json(source / "unknown.json", {"unexpected": True})
    with pytest.raises(GenerationError, match="unsupported artifacts"):
        store.publish("generation-2", source)
    assert store.current_pointer_path.read_bytes() == original_pointer
    attempt = store.latest_attempt()
    assert attempt is not None
    assert attempt["generation_id"] == "generation-2"
    assert attempt["status"] == "failed"
    assert attempt["activated"] is False


def test_factor_generation_rejects_corruption_and_cross_release_pointer(tmp_path: Path) -> None:
    factor_dir = build_factor_owner(tmp_path / "library")
    source = build_factor_artifacts(tmp_path, factor_dir)
    store = FactorGenerationStore(factor_dir)
    snapshot = store.publish("generation-1", source)
    snapshot.artifact_path("factor_metrics.json").write_text("{}", encoding="utf-8")
    with pytest.raises(GenerationError, match="integrity mismatch"):
        store.resolve("generation-1")
    pointer = json.loads(store.current_pointer_path.read_text(encoding="utf-8"))
    pointer["release_id"] = "strategy-v1"
    store.current_pointer_path.write_text(json.dumps(pointer), encoding="utf-8")
    with pytest.raises(GenerationError, match="another release"):
        store.resolve_current()


def test_factor_generation_accepts_git_line_ending_normalization(tmp_path: Path) -> None:
    factor_dir = build_factor_owner(tmp_path / "library")
    source = build_factor_artifacts(tmp_path, factor_dir)
    meta = source / "meta.json"
    meta.write_bytes(meta.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    store = FactorGenerationStore(factor_dir)
    snapshot = store.publish("generation-crlf", source)
    artifact = snapshot.artifact_path("meta.json")
    artifact.write_bytes(artifact.read_bytes().replace(b"\r\n", b"\n"))
    assert store.resolve("generation-crlf").generation_id == "generation-crlf"
