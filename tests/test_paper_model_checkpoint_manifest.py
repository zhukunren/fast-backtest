from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools import paper_model_checkpoint_manifest as manifests


FIXED_ENVIRONMENT = {
    "python": {"implementation": "CPython", "version": "3.11.0"},
    "platform": {"machine": "test", "release": "test", "system": "test"},
    "libraries": {
        "accelerate": "1.0",
        "safetensors": "1.0",
        "torch": "2.0",
        "transformers": "4.0",
    },
    "cuda": {
        "available": False,
        "compiled_version": None,
        "cudnn_version": None,
        "device_count": 0,
        "device_names": [],
    },
}


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")


def _checkpoint(tmp_path: Path, *, sharded: bool = False) -> Path:
    checkpoint = tmp_path / "checkpoint"
    checkpoint.mkdir(parents=True)
    _write_json(
        checkpoint / "config.json",
        {
            "architectures": ["FixtureForCausalLM"],
            "model_type": "fixture",
            "torch_dtype": "float16",
            "transformers_version": "4.57.6",
            "vocab_size": 16,
        },
    )
    _write_json(
        checkpoint / "tokenizer_config.json",
        {
            "chat_template": "{{ messages }}",
            "model_max_length": 4096,
            "tokenizer_class": "FixtureTokenizer",
        },
    )
    _write_json(checkpoint / "tokenizer.json", {"version": "1.0"})
    (checkpoint / "README.md").write_text("---\nlicense: apache-2.0\n---\nFixture\n", encoding="utf-8")
    if sharded:
        (checkpoint / "model-00001-of-00002.safetensors").write_bytes(b"weight-one")
        (checkpoint / "model-00002-of-00002.safetensors").write_bytes(b"weight-two")
        _write_json(
            checkpoint / "model.safetensors.index.json",
            {
                "weight_map": {
                    "layer.0": "model-00001-of-00002.safetensors",
                    "layer.1": "model-00002-of-00002.safetensors",
                }
            },
        )
    else:
        (checkpoint / "model.safetensors").write_bytes(b"weights")
    cache = checkpoint / ".cache" / "huggingface" / "download"
    cache.mkdir(parents=True)
    (cache / "config.json.metadata").write_text(
        "0123456789abcdef0123456789abcdef01234567\netag\n123\n",
        encoding="utf-8",
    )
    return checkpoint


def _build(checkpoint: Path) -> dict[str, object]:
    return manifests.build_manifest(
        model_id="org/fixture-model",
        checkpoint_path=checkpoint,
        requested_revision="main",
        max_new_tokens=1400,
        temperature=0.2,
        top_p=0.95,
        created_at_utc="2026-07-19T00:00:00+00:00",
        environment=FIXED_ENVIRONMENT,
    )


def test_manifest_hashes_sorted_checkpoint_files_and_records_identity(tmp_path: Path) -> None:
    checkpoint = _checkpoint(tmp_path, sharded=True)
    payload = _build(checkpoint)

    relative_paths = [str(item["relative_path"]) for item in payload["files"]]
    assert relative_paths == sorted(relative_paths, key=str.casefold)
    assert all(not path.startswith(".cache/") for path in relative_paths)
    assert payload["checkpoint"]["file_count"] == len(relative_paths)
    assert payload["checkpoint"]["excluded_cache_file_count"] == 1
    assert payload["source"]["repository_id"] == "org/fixture-model"
    assert payload["source"]["resolved_revisions_from_local_metadata"] == [
        "0123456789abcdef0123456789abcdef01234567"
    ]
    assert payload["model_identity"]["model_type"] == "fixture"
    assert "config.json" in payload["key_artifact_sha256"]
    assert "tokenizer.json" in payload["key_artifact_sha256"]
    assert payload["license"]["declared_licenses"] == [
        {"source": "README.md:model_card_front_matter", "value": "apache-2.0"}
    ]
    assert payload["software_environment"] == FIXED_ENVIRONMENT
    assert payload["checkpoint"]["completeness"]["weight_index_bindings"][0][
        "referenced_shard_count"
    ] == 2


def test_validate_manifest_detects_checkpoint_tampering_and_setting_drift(tmp_path: Path) -> None:
    checkpoint = _checkpoint(tmp_path)
    manifest_path = tmp_path / "manifest.json"
    payload = _build(checkpoint)
    manifest_path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    expected_decoding = manifests.decoding_settings_payload(
        max_new_tokens=1400,
        temperature=0.2,
        top_p=0.95,
    )

    validated = manifests.validate_manifest(
        manifest_path,
        expected_model_id="org/fixture-model",
        expected_checkpoint_path=checkpoint,
        expected_decoding_settings=expected_decoding,
    )
    assert validated["manifest_sha256"] == payload["manifest_sha256"]

    with pytest.raises(manifests.CheckpointManifestError, match="decoding settings"):
        manifests.validate_manifest(
            manifest_path,
            expected_model_id="org/fixture-model",
            expected_checkpoint_path=checkpoint,
            expected_decoding_settings=manifests.decoding_settings_payload(
                max_new_tokens=100,
                temperature=0.2,
                top_p=0.95,
            ),
        )

    (checkpoint / "model.safetensors").write_bytes(b"tampered")
    with pytest.raises(manifests.CheckpointManifestError, match="checkpoint files differ"):
        manifests.validate_manifest(
            manifest_path,
            expected_model_id="org/fixture-model",
            expected_checkpoint_path=checkpoint,
            expected_decoding_settings=expected_decoding,
        )


def test_incomplete_download_and_missing_index_shard_fail_closed(tmp_path: Path) -> None:
    checkpoint = _checkpoint(tmp_path / "transient")
    (checkpoint / "model.safetensors.incomplete").write_bytes(b"partial")
    with pytest.raises(manifests.CheckpointManifestError, match="transient checkpoint file"):
        _build(checkpoint)

    sharded = _checkpoint(tmp_path / "sharded", sharded=True)
    (sharded / "model-00002-of-00002.safetensors").unlink()
    with pytest.raises(manifests.CheckpointManifestError, match="references missing shards"):
        _build(sharded)


def test_manifest_self_hash_and_existing_destination_are_immutable(tmp_path: Path) -> None:
    checkpoint = _checkpoint(tmp_path)
    destination = tmp_path / "model_manifest.json"
    first = manifests.write_manifest(
        destination,
        model_id="org/fixture-model",
        checkpoint_path=checkpoint,
        requested_revision="main",
        max_new_tokens=1400,
        temperature=0.2,
        top_p=0.95,
    )
    second = manifests.write_manifest(
        destination,
        model_id="org/fixture-model",
        checkpoint_path=checkpoint,
        requested_revision="main",
        max_new_tokens=1400,
        temperature=0.2,
        top_p=0.95,
    )
    assert second == first

    with pytest.raises(manifests.CheckpointManifestError, match="requested revision"):
        manifests.write_manifest(
            destination,
            model_id="org/fixture-model",
            checkpoint_path=checkpoint,
            requested_revision="different-revision",
            max_new_tokens=1400,
            temperature=0.2,
            top_p=0.95,
        )

    tampered = json.loads(destination.read_text(encoding="utf-8"))
    tampered["model_id"] = "org/other-model"
    destination.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(manifests.CheckpointManifestError, match="self-hash"):
        manifests.validate_manifest(
            destination,
            expected_checkpoint_path=checkpoint,
        )


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"max_new_tokens": 0, "temperature": 0.2, "top_p": 0.95}, "max_new_tokens"),
        ({"max_new_tokens": 1, "temperature": float("nan"), "top_p": 0.95}, "temperature"),
        ({"max_new_tokens": 1, "temperature": 0.2, "top_p": 1.1}, "top_p"),
    ],
)
def test_decoding_settings_reject_nonfinite_or_out_of_range_values(
    kwargs: dict[str, float | int],
    message: str,
) -> None:
    with pytest.raises(manifests.CheckpointManifestError, match=message):
        manifests.decoding_settings_payload(**kwargs)
