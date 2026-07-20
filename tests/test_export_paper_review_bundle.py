from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from tools.export_paper_review_bundle import (
    ARTIFACT_MANIFEST_PATH,
    EVIDENCE_ROOT,
    FIXED_ZIP_TIMESTAMP,
    MANIFEST_PATH,
    PAPER_OPTIONAL_FILES,
    REQUIRED_FILE_PATHS,
    ReviewBundleError,
    _resolve_source_file,
    export_paper_review_bundle,
    main,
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


def _make_repo(root: Path, *, include_optional: bool) -> set[str]:
    root.mkdir(parents=True)
    expected: set[str] = set()
    for relative in REQUIRED_FILE_PATHS:
        _write(root / relative, _fixture_content(relative))
        expected.add(relative.as_posix())

    evidence_files = (
        EVIDENCE_ROOT / "aggregate_b.json",
        EVIDENCE_ROOT / "nested" / "aggregate_a.json",
    )
    for index, relative in enumerate(evidence_files, start=1):
        _write(root / relative, json.dumps({"aggregate": index}, sort_keys=True) + "\n")
        expected.add(relative.as_posix())

    if include_optional:
        enhancement, pdf = PAPER_OPTIONAL_FILES
        _write(root / enhancement, json.dumps({"enhancement": True}, sort_keys=True) + "\n")
        _write(root / pdf, b"%PDF-1.7\nreview fixture\n%%EOF\n")
        expected.update({enhancement.as_posix(), pdf.as_posix()})
    return expected


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_natural_audit_bound_dependencies_are_explicitly_allowlisted() -> None:
    allowlisted = {path.as_posix() for path in REQUIRED_FILE_PATHS}
    assert NATURAL_AUDIT_BOUND_PATHS <= allowlisted


def test_artifact_manifest_must_match_exported_payload(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    expected = _make_repo(root, include_optional=True)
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
        json.dumps({"files": rows}, indent=2, sort_keys=True) + "\n",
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
    _write(root / EVIDENCE_ROOT / "leak.json", payload_factory())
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
    link = root / EVIDENCE_ROOT / "linked.json"
    _write(link, "{}\n")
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
