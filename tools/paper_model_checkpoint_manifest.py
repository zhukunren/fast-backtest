"""Create and verify immutable manifests for local Q3 model checkpoints."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import platform
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
MANIFEST_SCHEMA_VERSION = 1
HASH_CHUNK_BYTES = 8 * 1024 * 1024
REQUIRED_CONFIG = "config.json"
TOKENIZER_FILES = frozenset(
    {
        "merges.txt",
        "sentencepiece.bpe.model",
        "spiece.model",
        "tokenizer.json",
        "tokenizer.model",
        "vocab.json",
    }
)
KEY_ARTIFACT_NAMES = frozenset(
    {
        "added_tokens.json",
        "config.json",
        "generation_config.json",
        "merges.txt",
        "model.safetensors.index.json",
        "pytorch_model.bin.index.json",
        "sentencepiece.bpe.model",
        "special_tokens_map.json",
        "spiece.model",
        "tokenizer.json",
        "tokenizer.model",
        "tokenizer_config.json",
        "vocab.json",
    }
)
TRANSIENT_SUFFIXES = (".incomplete", ".part", ".partial", ".tmp")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
REVISION_PATTERN = re.compile(r"^[0-9a-f]{40,64}$", re.IGNORECASE)


class CheckpointManifestError(ValueError):
    """Raised when a checkpoint cannot be frozen or a manifest is invalid."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(HASH_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def _stable_hash(value: Any) -> str:
    payload = json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return _sha256_bytes(payload)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CheckpointManifestError(f"invalid JSON artifact: {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise CheckpointManifestError(f"JSON artifact must be an object: {path}")
    return payload


def _path_identity(path: Path) -> dict[str, str]:
    resolved = Path(path).resolve()
    try:
        relative = resolved.relative_to(ROOT.resolve())
    except ValueError:
        return {"kind": "absolute", "path": resolved.as_posix()}
    return {"kind": "workspace_relative", "path": relative.as_posix()}


def _is_cache_path(relative: Path) -> bool:
    parts = tuple(part.casefold() for part in relative.parts)
    return bool(parts) and parts[0] == ".cache"


def _is_weight_file(relative_path: str) -> bool:
    name = Path(relative_path).name.casefold()
    return bool(
        name.endswith(".safetensors")
        or name.endswith(".gguf")
        or name.endswith(".pt")
        or name.endswith(".pth")
        or (name.startswith("pytorch_model") and name.endswith(".bin"))
        or name == "model.bin"
    )


def _inventory_files(checkpoint_path: Path) -> tuple[list[dict[str, Any]], dict[str, int]]:
    root = Path(checkpoint_path).resolve()
    if not root.is_dir():
        raise CheckpointManifestError(f"checkpoint directory does not exist: {root}")
    discovered = sorted(
        (path for path in root.rglob("*") if path.is_file()),
        key=lambda path: (path.relative_to(root).as_posix().casefold(), path.as_posix()),
    )
    inventory: list[dict[str, Any]] = []
    excluded_cache_files = 0
    for path in discovered:
        relative = path.relative_to(root)
        relative_text = relative.as_posix()
        if _is_cache_path(relative):
            excluded_cache_files += 1
            continue
        if relative_text.casefold().endswith(TRANSIENT_SUFFIXES):
            raise CheckpointManifestError(f"transient checkpoint file prevents freezing: {relative_text}")
        stat = path.stat()
        entry: dict[str, Any] = {
            "relative_path": relative_text,
            "size_bytes": int(stat.st_size),
            "sha256": _sha256_file(path),
        }
        if path.is_symlink():
            entry["symlink_target"] = path.readlink().as_posix()
        inventory.append(entry)
    if not inventory:
        raise CheckpointManifestError(f"checkpoint contains no freezeable files: {root}")
    folded = [str(item["relative_path"]).casefold() for item in inventory]
    if len(folded) != len(set(folded)):
        raise CheckpointManifestError("checkpoint contains case-insensitive duplicate paths")
    return inventory, {
        "excluded_cache_file_count": excluded_cache_files,
        "included_file_count": len(inventory),
        "included_total_bytes": sum(int(item["size_bytes"]) for item in inventory),
    }


def _inventory_map(inventory: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(item["relative_path"]): item for item in inventory}


def _load_optional_json(checkpoint_path: Path, relative_path: str) -> dict[str, Any]:
    path = Path(checkpoint_path) / Path(relative_path)
    if not path.is_file():
        return {}
    return _read_json(path)


def _validate_checkpoint_completeness(
    checkpoint_path: Path,
    inventory: list[dict[str, Any]],
) -> dict[str, Any]:
    by_path = _inventory_map(inventory)
    folded_to_path = {path.casefold(): path for path in by_path}
    if REQUIRED_CONFIG not in folded_to_path:
        raise CheckpointManifestError(f"checkpoint is missing required {REQUIRED_CONFIG}")
    weight_paths = sorted(
        (path for path in by_path if _is_weight_file(path)),
        key=str.casefold,
    )
    if not weight_paths:
        raise CheckpointManifestError("checkpoint contains no recognized model weight file")
    tokenizer_paths = sorted(
        (path for path in by_path if Path(path).name.casefold() in TOKENIZER_FILES),
        key=str.casefold,
    )
    if not tokenizer_paths:
        raise CheckpointManifestError("checkpoint contains no recognized tokenizer vocabulary/model file")

    index_bindings: list[dict[str, Any]] = []
    for relative_path in sorted(by_path, key=str.casefold):
        if not relative_path.casefold().endswith(".index.json"):
            continue
        payload = _load_optional_json(checkpoint_path, relative_path)
        weight_map = payload.get("weight_map")
        if not isinstance(weight_map, dict) or not weight_map:
            continue
        base = Path(relative_path).parent
        referenced = sorted(
            {(base / str(value)).as_posix() for value in weight_map.values()},
            key=str.casefold,
        )
        missing = [path for path in referenced if path.casefold() not in folded_to_path]
        if missing:
            raise CheckpointManifestError(
                f"weight index {relative_path} references missing shards: {', '.join(missing)}"
            )
        index_bindings.append(
            {
                "index_path": relative_path,
                "referenced_shard_count": len(referenced),
                "referenced_shards": referenced,
            }
        )
    return {
        "required_config_present": True,
        "recognized_tokenizer_files": tokenizer_paths,
        "recognized_weight_files": weight_paths,
        "weight_index_bindings": index_bindings,
    }


def _key_artifact_hashes(inventory: list[dict[str, Any]]) -> dict[str, str]:
    artifacts = {
        str(item["relative_path"]): str(item["sha256"])
        for item in inventory
        if Path(str(item["relative_path"])).name.casefold() in KEY_ARTIFACT_NAMES
    }
    return {path: artifacts[path] for path in sorted(artifacts, key=str.casefold)}


def _selected_model_identity(checkpoint_path: Path) -> dict[str, Any]:
    config = _load_optional_json(checkpoint_path, "config.json")
    tokenizer_config = _load_optional_json(checkpoint_path, "tokenizer_config.json")
    chat_template = tokenizer_config.get("chat_template")
    return {
        "architectures": config.get("architectures") if isinstance(config.get("architectures"), list) else [],
        "model_type": str(config.get("model_type") or ""),
        "torch_dtype": str(config.get("torch_dtype") or ""),
        "transformers_version_declared": str(config.get("transformers_version") or ""),
        "vocab_size": config.get("vocab_size") if isinstance(config.get("vocab_size"), int) else None,
        "tokenizer_class": str(tokenizer_config.get("tokenizer_class") or ""),
        "model_max_length": (
            tokenizer_config.get("model_max_length")
            if isinstance(tokenizer_config.get("model_max_length"), (int, float))
            else None
        ),
        "chat_template_sha256": (
            _sha256_bytes(chat_template.encode("utf-8")) if isinstance(chat_template, str) else None
        ),
    }


def _model_card_license(readme_path: Path) -> str:
    if not readme_path.is_file():
        return ""
    try:
        lines = readme_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return ""
    if not lines or lines[0].strip() != "---":
        return ""
    for line in lines[1:]:
        if line.strip() == "---":
            break
        match = re.match(r"^license\s*:\s*['\"]?([^'\"#]+)", line.strip(), re.IGNORECASE)
        if match:
            return match.group(1).strip()
    return ""


def _license_evidence(checkpoint_path: Path, inventory: list[dict[str, Any]]) -> dict[str, Any]:
    config = _load_optional_json(checkpoint_path, "config.json")
    license_files: list[dict[str, Any]] = []
    for item in inventory:
        name = Path(str(item["relative_path"])).name.casefold()
        if name.startswith(("license", "copying", "notice")):
            license_files.append(
                {
                    "relative_path": str(item["relative_path"]),
                    "sha256": str(item["sha256"]),
                }
            )
    declared: list[dict[str, str]] = []
    config_license = config.get("license")
    if isinstance(config_license, str) and config_license.strip():
        declared.append({"source": "config.json", "value": config_license.strip()})
    card_license = _model_card_license(Path(checkpoint_path) / "README.md")
    if card_license:
        declared.append({"source": "README.md:model_card_front_matter", "value": card_license})
    return {
        "declared_licenses": declared,
        "license_files": license_files,
        "local_license_evidence_present": bool(declared or license_files),
        "scope_note": "Records only license evidence present in the local checkpoint; it is not legal review.",
    }


def _discover_resolved_revisions(checkpoint_path: Path) -> list[str]:
    metadata_root = Path(checkpoint_path) / ".cache" / "huggingface" / "download"
    if not metadata_root.is_dir():
        return []
    revisions: set[str] = set()
    metadata_files = sorted(metadata_root.rglob("*.metadata"), key=lambda path: path.as_posix().casefold())
    for path in metadata_files:
        try:
            first_line = path.read_text(encoding="utf-8").splitlines()[0].strip()
        except (IndexError, OSError, UnicodeDecodeError):
            continue
        if REVISION_PATTERN.fullmatch(first_line):
            revisions.add(first_line.casefold())
    return sorted(revisions, key=str.casefold)


def _package_version(distribution: str) -> str | None:
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return None


def runtime_environment() -> dict[str, Any]:
    libraries = {
        name: _package_version(name)
        for name in ("accelerate", "safetensors", "torch", "transformers")
    }
    cuda: dict[str, Any] = {
        "available": False,
        "compiled_version": None,
        "cudnn_version": None,
        "device_count": 0,
        "device_names": [],
    }
    try:
        import torch

        available = bool(torch.cuda.is_available())
        cuda = {
            "available": available,
            "compiled_version": torch.version.cuda,
            "cudnn_version": torch.backends.cudnn.version(),
            "device_count": int(torch.cuda.device_count()) if available else 0,
            "device_names": (
                [str(torch.cuda.get_device_name(index)) for index in range(torch.cuda.device_count())]
                if available
                else []
            ),
        }
    except (ImportError, RuntimeError):
        pass
    return {
        "python": {
            "implementation": platform.python_implementation(),
            "version": platform.python_version(),
        },
        "platform": {
            "machine": platform.machine(),
            "release": platform.release(),
            "system": platform.system(),
        },
        "libraries": libraries,
        "cuda": cuda,
    }


def decoding_settings_payload(
    *,
    max_new_tokens: int,
    temperature: float,
    top_p: float,
) -> dict[str, Any]:
    tokens = int(max_new_tokens)
    temperature_value = float(temperature)
    top_p_value = float(top_p)
    if tokens < 1:
        raise CheckpointManifestError("max_new_tokens must be at least one")
    if not math.isfinite(temperature_value) or temperature_value <= 0.0:
        raise CheckpointManifestError("temperature must be finite and greater than zero")
    if not math.isfinite(top_p_value) or not 0.0 < top_p_value <= 1.0:
        raise CheckpointManifestError("top_p must be finite and in (0, 1]")
    return {
        "do_sample": True,
        "max_new_tokens": tokens,
        "num_return_sequences": 1,
        "pad_token_policy": "tokenizer.pad_token_id or tokenizer.eos_token_id",
        "seed_policy": "sha256(model_manifest_sha256|task_id|replicate|arm[|repair_number])",
        "skip_special_tokens_on_decode": True,
        "temperature": temperature_value,
        "top_p": top_p_value,
    }


def model_load_settings_payload() -> dict[str, Any]:
    return {
        "device_map": "auto",
        "dtype_policy": "float16_when_cuda_available_else_float32",
        "local_files_only": True,
        "low_cpu_mem_usage": True,
        "model_class": "transformers.AutoModelForCausalLM",
        "tokenizer_class": "transformers.AutoTokenizer",
        "trust_remote_code": False,
    }


def build_manifest(
    *,
    model_id: str,
    checkpoint_path: Path,
    requested_revision: str,
    max_new_tokens: int,
    temperature: float,
    top_p: float,
    created_at_utc: str | None = None,
    environment: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    normalized_model_id = str(model_id).strip()
    normalized_revision = str(requested_revision).strip()
    if not normalized_model_id:
        raise CheckpointManifestError("model_id must not be empty")
    if not normalized_revision:
        raise CheckpointManifestError("requested_revision must not be empty")
    checkpoint = Path(checkpoint_path).resolve()
    inventory, inventory_summary = _inventory_files(checkpoint)
    completeness = _validate_checkpoint_completeness(checkpoint, inventory)
    decoding = decoding_settings_payload(
        max_new_tokens=max_new_tokens,
        temperature=temperature,
        top_p=top_p,
    )
    content_projection = [
        {
            "relative_path": str(item["relative_path"]),
            "sha256": str(item["sha256"]),
            "size_bytes": int(item["size_bytes"]),
            **(
                {"symlink_target": str(item["symlink_target"])}
                if "symlink_target" in item
                else {}
            ),
        }
        for item in inventory
    ]
    payload: dict[str, Any] = {
        "artifact_type": "q3_local_model_checkpoint_manifest",
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "status": "complete",
        "created_at_utc": created_at_utc or _utc_now(),
        "model_id": normalized_model_id,
        "source": {
            "repository_id": normalized_model_id,
            "requested_revision": normalized_revision,
            "resolved_revisions_from_local_metadata": _discover_resolved_revisions(checkpoint),
        },
        "checkpoint": {
            "path_identity": _path_identity(checkpoint),
            "content_sha256": _stable_hash(content_projection),
            "file_count": inventory_summary["included_file_count"],
            "total_bytes": inventory_summary["included_total_bytes"],
            "excluded_cache_file_count": inventory_summary["excluded_cache_file_count"],
            "exclusion_policy": [".cache/** (download-manager metadata only)"],
            "completeness": completeness,
        },
        "files": content_projection,
        "key_artifact_sha256": _key_artifact_hashes(inventory),
        "model_identity": _selected_model_identity(checkpoint),
        "license": _license_evidence(checkpoint, inventory),
        "software_environment": dict(environment) if environment is not None else runtime_environment(),
        "model_load_settings": model_load_settings_payload(),
        "decoding_settings": decoding,
        "manifest_generator": {
            "path": _path_identity(Path(__file__)),
            "sha256": _sha256_file(Path(__file__)),
        },
    }
    payload["manifest_sha256"] = _stable_hash(payload)
    return payload


def validate_manifest(
    manifest_path: Path,
    *,
    expected_model_id: str | None = None,
    expected_requested_revision: str | None = None,
    expected_checkpoint_path: Path | None = None,
    expected_decoding_settings: Mapping[str, Any] | None = None,
    verify_checkpoint_files: bool = True,
) -> dict[str, Any]:
    path = Path(manifest_path)
    payload = _read_json(path)
    if payload.get("artifact_type") != "q3_local_model_checkpoint_manifest":
        raise CheckpointManifestError("unexpected checkpoint manifest artifact_type")
    if payload.get("schema_version") != MANIFEST_SCHEMA_VERSION:
        raise CheckpointManifestError("unsupported checkpoint manifest schema_version")
    if payload.get("status") != "complete":
        raise CheckpointManifestError("checkpoint manifest is not complete")
    claimed = str(payload.get("manifest_sha256") or "").casefold()
    projection = {key: value for key, value in payload.items() if key != "manifest_sha256"}
    if not SHA256_PATTERN.fullmatch(claimed) or claimed != _stable_hash(projection):
        raise CheckpointManifestError("checkpoint manifest self-hash is invalid")
    if expected_model_id is not None and str(payload.get("model_id")) != str(expected_model_id):
        raise CheckpointManifestError("model_id differs from checkpoint manifest")
    if expected_requested_revision is not None:
        source = payload.get("source")
        if not isinstance(source, dict) or str(source.get("requested_revision")) != str(
            expected_requested_revision
        ):
            raise CheckpointManifestError("requested revision differs from checkpoint manifest")
    if expected_decoding_settings is not None:
        if payload.get("decoding_settings") != dict(expected_decoding_settings):
            raise CheckpointManifestError("decoding settings differ from checkpoint manifest")
    if expected_checkpoint_path is not None:
        expected_identity = _path_identity(Path(expected_checkpoint_path))
        checkpoint = payload.get("checkpoint")
        if not isinstance(checkpoint, dict) or checkpoint.get("path_identity") != expected_identity:
            raise CheckpointManifestError("checkpoint path differs from checkpoint manifest")
    if verify_checkpoint_files:
        if expected_checkpoint_path is None:
            raise CheckpointManifestError("expected_checkpoint_path is required to verify checkpoint files")
        inventory, summary = _inventory_files(Path(expected_checkpoint_path))
        completeness = _validate_checkpoint_completeness(Path(expected_checkpoint_path), inventory)
        observed_files = [
            {
                "relative_path": str(item["relative_path"]),
                "sha256": str(item["sha256"]),
                "size_bytes": int(item["size_bytes"]),
                **(
                    {"symlink_target": str(item["symlink_target"])}
                    if "symlink_target" in item
                    else {}
                ),
            }
            for item in inventory
        ]
        if payload.get("files") != observed_files:
            raise CheckpointManifestError("checkpoint files differ from frozen manifest")
        checkpoint = payload.get("checkpoint")
        if not isinstance(checkpoint, dict):
            raise CheckpointManifestError("checkpoint manifest section is invalid")
        expected_checkpoint_fields = {
            "content_sha256": _stable_hash(observed_files),
            "file_count": summary["included_file_count"],
            "total_bytes": summary["included_total_bytes"],
            "excluded_cache_file_count": summary["excluded_cache_file_count"],
            "completeness": completeness,
        }
        for key, value in expected_checkpoint_fields.items():
            if checkpoint.get(key) != value:
                raise CheckpointManifestError(f"checkpoint manifest {key} is invalid")
        if payload.get("key_artifact_sha256") != _key_artifact_hashes(inventory):
            raise CheckpointManifestError("key artifact hashes differ from checkpoint manifest")
    return payload


def write_manifest(
    destination: Path,
    *,
    model_id: str,
    checkpoint_path: Path,
    requested_revision: str,
    max_new_tokens: int,
    temperature: float,
    top_p: float,
) -> dict[str, Any]:
    path = Path(destination)
    expected_decoding = decoding_settings_payload(
        max_new_tokens=max_new_tokens,
        temperature=temperature,
        top_p=top_p,
    )
    if path.exists():
        return validate_manifest(
            path,
            expected_model_id=model_id,
            expected_requested_revision=requested_revision,
            expected_checkpoint_path=checkpoint_path,
            expected_decoding_settings=expected_decoding,
            verify_checkpoint_files=True,
        )
    payload = build_manifest(
        model_id=model_id,
        checkpoint_path=checkpoint_path,
        requested_revision=requested_revision,
        max_new_tokens=max_new_tokens,
        temperature=temperature,
        top_p=top_p,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, allow_nan=False, ensure_ascii=True, indent=2, sort_keys=True)
            handle.write("\n")
    except FileExistsError as exc:
        raise CheckpointManifestError(f"refusing to replace existing manifest: {path}") from exc
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--model-path", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--requested-revision", default="main")
    parser.add_argument("--max-new-tokens", type=int, default=1400)
    parser.add_argument("--temperature", type=float, default=0.2)
    parser.add_argument("--top-p", type=float, default=0.95)
    args = parser.parse_args(argv)
    payload = write_manifest(
        args.output,
        model_id=args.model_id,
        checkpoint_path=args.model_path,
        requested_revision=args.requested_revision,
        max_new_tokens=args.max_new_tokens,
        temperature=args.temperature,
        top_p=args.top_p,
    )
    print(
        json.dumps(
            {
                "checkpoint_content_sha256": payload["checkpoint"]["content_sha256"],
                "file_count": payload["checkpoint"]["file_count"],
                "manifest_sha256": payload["manifest_sha256"],
                "model_id": payload["model_id"],
            },
            allow_nan=False,
            ensure_ascii=True,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
