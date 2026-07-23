from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

import tools.export_llm_conformance_sources as exporter
from tools.export_llm_conformance_sources import (
    ConformanceSourceExportError,
    export_llm_conformance_sources,
)


RAW_ROOT = Path("output/paper_control_plane/llm_conformance")
ANALYSIS_PATH = Path("paper/control_plane/evidence/llm_conformance_analysis.json")
OUTPUT_DIR = Path("paper/control_plane/generated_sources")
CONDITIONS = ("minimal_interface", "control_plane_contract")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _load_json(path: Path) -> dict[str, object]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def _make_repo(root: Path) -> dict[str, str]:
    sources: dict[str, str] = {}
    analysis_rows: list[dict[str, object]] = []
    for task_number in range(1, 21):
        task_id = f"t{task_number:02d}"
        for condition in CONDITIONS:
            for replicate in range(1, 4):
                cell_id = f"{task_id}|{condition}|r{replicate:02d}"
                source = f'CELL_ID = "{cell_id}"\n'
                category = f"category_{task_number:02d}"
                raw_relative = Path(condition) / task_id / f"r{replicate:02d}" / "last_message.json"
                response = {"code": source}
                _write_json(root / RAW_ROOT / raw_relative, response)
                result_path = root / RAW_ROOT / raw_relative.parent / "result.json"
                _write_json(
                    result_path,
                    {
                        "category": category,
                        "condition": condition,
                        "replicate": replicate,
                        "response": response,
                        "task_id": task_id,
                    },
                )
                result_sha256 = _sha256(result_path.read_bytes())
                analysis_rows.append(
                    {
                        "category": category,
                        "cell_id": cell_id,
                        "condition": condition,
                        "replicate": replicate,
                        "result_sha256": result_sha256,
                        "task_id": task_id,
                    }
                )
                sources[cell_id] = source

    analysis = {
        "analyzed_cell_count": 120,
        "artifact_type": "codex_conformance_analysis",
        "cell_manifest": analysis_rows,
        "conditions": list(CONDITIONS),
        "planned_cell_count": 120,
        "schema_version": 1,
        "status": "complete",
    }
    _write_json(root / ANALYSIS_PATH, analysis)
    return sources


def _export(root: Path) -> dict[str, object]:
    return export_llm_conformance_sources(
        repo_root=root,
        raw_root=RAW_ROOT,
        analysis_path=ANALYSIS_PATH,
        output_dir=OUTPUT_DIR,
    )


def _replace_cell_source(root: Path, cell_id: str, source: str) -> None:
    task_id, condition, replicate_id = cell_id.split("|")
    replicate = int(replicate_id.removeprefix("r"))
    cell_root = root / RAW_ROOT / condition / task_id / f"r{replicate:02d}"
    response = {"code": source}
    result = _load_json(cell_root / "result.json")
    result["response"] = response
    _write_json(cell_root / "result.json", result)
    _write_json(cell_root / "last_message.json", response)

    analysis = _load_json(root / ANALYSIS_PATH)
    rows = analysis["cell_manifest"]
    assert isinstance(rows, list)
    row = next(item for item in rows if item["cell_id"] == cell_id)
    row["result_sha256"] = _sha256((cell_root / "result.json").read_bytes())
    _write_json(root / ANALYSIS_PATH, analysis)


def test_exports_exact_sources_with_a_deterministic_casefold_sorted_manifest(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    sources = _make_repo(root)

    first = _export(root)
    manifest_path = root / OUTPUT_DIR / "manifest.json"
    first_manifest_data = manifest_path.read_bytes()
    manifest = json.loads(first_manifest_data.decode("utf-8"))
    rows = manifest["files"]
    row_paths = [row["path"] for row in rows]

    assert first["cell_count"] == 120
    assert manifest["cell_count"] == 120
    assert len(rows) == 120
    assert row_paths == sorted(row_paths, key=lambda value: (value.casefold(), value))
    assert row_paths[0] == "control_plane_contract/t01/r01.py"
    assert row_paths[-1] == "minimal_interface/t20/r03.py"
    for row in rows:
        source = sources[row["cell_id"]].encode("utf-8")
        exported = (root / OUTPUT_DIR / row["path"]).read_bytes()
        assert exported == source
        assert row["bytes"] == len(source)
        assert row["sha256"] == _sha256(source)

    second = _export(root)
    assert manifest_path.read_bytes() == first_manifest_data
    assert second["manifest_sha256"] == first["manifest_sha256"]
    sibling_names = sorted(os.listdir(root / OUTPUT_DIR.parent), key=str.casefold)
    assert all(not name.startswith(".generated-sources-") for name in sibling_names)


@pytest.mark.parametrize(
    ("failure", "message"),
    (
        ("missing", "missing or not a regular file"),
        ("duplicate", "analysis contains duplicate cell"),
        ("hash", "result hash mismatch"),
    ),
)
def test_missing_duplicate_and_hash_mismatch_fail_closed(
    tmp_path: Path, failure: str, message: str
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _make_repo(root)
    output = root / OUTPUT_DIR
    output.mkdir(parents=True)
    sentinel = output / "previous.txt"
    sentinel.write_text("previous\n", encoding="utf-8")

    if failure == "missing":
        (root / RAW_ROOT / "minimal_interface/t01/r01/last_message.json").unlink()
    elif failure == "duplicate":
        analysis = _load_json(root / ANALYSIS_PATH)
        rows = analysis["cell_manifest"]
        assert isinstance(rows, list)
        rows[-1] = dict(rows[0])
        _write_json(root / ANALYSIS_PATH, analysis)
    else:
        result_path = root / RAW_ROOT / "minimal_interface/t01/r01/result.json"
        result = _load_json(result_path)
        result["tampered"] = True
        _write_json(result_path, result)

    with pytest.raises(ConformanceSourceExportError, match=message):
        _export(root)
    assert sentinel.read_text(encoding="utf-8") == "previous\n"
    assert sorted(os.listdir(output), key=str.casefold) == ["previous.txt"]


def test_sensitive_source_is_rejected_before_output(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _make_repo(root)
    key = "API_" + "KEY"
    token = "s" + "k-" + "ABCDEFGHIJKLMNOPQRST"
    source = f'{key} = "{token}"\n'
    _replace_cell_source(root, "t01|minimal_interface|r01", source)

    with pytest.raises(ConformanceSourceExportError, match="sensitive content detected"):
        _export(root)
    assert not (root / OUTPUT_DIR).exists()


def test_last_message_must_equal_hash_bound_result_response(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _make_repo(root)
    message_path = root / RAW_ROOT / "minimal_interface/t01/r01/last_message.json"
    _write_json(message_path, {"code": "DIFFERENT = True\n"})

    with pytest.raises(ConformanceSourceExportError, match="differs from result.response"):
        _export(root)
    assert not (root / OUTPUT_DIR).exists()


def test_linked_source_path_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _make_repo(root)
    linked = root / RAW_ROOT / "minimal_interface/t01/r01/last_message.json"
    original_is_symlink = Path.is_symlink
    monkeypatch.setattr(
        Path,
        "is_symlink",
        lambda path: path == linked or original_is_symlink(path),
    )

    with pytest.raises(ConformanceSourceExportError, match="linked paths are not allowed"):
        _export(root)
    assert not (root / OUTPUT_DIR).exists()


def test_publish_failure_restores_previous_complete_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _make_repo(root)
    _export(root)
    output = root / OUTPUT_DIR
    old_manifest = (output / "manifest.json").read_bytes()
    old_source = (output / "minimal_interface/t01/r01.py").read_bytes()

    new_source = 'CELL_ID = "t01|minimal_interface|r01-updated"\n'
    _replace_cell_source(root, "t01|minimal_interface|r01", new_source)

    real_replace = os.replace

    def fail_staging_publish(source: str | Path, destination: str | Path) -> None:
        source_path = Path(source)
        if source_path.name.startswith(".generated-sources-staging-"):
            raise OSError("injected publish failure")
        real_replace(source, destination)

    monkeypatch.setattr(exporter.os, "replace", fail_staging_publish)
    with pytest.raises(ConformanceSourceExportError, match="previous output was restored"):
        _export(root)

    assert (output / "manifest.json").read_bytes() == old_manifest
    assert (output / "minimal_interface/t01/r01.py").read_bytes() == old_source
    sibling_names = sorted(os.listdir(output.parent), key=str.casefold)
    assert all(not name.startswith(".generated-sources-") for name in sibling_names)


def test_initial_publish_retries_transient_permission_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _make_repo(root)
    real_replace = os.replace
    staging_publish_calls = 0

    def transient_permission_error(source: str | Path, destination: str | Path) -> None:
        nonlocal staging_publish_calls
        if Path(source).name.startswith(".generated-sources-staging-"):
            staging_publish_calls += 1
            if staging_publish_calls == 1:
                raise PermissionError("injected transient directory handle contention")
        real_replace(source, destination)

    monkeypatch.setattr(exporter.os, "replace", transient_permission_error)
    monkeypatch.setattr(exporter.time, "sleep", lambda _delay: None)

    _export(root)

    assert staging_publish_calls == 2
    assert (root / OUTPUT_DIR / "manifest.json").is_file()
