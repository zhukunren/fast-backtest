from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from pathlib import Path

import pytest

from tools.paper_q3_preregistration_bundle import (
    FIXED_FILE_MODE,
    FIXED_ZIP_TIMESTAMP,
    MANIFEST_ENTRY,
    PreregistrationBundleError,
    build_bundle,
    canonical_sha256,
    create_design_fingerprint,
    load_manifest_spec,
    main,
    strict_json_loads,
    verify_bundle,
    verify_registration,
)


def _json_bytes(value: object) -> bytes:
    return (
        json.dumps(value, allow_nan=False, ensure_ascii=True, indent=2, sort_keys=True)
        + "\n"
    ).encode("utf-8")


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_json_bytes(value))


def _with_self_hash(value: dict[str, object], field: str) -> dict[str, object]:
    result = dict(value)
    result[field] = canonical_sha256(result)
    return result


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _fixture_tree(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "source"
    source.mkdir()
    _write_json(source / "design" / "protocol.json", {"alpha": 1, "finite": 0.25})

    catalog = _with_self_hash(
        {
            "artifact_type": "q3_official_provider_catalog_manifest",
            "schema_version": 1,
            "provider_id": "fixture_official",
            "provider_organization": "Fixture Provider",
            "official_endpoint": "https://example.invalid/v1/models",
            "observed_at_utc": "2026-07-19T00:00:00Z",
            "http_status": 200,
            "decoded_response_body_sha256": "a" * 64,
            "credential_environment_variable": "FIXTURE_API_KEY",
            "credential_value_retained": False,
            "request_or_response_headers_retained": False,
            "generation_performed_by_catalog_request": False,
            "code_model_ids_observed": ["fixture-model-2026-07-19"],
            "selected_request_model": "fixture-model-2026-07-19",
            "selection_made_before_generation_pilot": True,
            "selection_rule": "Select the dated identifier before the pilot.",
            "private_note": "PRIVATE_CATALOG_NOTE_NOT_FOR_PROJECTION",
        },
        "manifest_sha256",
    )
    _write_json(source / "private" / "catalog.json", catalog)

    pilot = _with_self_hash(
        {
            "artifact_type": "q3_official_api_excluded_pilot_summary",
            "schema_version": 1,
            "status": "completed_excluded",
            "execution_completed": True,
            "formal_unlock_allowed": False,
            "included_in_confirmatory_denominator": False,
            "pilot_readiness_passed": True,
            "pilot_readiness_errors": [],
            "pilot_generic_confirmation_scope": "sacrificial_pilot_generic",
            "amendment_file_sha256_at_pilot": "b" * 64,
            "provider_configuration_sha256": "c" * 64,
            "runner_file_sha256": "d" * 64,
            "pilot_task": {
                "id": "fixture_pilot",
                "category": "excluded_engineering_pilot",
                "oracle_family": "trend_crossover",
                "request": "Private prompt not needed in the public projection.",
            },
            "provider_configuration": {
                "provider_id": "fixture_official",
                "model": "fixture-model-2026-07-19",
                "api_key_env": ["FIXTURE_API_KEY"],
                "base_url": "https://example.invalid/v1",
                "temperature": 0.2,
                "top_p": 0.95,
                "max_tokens": 100,
                "timeout_sec": 30,
                "seed_sent_to_provider": False,
            },
            "http_attempt_ledger": {
                "physical_http_attempt_count": 1,
                "token_totals": {
                    "prompt_tokens": 10,
                    "completion_tokens": 20,
                    "total_tokens": 30,
                },
                "usage_complete": True,
                "attempts": [
                    {
                        "path": "C:\\private\\attempt.json",
                        "response_id": "private-response-id",
                        "response_headers": {"authorization": "PRIVATE_AUTH_HEADER_VALUE"},
                        "http_status": 200,
                        "requested_model": "fixture-model-2026-07-19",
                        "response_model": "fixture-model-2026-07-19",
                        "transport_failure": False,
                        "usage": {
                            "prompt_tokens": 10,
                            "completion_tokens": 20,
                            "total_tokens": 30,
                        },
                        "usage_binding_errors": [],
                    }
                ],
            },
            "one_shot_rows": [
                {
                    "arm": "contract_one_shot",
                    "block_id": "fixture_pilot|r01",
                    "task_id": "fixture_pilot",
                    "replicate": 1,
                    "usable": True,
                    "diagnostic_passed": True,
                }
            ],
            "repair_rows": [
                {
                    "block_id": "fixture_pilot|r01",
                    "task_id": "fixture_pilot",
                    "replicate": 1,
                    "diagnostic_passed": True,
                    "repairs_used": 0,
                }
            ],
            "pilot_generic_confirmation_rows": [],
            "evidence_manifest": [
                {
                    "path": "attempts/a01/response_headers.json",
                    "sha256": "e" * 64,
                    "size_bytes": 42,
                }
            ],
        },
        "summary_sha256",
    )
    _write_json(source / "private" / "pilot.json", pilot)

    spec = tmp_path / "spec.json"
    _write_json(
        spec,
        {
            "artifact_type": "q3_preregistration_bundle_input_spec",
            "schema_version": 1,
            "entries": [
                {
                    "entry_id": "pilot_public",
                    "source_path": "private/pilot.json",
                    "archive_path": "public/pilot.json",
                    "transform": "pilot_summary_public",
                },
                {
                    "entry_id": "protocol",
                    "source_path": "design/protocol.json",
                    "archive_path": "design/protocol.json",
                    "transform": "raw",
                },
                {
                    "entry_id": "catalog_public",
                    "source_path": "private/catalog.json",
                    "archive_path": "public/catalog.json",
                    "transform": "provider_catalog_public",
                },
            ],
        },
    )
    return source, spec


def _built_fixture(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    source, spec = _fixture_tree(tmp_path)
    archive = tmp_path / "built" / "bundle.zip"
    record = tmp_path / "built" / "bundle.json"
    build_bundle(
        source_root=source,
        entries=load_manifest_spec(spec),
        archive_path=archive,
        record_path=record,
    )
    return source, spec, archive, record


def test_bundle_is_byte_deterministic_strictly_shaped_and_public(tmp_path: Path) -> None:
    source, spec = _fixture_tree(tmp_path)
    entries = load_manifest_spec(spec)
    first_archive = tmp_path / "first" / "bundle.zip"
    first_record = tmp_path / "first" / "bundle.json"
    second_archive = tmp_path / "second" / "bundle.zip"
    second_record = tmp_path / "second" / "bundle.json"

    first = build_bundle(
        source_root=source,
        entries=entries,
        archive_path=first_archive,
        record_path=first_record,
    )
    second = build_bundle(
        source_root=source,
        entries=entries,
        archive_path=second_archive,
        record_path=second_record,
    )

    assert first_archive.read_bytes() == second_archive.read_bytes()
    assert first == second
    assert first_record.read_bytes() == second_record.read_bytes()
    assert first["archive_sha256"] == _sha256(first_archive.read_bytes())
    unhashed = dict(first)
    claimed = unhashed.pop("bundle_record_sha256")
    assert canonical_sha256(unhashed) == claimed

    with zipfile.ZipFile(first_archive) as archive:
        infos = archive.infolist()
        names = [info.filename for info in infos]
        assert names == sorted(names, key=str.casefold)
        assert names == [
            "design/protocol.json",
            MANIFEST_ENTRY,
            "public/catalog.json",
            "public/pilot.json",
        ]
        for info in infos:
            assert info.date_time == FIXED_ZIP_TIMESTAMP
            assert info.compress_type == zipfile.ZIP_STORED
            assert info.create_system == 3
            assert info.external_attr == FIXED_FILE_MODE << 16
            assert info.comment == b""
            assert info.extra == b""
        public_bytes = archive.read("public/catalog.json") + archive.read("public/pilot.json")
        assert b"FIXTURE_API_KEY" not in public_bytes
        assert b"PRIVATE_CATALOG_NOTE_NOT_FOR_PROJECTION" not in public_bytes
        assert b"response_headers" not in public_bytes
        assert b"PRIVATE_AUTH_HEADER_VALUE" not in public_bytes
        assert b"C:\\\\private" not in public_bytes
        catalog_projection = strict_json_loads(
            archive.read("public/catalog.json").decode("utf-8")
        )
        pilot_projection = strict_json_loads(
            archive.read("public/pilot.json").decode("utf-8")
        )
        assert catalog_projection["source_artifact_sha256"] == _sha256(
            (source / "private" / "catalog.json").read_bytes()
        )
        assert pilot_projection["source_artifact_sha256"] == _sha256(
            (source / "private" / "pilot.json").read_bytes()
        )
        assert catalog_projection["catalog"]["observed_at_utc"] == (
            "2026-07-19T00:00:00Z"
        )
        assert catalog_projection["catalog"]["code_model_ids_observed"] == [
            "fixture-model-2026-07-19"
        ]
        assert (
            catalog_projection["catalog"]["selection_made_before_generation_pilot"]
            is True
        )
        assert pilot_projection["evidence_closure"]["evidence_file_count"] == 1

    verified = verify_bundle(
        archive_path=first_archive,
        record_path=first_record,
        source_root=source,
        entries=entries,
    )
    assert verified["verified"] is True
    assert verified["source_rebuild_verified"] is True
    fingerprint = create_design_fingerprint(source, entries)
    assert fingerprint["design_fingerprint_sha256"] == verified["design_fingerprint_sha256"]


def test_cli_fingerprint_build_and_verify_use_the_explicit_spec(tmp_path: Path) -> None:
    source, spec = _fixture_tree(tmp_path)
    fingerprint = tmp_path / "fingerprint.json"
    archive = tmp_path / "cli" / "bundle.zip"
    record = tmp_path / "cli" / "bundle.json"

    assert main(
        [
            "fingerprint",
            "--source-root",
            str(source),
            "--spec",
            str(spec),
            "--output",
            str(fingerprint),
        ]
    ) == 0
    assert main(
        [
            "build",
            "--source-root",
            str(source),
            "--spec",
            str(spec),
            "--archive",
            str(archive),
            "--record",
            str(record),
        ]
    ) == 0
    assert main(
        [
            "verify",
            "--archive",
            str(archive),
            "--record",
            str(record),
            "--source-root",
            str(source),
            "--spec",
            str(spec),
        ]
    ) == 0
    fingerprint_payload = strict_json_loads(fingerprint.read_text(encoding="utf-8"))
    record_payload = strict_json_loads(record.read_text(encoding="utf-8"))
    assert (
        fingerprint_payload["design_fingerprint_sha256"]
        == record_payload["design_fingerprint_sha256"]
    )


def test_repository_template_covers_current_formal_sources_and_final_pilots(
    tmp_path: Path,
) -> None:
    from tools import paper_official_api_formal as formal

    root = Path(__file__).resolve().parents[1]
    spec_path = (
        root
        / "paper"
        / "control_plane"
        / "templates"
        / "q3_preregistration_bundle_input_spec.template.json"
    )
    entries = load_manifest_spec(spec_path)
    by_id = {entry.entry_id: entry for entry in entries}
    final_pilots = {
        "excluded_pilot_deepseek_official": (
            "deepseek_official",
            root
            / "output"
            / "paper_control_plane"
            / "q3_official_api_pilots"
            / "official_api_pilot_ema_8_23_retry_exact"
            / "official_api"
            / "deepseek_official"
            / "deepseek-v4-pro__6c58854039fa6d39"
            / "pilot_summary.json",
        ),
        "excluded_pilot_qwen_official": (
            "qwen_official",
            root
            / "output"
            / "paper_control_plane"
            / "q3_official_api_pilots"
            / "official_api_pilot_ema_8_23_retry_exact"
            / "official_api"
            / "qwen_official"
            / "qwen3-coder-plus-2025-09-23__1b45fc2d5c11499f"
            / "pilot_summary.json",
        ),
    }
    expected_paths = {
        "pilot_freeze_amendment": formal.DEFAULT_PILOT_FREEZE_AMENDMENT,
        "protocol": formal.DEFAULT_PROTOCOL,
        "tasks": formal.DEFAULT_TASKS,
        "oracle_manifest": formal.DEFAULT_ORACLE,
        "analysis_plan": formal.DEFAULT_ANALYSIS,
        "analysis_addendum": formal.DEFAULT_ANALYSIS_ADDENDUM,
        "semantic_rubric": formal.DEFAULT_RUBRIC,
        "official_api_adapter": formal.DEFAULT_ADAPTER,
        "official_api_adapter_tests": formal.DEFAULT_ADAPTER_TESTS,
        "runtime_oracle": formal.DEFAULT_RUNTIME_ORACLE,
        "runtime_oracle_tests": formal.DEFAULT_RUNTIME_ORACLE_TESTS,
        "formal_runner": formal.DEFAULT_FORMAL_RUNNER,
        "formal_runner_tests": formal.DEFAULT_FORMAL_RUNNER_TESTS,
        "analysis_runner": formal.DEFAULT_ANALYSIS_RUNNER,
        "analysis_runner_tests": formal.DEFAULT_ANALYSIS_RUNNER_TESTS,
        "blinded_review_runner": formal.DEFAULT_BLINDED_REVIEW_RUNNER,
        "blinded_review_runner_tests": formal.DEFAULT_BLINDED_REVIEW_RUNNER_TESTS,
        "local_model_adapter": formal.DEFAULT_LOCAL_MODEL_ADAPTER,
        "local_model_adapter_tests": formal.DEFAULT_LOCAL_MODEL_ADAPTER_TESTS,
        "preregistration_runner": formal.DEFAULT_PREREGISTRATION_RUNNER,
        "preregistration_runner_tests": formal.DEFAULT_PREREGISTRATION_RUNNER_TESTS,
        "catalog_collector": formal.DEFAULT_CATALOG_COLLECTOR,
        "catalog_collector_tests": formal.DEFAULT_CATALOG_COLLECTOR_TESTS,
        "qwen_catalog": formal.DEFAULT_QWEN_CATALOG,
        "deepseek_catalog": formal.DEFAULT_DEEPSEEK_CATALOG,
        "schedule_generator": formal.DEFAULT_BINDING_PATHS["schedule_generator"],
    }
    assert set(expected_paths) == set(formal.PREREGISTERED_BINDING_TRANSFORMS)
    assert set(by_id) == {*expected_paths, *final_pilots}

    for binding_id, expected_path in expected_paths.items():
        entry = by_id[binding_id]
        assert entry.transform == formal.PREREGISTERED_BINDING_TRANSFORMS[binding_id]
        assert (root / Path(entry.source_path)).resolve() == Path(expected_path).resolve()

    for entry_id, (provider_id, expected_path) in final_pilots.items():
        entry = by_id[entry_id]
        assert entry.transform == "pilot_summary_public"
        source_path = (root / Path(entry.source_path)).resolve()
        assert source_path == expected_path.resolve()
        summary = strict_json_loads(source_path.read_text(encoding="utf-8"))
        assert summary["artifact_type"] == "q3_official_api_excluded_pilot_summary"
        assert summary["status"] == "completed_excluded"
        assert summary["provider_configuration"]["provider_id"] == provider_id

    missing_entry_ids = [
        entry.entry_id
        for entry in entries
        if not (root / Path(entry.source_path)).resolve().is_file()
    ]
    if missing_entry_ids:
        assert missing_entry_ids == ["pilot_freeze_amendment"]
        assert formal.DEFAULT_PILOT_FREEZE_AMENDMENT.name == (
            "q3_official_api_amendment_002k.json"
        )
        pytest.skip("A002k is intentionally absent until its governance gate is met")

    fingerprint = create_design_fingerprint(root, entries)
    assert len(entries) == 28
    assert len(fingerprint["entries"]) == 28
    assert all(row["source_sha256"] for row in fingerprint["entries"])
    archive = tmp_path / "template-validation.zip"
    record_path = tmp_path / "template-validation.json"
    record = build_bundle(
        source_root=root,
        entries=entries,
        archive_path=archive,
        record_path=record_path,
    )
    verified = verify_bundle(
        archive_path=archive,
        record_path=record_path,
        source_root=root,
        entries=entries,
    )
    assert record["status"] == (
        "deterministic_preregistration_bundle_built_not_externally_registered"
    )
    assert verified["source_rebuild_verified"] is True
    assert verified["design_fingerprint_sha256"] == fingerprint[
        "design_fingerprint_sha256"
    ]


def _deepseek_catalog_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "artifact_type": "q3_official_provider_catalog_manifest",
        "schema_version": 1,
        "provider_id": "deepseek_official",
        "provider_organization": "DeepSeek",
        "official_endpoint": "https://api.deepseek.com/models",
        "request_started_at_utc": "2026-07-19T14:04:50.1407255+00:00",
        "request_finished_at_utc": "2026-07-19T14:04:51.0281499+00:00",
        "http_status": 200,
        "decoded_response_body_sha256": "a" * 64,
        "credential_environment_variable": "SYNTHETIC_DEEPSEEK_API_KEY",
        "credential_value_retained": False,
        "generation_performed_by_catalog_request": False,
        "models_observed": [
            {"id": "deepseek-v4-flash", "object": "model", "owned_by": "deepseek"},
            {"id": "deepseek-v4-pro", "object": "model", "owned_by": "deepseek"},
        ],
        "selected_request_model": "deepseek-v4-pro",
        "selection_made_before_any_deepseek_generation": True,
        "selection_rule": "Select the sole non-Flash model before generation.",
        "formal_identity_limit": "Provider request identifier only.",
        "private_source_path": "C:\\private\\catalog-response.json",
    }
    payload.update(overrides)
    return _with_self_hash(payload, "manifest_sha256")


def test_deepseek_catalog_public_projection_preserves_model_time_and_selection(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    catalog_path = source / "private" / "deepseek-catalog.json"
    _write_json(catalog_path, _deepseek_catalog_payload())
    spec_path = tmp_path / "spec.json"
    _write_json(
        spec_path,
        {
            "artifact_type": "q3_preregistration_bundle_input_spec",
            "schema_version": 1,
            "entries": [
                {
                    "entry_id": "deepseek_catalog",
                    "source_path": "private/deepseek-catalog.json",
                    "archive_path": "public/deepseek-catalog.json",
                    "transform": "provider_catalog_public",
                }
            ],
        },
    )
    archive_path = tmp_path / "bundle.zip"
    build_bundle(
        source_root=source,
        entries=load_manifest_spec(spec_path),
        archive_path=archive_path,
        record_path=tmp_path / "bundle.json",
    )

    with zipfile.ZipFile(archive_path) as archive:
        projected_bytes = archive.read("public/deepseek-catalog.json")
    projection = strict_json_loads(projected_bytes.decode("utf-8"))
    catalog = projection["catalog"]
    assert catalog["request_started_at_utc"] == "2026-07-19T14:04:50.1407255+00:00"
    assert catalog["request_finished_at_utc"] == "2026-07-19T14:04:51.0281499+00:00"
    assert catalog["models_observed"] == [
        {"id": "deepseek-v4-flash", "object": "model", "owned_by": "deepseek"},
        {"id": "deepseek-v4-pro", "object": "model", "owned_by": "deepseek"},
    ]
    assert catalog["selection_made_before_any_deepseek_generation"] is True
    assert b"SYNTHETIC_DEEPSEEK_API_KEY" not in projected_bytes
    assert b"C:\\\\private" not in projected_bytes


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("selection_rule", "Bearer SYNTHETIC0123456789", "credential pattern"),
        ("formal_identity_limit", "C:\\private\\catalog.json", "absolute filesystem path"),
    ],
)
def test_catalog_public_projection_rejects_secret_or_absolute_path(
    tmp_path: Path,
    field: str,
    value: str,
    error: str,
) -> None:
    source = tmp_path / "source"
    _write_json(
        source / "deepseek-catalog.json",
        _deepseek_catalog_payload(**{field: value}),
    )
    spec_path = tmp_path / "spec.json"
    _write_json(
        spec_path,
        {
            "artifact_type": "q3_preregistration_bundle_input_spec",
            "schema_version": 1,
            "entries": [
                {
                    "entry_id": "deepseek_catalog",
                    "source_path": "deepseek-catalog.json",
                    "archive_path": "public/deepseek-catalog.json",
                    "transform": "provider_catalog_public",
                }
            ],
        },
    )
    with pytest.raises(PreregistrationBundleError, match=error):
        create_design_fingerprint(source, load_manifest_spec(spec_path))


@pytest.mark.parametrize(
    "text",
    [
        '{"a":1,"a":2}',
        '{"value":NaN}',
        '{"value":Infinity}',
        '{"value":1e9999}',
    ],
)
def test_strict_json_rejects_duplicates_and_nonfinite_numbers(text: str) -> None:
    with pytest.raises(ValueError):
        strict_json_loads(text)


@pytest.mark.parametrize("bad_path", ["../secret.json", "private/*.json", "/root/file.json"])
def test_manifest_spec_rejects_escape_glob_and_absolute_paths(
    tmp_path: Path, bad_path: str
) -> None:
    spec = tmp_path / "spec.json"
    _write_json(
        spec,
        {
            "artifact_type": "q3_preregistration_bundle_input_spec",
            "schema_version": 1,
            "entries": [
                {
                    "entry_id": "bad_path",
                    "source_path": bad_path,
                    "archive_path": "safe/file.json",
                    "transform": "raw",
                }
            ],
        },
    )
    with pytest.raises(PreregistrationBundleError):
        load_manifest_spec(spec)


def test_source_json_and_symlink_are_fail_closed(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "duplicate.json").write_text('{"a":1,"a":2}', encoding="utf-8")
    spec = tmp_path / "spec.json"
    _write_json(
        spec,
        {
            "artifact_type": "q3_preregistration_bundle_input_spec",
            "schema_version": 1,
            "entries": [
                {
                    "entry_id": "duplicate_json",
                    "source_path": "duplicate.json",
                    "archive_path": "duplicate.json",
                    "transform": "raw",
                }
            ],
        },
    )
    with pytest.raises(PreregistrationBundleError, match="source JSON is not strict"):
        create_design_fingerprint(source, load_manifest_spec(spec))

    target = source / "target.txt"
    target.write_text("target", encoding="utf-8")
    link = source / "link.txt"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symbolic links are unavailable in this test environment")
    _write_json(
        spec,
        {
            "artifact_type": "q3_preregistration_bundle_input_spec",
            "schema_version": 1,
            "entries": [
                {
                    "entry_id": "symbolic_link",
                    "source_path": "link.txt",
                    "archive_path": "link.txt",
                    "transform": "raw",
                }
            ],
        },
    )
    with pytest.raises(PreregistrationBundleError, match="symbolic-link"):
        create_design_fingerprint(source, load_manifest_spec(spec))


def test_archive_and_sidecar_tampering_are_rejected(tmp_path: Path) -> None:
    _, _, archive, record = _built_fixture(tmp_path)
    tampered_archive = tmp_path / "tampered.zip"
    value = bytearray(archive.read_bytes())
    offset = value.find(b'"alpha": 1')
    assert offset >= 0
    value[offset + len(b'"alpha": ')] = ord("2")
    tampered_archive.write_bytes(value)
    with pytest.raises(PreregistrationBundleError):
        verify_bundle(archive_path=tampered_archive)

    tampered_record = tmp_path / "tampered.json"
    payload = strict_json_loads(record.read_text(encoding="utf-8"))
    payload["archive_size_bytes"] += 1
    _write_json(tampered_record, payload)
    with pytest.raises(PreregistrationBundleError, match="self-hash"):
        verify_bundle(archive_path=archive, record_path=tampered_record)


def _registration_receipt(
    *,
    record: dict[str, object],
    verification: dict[str, object],
    metadata_bytes: bytes,
    service: str = "osf",
) -> dict[str, object]:
    if service == "osf":
        identity = {
            "record_kind": "osf_registration",
            "record_status": "registered",
            "record_id": "abc12",
            "registered_at_utc": "2026-07-19T12:00:00Z",
            "public_record_url": "https://osf.io/abc12/",
            "metadata_url": "https://api.osf.io/v2/registrations/abc12/",
            "archive_download_url": "https://osf.io/abc12/files/osfstorage/bundle.zip",
        }
    else:
        identity = {
            "record_kind": "zenodo_published_record",
            "record_status": "published",
            "record_id": "12345",
            "registered_at_utc": "2026-07-19T12:00:00Z",
            "public_record_url": "https://zenodo.org/records/12345",
            "metadata_url": "https://zenodo.org/api/records/12345",
            "archive_download_url": "https://zenodo.org/records/12345/files/bundle.zip",
        }
    return _with_self_hash(
        {
            "artifact_type": "q3_external_preregistration_receipt",
            "schema_version": 1,
            "service": service,
            **identity,
            "registration_metadata_sha256": _sha256(metadata_bytes),
            "bundle_binding": {
                "archive_sha256": verification["archive_sha256"],
                "archive_size_bytes": verification["archive_size_bytes"],
                "manifest_sha256": verification["manifest_sha256"],
                "manifest_entry_sha256": verification["manifest_entry_sha256"],
                "design_fingerprint_sha256": verification["design_fingerprint_sha256"],
                "bundle_record_sha256": record["bundle_record_sha256"],
            },
        },
        "receipt_sha256",
    )


def test_offline_osf_registration_verifies_independent_download(tmp_path: Path) -> None:
    _, _, archive, record_path = _built_fixture(tmp_path)
    record = strict_json_loads(record_path.read_text(encoding="utf-8"))
    verification = verify_bundle(archive_path=archive, record_path=record_path)
    downloaded = tmp_path / "download" / "registered-bundle.zip"
    downloaded.parent.mkdir()
    shutil.copyfile(archive, downloaded)
    metadata = {
        "data": {
            "type": "registrations",
            "id": "abc12",
            "attributes": {
                "date_registered": "2026-07-19T12:00:00Z",
                "withdrawn": False,
            },
        }
    }
    metadata_path = tmp_path / "osf-registration.json"
    metadata_bytes = _json_bytes(metadata)
    metadata_path.write_bytes(metadata_bytes)
    receipt_path = tmp_path / "receipt.json"
    _write_json(
        receipt_path,
        _registration_receipt(
            record=record,
            verification=verification,
            metadata_bytes=metadata_bytes,
        ),
    )

    result = verify_registration(
        archive_path=archive,
        record_path=record_path,
        receipt_path=receipt_path,
        downloaded_archive_path=downloaded,
        metadata_response_path=metadata_path,
    )
    assert result["verified"] is True
    assert result["record_kind"] == "osf_registration"
    assert result["independent_archive_redownload_verified"] is True


def test_osf_project_and_zenodo_draft_cannot_pass_as_registration(tmp_path: Path) -> None:
    _, _, archive, record_path = _built_fixture(tmp_path)
    record = strict_json_loads(record_path.read_text(encoding="utf-8"))
    verification = verify_bundle(archive_path=archive, record_path=record_path)
    downloaded = tmp_path / "downloaded.zip"
    shutil.copyfile(archive, downloaded)

    osf_project = {
        "data": {
            "type": "nodes",
            "id": "abc12",
            "attributes": {"date_registered": "2026-07-19T12:00:00Z"},
        }
    }
    osf_metadata = tmp_path / "osf-project.json"
    osf_bytes = _json_bytes(osf_project)
    osf_metadata.write_bytes(osf_bytes)
    osf_receipt = tmp_path / "osf-receipt.json"
    _write_json(
        osf_receipt,
        _registration_receipt(
            record=record,
            verification=verification,
            metadata_bytes=osf_bytes,
        ),
    )
    with pytest.raises(PreregistrationBundleError, match="project, not a Registration"):
        verify_registration(
            archive_path=archive,
            record_path=record_path,
            receipt_path=osf_receipt,
            downloaded_archive_path=downloaded,
            metadata_response_path=osf_metadata,
        )

    zenodo_draft = {
        "id": 12345,
        "is_draft": True,
        "metadata": {"publication_date": "2026-07-19"},
    }
    zenodo_metadata = tmp_path / "zenodo-draft.json"
    zenodo_bytes = _json_bytes(zenodo_draft)
    zenodo_metadata.write_bytes(zenodo_bytes)
    zenodo_receipt = tmp_path / "zenodo-receipt.json"
    _write_json(
        zenodo_receipt,
        _registration_receipt(
            record=record,
            verification=verification,
            metadata_bytes=zenodo_bytes,
            service="zenodo",
        ),
    )
    with pytest.raises(PreregistrationBundleError, match="draft/deposition"):
        verify_registration(
            archive_path=archive,
            record_path=record_path,
            receipt_path=zenodo_receipt,
            downloaded_archive_path=downloaded,
            metadata_response_path=zenodo_metadata,
        )
