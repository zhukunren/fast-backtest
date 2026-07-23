from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from tools.export_paper_review_bundle import (
    ARTIFACT_MANIFEST_SCOPE,
    ARTIFACT_MANIFEST_PATH,
    EVIDENCE_ROOT,
    GENERATED_SOURCE_MANIFEST_PATH,
    GENERATED_SOURCE_ROOT,
    FIXED_ZIP_TIMESTAMP,
    LLM_ANALYSIS_EVIDENCE_PATH,
    MANIFEST_PATH,
    NATURAL_AUDIT_EVIDENCE_PATH,
    PAPER_EVIDENCE_FILES,
    PAPER_NATURAL_CONTROL_FILES,
    PAPER_OPTIONAL_FILES,
    REQUIRED_FILE_PATHS,
    ReviewBundleError,
    _resolve_source_file,
    export_paper_review_bundle,
    main,
    refresh_artifact_manifest,
)


NATURAL_AUDIT_BOUND_PATHS = {
    "core/strategy_spec.py",
    "paper/control_plane/natural_corpus_audit_protocol.json",
    "strategies/code_security.py",
    "strategies/static_check.py",
    "strategies/strategy_loader.py",
    "tests_support/paper_runtime_oracles.py",
    "tools/paper_natural_corpus_audit.py",
    "tools/paper_runtime_oracle.py",
}


def _write(path: Path, data: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data, encoding="utf-8")


def _fixture_content(relative: Path) -> str:
    if relative.suffix == ".json":
        if relative.name == "codex_output_schema.json":
            return json.dumps({"$schema": "https://json-schema.org/draft/2020-12/schema"}) + "\n"
        return "{}\n"
    if relative.suffix == ".bib":
        return "@misc{fixture, url={https://www.jstor.org/stable/fixture}}\n"
    if relative.suffix == ".tex":
        return "Passwords, tokens, and provider URLs must not be published.\n"
    return "# deterministic review fixture\n"


def _make_repo(
    root: Path,
    *,
    include_optional: bool,
    include_artifact_manifest: bool = True,
) -> set[str]:
    root.mkdir(parents=True)
    expected: set[str] = set()
    for relative in REQUIRED_FILE_PATHS:
        _write(root / relative, _fixture_content(relative))
        expected.add(relative.as_posix())

    source_rows: list[dict[str, object]] = []
    analysis_rows: list[dict[str, object]] = []
    audit_rows: list[dict[str, object]] = []
    for condition in ("control_plane_contract", "minimal_interface"):
        for task_number in range(1, 21):
            for replicate in range(1, 4):
                task_id = f"t{task_number:02d}"
                cell_id = f"{task_id}|{condition}|r{replicate:02d}"
                category = f"category_{task_number:02d}"
                result_sha256 = _sha256(f"result:{cell_id}".encode())
                relative = Path(condition) / task_id / f"r{replicate:02d}.py"
                data = f'CELL_ID = "{cell_id}"\n'.encode()
                _write(root / GENERATED_SOURCE_ROOT / relative, data)
                common = {
                    "category": category,
                    "cell_id": cell_id,
                    "condition": condition,
                    "replicate": replicate,
                    "result_sha256": result_sha256,
                    "task_id": task_id,
                }
                analysis_rows.append(dict(common))
                audit_rows.append({**common, "source_sha256": _sha256(data)})
                source_rows.append(
                    {
                        **common,
                        "bytes": len(data),
                        "path": relative.as_posix(),
                        "sha256": _sha256(data),
                        "source_path": (
                            "output/paper_control_plane/llm_conformance/"
                            f"{condition}/{task_id}/r{replicate:02d}/last_message.json"
                        ),
                    }
                )
                expected.add((GENERATED_SOURCE_ROOT / relative).as_posix())

    control_rows = [
        {
            "source_path": relative.as_posix(),
            "source_sha256": _sha256(
                (root / relative).read_text(encoding="utf-8").encode("utf-8")
            ),
        }
        for relative in PAPER_NATURAL_CONTROL_FILES
    ]
    for index, relative in enumerate(PAPER_EVIDENCE_FILES, start=1):
        if relative == LLM_ANALYSIS_EVIDENCE_PATH:
            payload: dict[str, object] = {"cell_manifest": analysis_rows}
        elif relative == NATURAL_AUDIT_EVIDENCE_PATH:
            payload = {
                "analysis_sha256": _sha256(
                    (root / LLM_ANALYSIS_EVIDENCE_PATH).read_bytes()
                ),
                "artifact_type": "natural_llm_corpus_runtime_audit",
                "audit_protocol_sha256": "a" * 64,
                "deterministic_results_sha256": "b" * 64,
                "raw_cell_count": len(audit_rows),
                "repository_controls": {
                    "module_count": len(control_rows),
                    "rows": control_rows,
                },
                "repository_identity": {
                    "commit": "c" * 40,
                    "dirty": True,
                    "status_sha256": "d" * 64,
                },
                "rows": audit_rows,
                "runtime_environment": {
                    "dependencies": {"numpy": "fixture", "pandas": "fixture"},
                    "os": "fixture",
                    "python_implementation": "CPython",
                    "python_version": "fixture",
                },
                "schema_version": 2,
                "status": "complete",
            }
        else:
            payload = {"aggregate": index}
        _write(root / relative, json.dumps(payload, indent=2, sort_keys=True) + "\n")
        expected.add(relative.as_posix())

    _write(
        root / GENERATED_SOURCE_MANIFEST_PATH,
        json.dumps(
            {
                "analysis": {
                    "path": LLM_ANALYSIS_EVIDENCE_PATH.as_posix(),
                    "sha256": _sha256((root / LLM_ANALYSIS_EVIDENCE_PATH).read_bytes()),
                },
                "artifact_type": "llm_conformance_generated_source_manifest",
                "cell_count": len(source_rows),
                "files": source_rows,
                "manifest_scope": "generated Python source files excluding this manifest",
                "schema_version": 1,
                "source_root": "output/paper_control_plane/llm_conformance",
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )
    expected.add(GENERATED_SOURCE_MANIFEST_PATH.as_posix())

    if include_optional:
        enhancement, pdf = PAPER_OPTIONAL_FILES
        _write(root / enhancement, json.dumps({"enhancement": True}, sort_keys=True) + "\n")
        _write(root / pdf, b"%PDF-1.7\nreview fixture\n%%EOF\n")
        expected.update({enhancement.as_posix(), pdf.as_posix()})
    if include_artifact_manifest:
        rows = [
            {
                "bytes": (root / relative).stat().st_size,
                "path": relative,
                "sha256": _sha256((root / relative).read_bytes()),
            }
            for relative in sorted(expected, key=lambda value: (value.casefold(), value))
        ]
        _write(
            root / ARTIFACT_MANIFEST_PATH,
            json.dumps(
                {
                    "artifact_type": "control_plane_paper_artifact_manifest",
                    "file_count_excluding_this_manifest": len(rows),
                    "files": rows,
                    "manifest_scope": ARTIFACT_MANIFEST_SCOPE,
                    "schema_version": 3,
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
        )
        expected.add(ARTIFACT_MANIFEST_PATH.as_posix())
    return expected


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_natural_audit_bound_dependencies_are_explicitly_allowlisted() -> None:
    allowlisted = {path.as_posix() for path in REQUIRED_FILE_PATHS}
    assert NATURAL_AUDIT_BOUND_PATHS <= allowlisted


def test_artifact_manifest_must_match_exported_payload(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    expected = _make_repo(
        root,
        include_optional=True,
        include_artifact_manifest=False,
    )
    rows = [
        {
            "bytes": (root / relative).stat().st_size,
            "path": relative,
            "sha256": _sha256((root / relative).read_bytes()),
        }
        for relative in sorted(expected, key=lambda value: (value.casefold(), value))
    ]
    _write(
        root / ARTIFACT_MANIFEST_PATH,
        json.dumps(
            {
                "artifact_type": "control_plane_paper_artifact_manifest",
                "file_count_excluding_this_manifest": len(rows),
                "files": rows,
                "manifest_scope": ARTIFACT_MANIFEST_SCOPE,
                "schema_version": 3,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )

    result = export_paper_review_bundle(
        repo_root=root,
        output_dir=Path("output/review"),
        zip_path=Path("output/review.zip"),
    )
    assert result["file_count"] == len(expected) + 1

    stale_path = root / next(iter(sorted(expected, key=str.casefold)))
    stale_path.write_bytes(stale_path.read_bytes() + b"stale\n")
    with pytest.raises(ReviewBundleError, match="artifact manifest identity mismatch"):
        export_paper_review_bundle(
            repo_root=root,
            output_dir=Path("output/review-stale"),
            zip_path=Path("output/review-stale.zip"),
        )

    refresh = refresh_artifact_manifest(root)
    assert refresh["file_count"] == len(expected)
    refreshed_payload = json.loads(
        (root / ARTIFACT_MANIFEST_PATH).read_text(encoding="utf-8")
    )
    assert refreshed_payload["manifest_scope"] == ARTIFACT_MANIFEST_SCOPE
    assert (
        refreshed_payload["natural_corpus_audit_identity"]["deterministic_results_sha256"]
        == "b" * 64
    )
    assert refreshed_payload["repository_identity"]["commit"] == "c" * 40
    repaired = export_paper_review_bundle(
        repo_root=root,
        output_dir=Path("output/review-repaired"),
        zip_path=Path("output/review-repaired.zip"),
    )
    assert repaired["file_count"] == len(expected) + 1


def test_ordinary_export_requires_manifest_but_explicit_refresh_can_create_it(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    expected = _make_repo(
        root,
        include_optional=False,
        include_artifact_manifest=False,
    )

    with pytest.raises(ReviewBundleError, match="artifact manifest is required"):
        export_paper_review_bundle(
            repo_root=root,
            output_dir=Path("output/review-missing-manifest"),
            zip_path=Path("output/review-missing-manifest.zip"),
        )
    assert not (root / ARTIFACT_MANIFEST_PATH).exists()

    refresh = refresh_artifact_manifest(root)
    assert refresh["file_count"] == len(expected)
    assert (root / ARTIFACT_MANIFEST_PATH).is_file()

    exported = export_paper_review_bundle(
        repo_root=root,
        output_dir=Path("output/review-created-manifest"),
        zip_path=Path("output/review-created-manifest.zip"),
    )
    assert exported["file_count"] == len(expected) + 1


def test_export_is_allowlisted_manifested_and_byte_deterministic(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    expected = _make_repo(root, include_optional=True)

    first = export_paper_review_bundle(
        repo_root=root,
        output_dir=Path("output/review-a"),
        zip_path=Path("output/review-a.zip"),
    )
    second = export_paper_review_bundle(
        repo_root=root,
        output_dir=Path("output/review-b"),
        zip_path=Path("output/review-b.zip"),
    )

    first_dir = Path(str(first["output_dir"]))
    first_zip = Path(str(first["zip_path"]))
    second_zip = Path(str(second["zip_path"]))
    manifest = json.loads((first_dir / MANIFEST_PATH).read_text(encoding="utf-8"))
    rows = manifest["files"]
    row_paths = [row["path"] for row in rows]

    assert set(row_paths) == expected
    assert row_paths == sorted(row_paths, key=lambda value: (value.casefold(), value))
    assert MANIFEST_PATH.as_posix() not in row_paths
    assert first["file_count"] == len(expected)
    for row in rows:
        payload = (first_dir / row["path"]).read_bytes()
        assert row["bytes"] == len(payload)
        assert row["sha256"] == _sha256(payload)

    assert first_zip.read_bytes() == second_zip.read_bytes()
    assert first["zip_sha256"] == second["zip_sha256"]
    with zipfile.ZipFile(first_zip) as archive:
        infos = archive.infolist()
        names = [info.filename for info in infos]
        assert names == sorted(names, key=lambda value: (value.casefold(), value))
        assert set(names) == {MANIFEST_PATH.as_posix(), *expected}
        assert all(info.date_time == FIXED_ZIP_TIMESTAMP for info in infos)
        assert archive.read(MANIFEST_PATH.as_posix()) == (first_dir / MANIFEST_PATH).read_bytes()


def test_future_evidence_is_not_included_in_completed_paper_bundle(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    expected = _make_repo(root, include_optional=False)
    future_evidence = EVIDENCE_ROOT / "q3_power_sensitivity.json"
    _write(root / future_evidence, json.dumps({"status": "prospective"}) + "\n")

    result = export_paper_review_bundle(
        repo_root=root,
        output_dir=Path("output/review"),
        zip_path=Path("output/review.zip"),
    )

    output_dir = Path(str(result["output_dir"]))
    manifest = json.loads((output_dir / MANIFEST_PATH).read_text(encoding="utf-8"))
    assert {row["path"] for row in manifest["files"]} == expected
    assert not (output_dir / future_evidence).exists()


def test_cli_supports_custom_root_and_optional_files_are_optional(tmp_path: Path, capsys) -> None:
    root = tmp_path / "repo"
    expected = _make_repo(root, include_optional=False)

    returncode = main(
        [
            "--repo-root",
            str(root),
            "--output-dir",
            "output/custom-review",
            "--zip-path",
            "output/custom-review.zip",
        ]
    )

    assert returncode == 0
    result = json.loads(capsys.readouterr().out)
    assert result["file_count"] == len(expected)
    assert Path(result["output_dir"]).is_dir()
    assert Path(result["zip_path"]).is_file()
    assert not any((Path(result["output_dir"]) / relative).exists() for relative in PAPER_OPTIONAL_FILES)


def _credential_payload() -> str:
    key = "api_" + "key"
    value = "sk" + "-" + "a" * 24
    return json.dumps({key: value})


def _provider_url_payload() -> str:
    key = "provider_" + "url"
    value = "https:" + "//private-provider.invalid/v1"
    return json.dumps({key: value})


def _credential_url_payload() -> str:
    value = "https:" + "//reviewer:private@www.jstor.org/stable/fixture"
    return json.dumps({"citation": value})


def _authorization_bearer_payload() -> str:
    key = "authoriz" + "ation"
    value = "bear" + "er " + "a" * 24
    return json.dumps({key: value})


def _windows_path_payload() -> str:
    value = "C" + ":" + chr(92) + "Users" + chr(92) + "private" + chr(92) + "panel.json"
    return json.dumps({"path": value})


def _unc_path_payload() -> str:
    value = chr(92) * 2 + "private-server" + chr(92) + "share" + chr(92) + "panel.json"
    return json.dumps({"path": value})


@pytest.mark.parametrize(
    ("payload_factory", "message"),
    [
        (_credential_payload, "credential"),
        (_provider_url_payload, "provider URL"),
        (_credential_url_payload, "credential-bearing URL"),
        (_authorization_bearer_payload, "bearer credential"),
        (_windows_path_payload, "Windows absolute path"),
        (_unc_path_payload, "UNC path"),
    ],
)
def test_sensitive_text_is_blocked_before_existing_output_is_replaced(
    tmp_path: Path,
    payload_factory,
    message: str,
) -> None:
    root = tmp_path / "repo"
    _make_repo(root, include_optional=False)
    _write(root / PAPER_EVIDENCE_FILES[0], payload_factory())
    output = root / "output" / "review"
    _write(output / "sentinel.txt", "keep\n")

    with pytest.raises(ReviewBundleError, match=message):
        export_paper_review_bundle(
            repo_root=root,
            output_dir=output,
            zip_path=root / "output" / "review.zip",
        )

    assert (output / "sentinel.txt").read_text(encoding="utf-8") == "keep\n"
    assert not (root / "output" / "review.zip").exists()


def test_source_and_output_path_escape_are_rejected(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _make_repo(root, include_optional=False)

    with pytest.raises(ReviewBundleError, match="escapes repository root"):
        _resolve_source_file(root.resolve(), Path("../outside.json"), required=True)
    with pytest.raises(ReviewBundleError, match="repository output directory"):
        export_paper_review_bundle(
            repo_root=root,
            output_dir=tmp_path / "outside-review",
            zip_path=root / "output" / "review.zip",
        )


def test_evidence_symlink_is_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "repo"
    _make_repo(root, include_optional=False)
    link = root / PAPER_EVIDENCE_FILES[0]
    original_is_symlink = Path.is_symlink
    monkeypatch.setattr(
        Path,
        "is_symlink",
        lambda path: path == link or original_is_symlink(path),
    )

    with pytest.raises(ReviewBundleError, match="symbolic links"):
        export_paper_review_bundle(
            repo_root=root,
            output_dir=root / "output" / "review",
            zip_path=root / "output" / "review.zip",
        )
