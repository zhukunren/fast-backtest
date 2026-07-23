from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import tools.paper_natural_corpus_audit as audit
from tools.paper_natural_corpus_audit import (
    ANALYSIS_PATH,
    AUDIT_PROTOCOL_PATH,
    SOURCE_MANIFEST_PATH,
    _evaluator_identity,
    _runtime_environment_identity,
    inspect_v1_interface,
    load_frozen_cells,
    repository_strategy_paths,
)


def _copied_source_manifest(tmp_path: Path) -> Path:
    target = tmp_path / "generated_sources"
    shutil.copytree(SOURCE_MANIFEST_PATH.parent, target)
    return target / "manifest.json"


def _rewrite_manifest(path: Path, mutate: object) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(mutate, tuple)
    operation, value = mutate
    if operation == "reverse":
        payload["files"] = list(reversed(payload["files"]))
    else:
        payload["files"][0][operation] = value
    path.write_text(
        json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def test_committed_manifest_loads_exact_120_sources_without_raw_results() -> None:
    cells = load_frozen_cells(analysis_path=ANALYSIS_PATH)
    analysis = json.loads(ANALYSIS_PATH.read_text(encoding="utf-8"))
    analysis_by_id = {row["cell_id"]: row for row in analysis["cell_manifest"]}

    assert len(cells) == 120
    assert {cell["cell_id"] for cell in cells} == set(analysis_by_id)
    assert all(cell["source_path"].is_relative_to(SOURCE_MANIFEST_PATH.parent) for cell in cells)
    assert all(cell["source_path"].read_bytes() == cell["source_bytes"] for cell in cells)
    assert all(
        cell["original_evaluation"] == analysis_by_id[cell["cell_id"]]["evaluation"]
        for cell in cells
    )


@pytest.mark.parametrize(
    ("mutation", "message"),
    (
        (("reverse", None), "casefold sorted"),
        (("result_sha256", "0" * 64), "result_sha256 mismatch"),
        (("bytes", 0), "source byte length mismatch"),
        (("sha256", "0" * 64), "source hash mismatch"),
        (("path", "../escaped.py"), "generated source.*path"),
    ),
)
def test_source_manifest_tampering_fails_closed(
    tmp_path: Path, mutation: tuple[str, object], message: str
) -> None:
    manifest_path = _copied_source_manifest(tmp_path)
    _rewrite_manifest(manifest_path, mutation)

    with pytest.raises(ValueError, match=message):
        load_frozen_cells(
            analysis_path=ANALYSIS_PATH,
            source_manifest_path=manifest_path,
        )


def test_source_manifest_cell_set_must_exactly_match_analysis(tmp_path: Path) -> None:
    manifest_path = _copied_source_manifest(tmp_path)
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    row = payload["files"][0]
    row["cell_id"] = "t99|control_plane_contract|r01"
    row["task_id"] = "t99"
    manifest_path.write_text(
        json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="source manifest cell set mismatch"):
        load_frozen_cells(
            analysis_path=ANALYSIS_PATH,
            source_manifest_path=manifest_path,
        )


def test_unmanifested_python_source_is_rejected(tmp_path: Path) -> None:
    manifest_path = _copied_source_manifest(tmp_path)
    (manifest_path.parent / "extra.PY").write_text("EXTRA = True\n", encoding="utf-8")

    with pytest.raises(ValueError, match="generated Python source set mismatch"):
        load_frozen_cells(
            analysis_path=ANALYSIS_PATH,
            source_manifest_path=manifest_path,
        )


def test_linked_generated_source_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest_path = _copied_source_manifest(tmp_path)
    linked = (manifest_path.parent / "control_plane_contract/t01/r01.py").absolute()
    original = audit._is_link_like
    monkeypatch.setattr(
        audit,
        "_is_link_like",
        lambda path: Path(path).absolute() == linked or original(path),
    )

    with pytest.raises(ValueError, match="linked paths are not allowed"):
        load_frozen_cells(
            analysis_path=ANALYSIS_PATH,
            source_manifest_path=manifest_path,
        )


def test_raw_root_is_an_explicit_fallback(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    sentinel = [{"cell_id": "fallback"}]
    monkeypatch.setattr(audit, "_analysis_cells", lambda _path: ({}, "0" * 64))
    monkeypatch.setattr(
        audit,
        "_load_cells_from_raw_results",
        lambda **_kwargs: sentinel,
    )
    monkeypatch.setattr(
        audit,
        "_load_cells_from_source_manifest",
        lambda **_kwargs: pytest.fail("committed manifest loader should not run"),
    )

    assert load_frozen_cells(analysis_path=tmp_path / "analysis.json", raw_root=tmp_path) is sentinel


def test_interface_inspection_accepts_canonical_v1_binding() -> None:
    source = '''
from strategies.factory import create_strategy_class

STRATEGY_META = {"sort_spec": ["-score"]}

def trade_function(df):
    return df

Strategy = create_strategy_class(trade_function=trade_function, strategy_meta=STRATEGY_META)
'''
    result = inspect_v1_interface(source)

    assert result["syntax_ok"] is True
    assert result["v1_strategy_binding_present"] is True
    assert result["sort_spec_shape_valid"] is True
    assert result["unresolved_import_modules"] == []
    assert result["interface_binding_gate"] is True


def test_interface_inspection_rejects_observed_prompt_only_shape() -> None:
    source = '''
from strategy_helpers import finalize_signals, preprocess_ohlcv

STRATEGY_META = {"sort_spec": {"column": "score", "ascending": False}}

def trade_function(df):
    return finalize_signals(preprocess_ohlcv(df), False, False)
'''
    result = inspect_v1_interface(source)

    assert result["syntax_ok"] is True
    assert result["v1_strategy_binding_present"] is False
    assert result["sort_spec_shape_valid"] is False
    assert result["unresolved_import_modules"] == ["strategy_helpers"]
    assert result["interface_binding_gate"] is False


def test_interface_inspection_reads_class_level_strategy_meta() -> None:
    source = '''
from strategies.base import BaseStrategy

class Strategy(BaseStrategy):
    STRATEGY_META = {"sort_spec": ["-score"]}

    def trade_function(self, df):
        return df
'''
    result = inspect_v1_interface(source)

    assert result["v1_strategy_binding_present"] is True
    assert result["sort_spec_shape_valid"] is True
    assert result["unresolved_import_modules"] == []
    assert result["interface_binding_gate"] is True


def test_interface_inspection_reads_sort_spec_beside_dynamic_metadata() -> None:
    source = '''
from strategies.factory import create_strategy_class

PARAMS = {"portfolio_num_j": 2}
STRATEGY_META = {
    "sort_spec": ["-score"],
    "portfolio_num_j": max(2, PARAMS["portfolio_num_j"]),
    "runtime_parameters": dict(PARAMS),
}

def trade_function(df):
    return df

Strategy = create_strategy_class(trade_function=trade_function, strategy_meta=STRATEGY_META)
'''
    result = inspect_v1_interface(source)

    assert result["v1_strategy_binding_present"] is True
    assert result["sort_spec_shape_valid"] is True
    assert result["unresolved_import_modules"] == []
    assert result["interface_binding_gate"] is True


def test_repository_strategy_control_paths_are_sorted_and_exclude_helpers() -> None:
    paths = repository_strategy_paths()
    relative = [path.relative_to(path.parents[2]).as_posix() for path in paths]

    assert paths
    assert relative == sorted(relative, key=str.casefold)
    assert all(path.name not in {"__init__.py", "common.py"} for path in paths)
    assert all(not path.name.startswith("_") for path in paths)


def test_retrospective_audit_protocol_and_evaluator_identity_are_explicit() -> None:
    protocol = json.loads(AUDIT_PROTOCOL_PATH.read_text(encoding="utf-8"))
    identity = _evaluator_identity()
    paths = [row["path"] for row in identity["files"]]

    assert protocol["status"] == "post_hoc_specification"
    assert protocol["corpus"]["expected_source_count"] == 120
    assert AUDIT_PROTOCOL_PATH.relative_to(AUDIT_PROTOCOL_PATH.parents[2]).as_posix() in paths
    assert paths == sorted(paths, key=str.casefold)
    assert all(len(row["sha256"]) == 64 for row in identity["files"])


def test_runtime_environment_identity_has_no_absolute_executable_path() -> None:
    identity = _runtime_environment_identity()

    assert identity["python_version"]
    assert identity["python_implementation"]
    assert set(identity["dependencies"]) == {"numpy", "pandas"}
    assert "executable" not in identity
