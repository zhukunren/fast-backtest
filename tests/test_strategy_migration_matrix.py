from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.strategy_migration_matrix import (
    audit_matrix,
    bind_run_identities,
    compare_matrices,
    freeze_matrix,
    inventory_sources,
    _sha256_json,
)
from tools.strategy_migration_digest import MigrationDigestError


RUN_IDENTITY = {
    "data_identity": {"dataset_id": "fixture", "panel_sha256": "1" * 64},
    "window": {"start": "2024-01-01", "end": "2024-01-05"},
    "calendar_identity": "calendar-fixture",
    "universe_identity": "universe-fixture",
    "sort_spec": ["-score", "stock_code"],
    "thresholds": {"top_n": 4},
    "signal_timing": "after_close_next_open",
    "engine": "legacy",
}


def _owner(name: str, *, source: str = "a", status: str = "equivalent") -> dict:
    stage_hashes = {
        stage: str(index) * 64
        for index, stage in enumerate(("features", "market", "raw_signal", "topn"), start=1)
    }
    return {
        "owner": name,
        "source_path": name,
        "config_path": "config/config.ini",
        "source_sha256": source * 64,
        "config_sha256": "b" * 64,
        "run_identity": RUN_IDENTITY,
        "migration_status": status,
        "stage_digest": stage_hashes,
        "financial_digest": "c" * 64,
    }


def _matrix(*owners: dict) -> dict:
    return {
        "schema_version": 1,
        "kind": "strategy_migration_matrix",
        "run_identity": {"scope": "per_owner"},
        "owners": list(owners),
    }


def _write(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=True), encoding="utf-8")


def test_inventory_is_sorted_and_discovers_strategy_classes_without_importing_them(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / "strategy_library" / "generated").mkdir(parents=True)
    (root / "web" / "strategy_library" / "demo").mkdir(parents=True)
    source = "class Strategy:\n    pass\n"
    (root / "strategy_library" / "generated" / "z.py").write_text(source, encoding="utf-8")
    (root / "strategy_library" / "generated" / "a.py").write_text(source, encoding="utf-8")
    (root / "web" / "strategy_library" / "demo" / "strategy.py").write_text(source, encoding="utf-8")
    (root / "web" / "strategy_library" / "demo" / "config.ini").write_text("[backtest]\n", encoding="utf-8")

    matrix = inventory_sources(root, source_roots=("strategy_library", "web/strategy_library"))

    assert matrix["status"] == "inventory_only"
    assert matrix["scope"] == "custom"
    assert matrix["owner_count"] == 3
    assert [owner["owner"] for owner in matrix["owners"]] == sorted(
        [owner["owner"] for owner in matrix["owners"]], key=str.casefold
    )
    assert matrix["owners"][-1]["config_sha256"] is not None


def test_default_inventory_scope_is_web_strategy_library(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / "strategy_library" / "generated").mkdir(parents=True)
    (root / "web" / "strategy_library" / "demo").mkdir(parents=True)
    (root / "strategy_library" / "generated" / "root.py").write_text(
        "class Strategy:\n    pass\n", encoding="utf-8"
    )
    (root / "web" / "strategy_library" / "demo" / "strategy.py").write_text(
        "class Strategy:\n    pass\n", encoding="utf-8"
    )
    (root / "web" / "strategy_library" / "demo" / "config.ini").write_text(
        "[backtest]\n", encoding="utf-8"
    )

    matrix = inventory_sources(root)

    assert matrix["owner_count"] == 1
    assert matrix["owners"][0]["owner"] == "web/strategy_library/demo/strategy.py"
    assert matrix["scope"] == "web_strategy_library"


def test_repository_default_inventory_is_the_27_owner_web_scope() -> None:
    repo_root = Path(__file__).resolve().parents[1]

    matrix = inventory_sources(repo_root)

    assert matrix["owner_count"] == 27
    assert all(owner["owner"].startswith("web/strategy_library/") for owner in matrix["owners"])


def test_web_scope_rejects_explicit_root_owner(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / "strategy_library" / "generated").mkdir(parents=True)
    (root / "web" / "strategy_library" / "demo").mkdir(parents=True)
    source = "class Strategy:\n    pass\n"
    (root / "strategy_library" / "generated" / "root.py").write_text(source, encoding="utf-8")
    (root / "web" / "strategy_library" / "demo" / "strategy.py").write_text(source, encoding="utf-8")
    (root / "web" / "strategy_library" / "demo" / "config.ini").write_text(
        "[backtest]\n", encoding="utf-8"
    )

    with pytest.raises(MigrationDigestError, match="out-of-scope"):
        inventory_sources(
            root,
            source_roots=("strategy_library", "web/strategy_library"),
            scope="web_strategy_library",
        )


def test_compare_rejects_scope_drift(tmp_path: Path) -> None:
    baseline = tmp_path / "baseline.json"
    candidate = tmp_path / "candidate.json"
    baseline_payload = _matrix(_owner("web/strategy_library/demo/strategy.py"))
    candidate_payload = _matrix(_owner("web/strategy_library/demo/strategy.py"))
    baseline_payload["scope"] = "web_strategy_library"
    candidate_payload["scope"] = "custom"
    _write(baseline, baseline_payload)
    _write(candidate, candidate_payload)
    freeze_matrix(baseline, tmp_path / "baseline.frozen.json")
    freeze_matrix(candidate, tmp_path / "candidate.frozen.json")

    comparison = compare_matrices(
        tmp_path / "baseline.frozen.json",
        tmp_path / "candidate.frozen.json",
    )

    assert comparison["equal"] is False
    assert comparison["first_difference"] == {
        "kind": "scope",
        "baseline": "web_strategy_library",
        "candidate": "custom",
    }


def test_freeze_requires_complete_run_and_config_identity(tmp_path: Path) -> None:
    payload = _matrix(_owner("strategy_library/generated/demo.py"))
    payload["owners"][0]["run_identity"] = {}
    source = tmp_path / "matrix.json"
    _write(source, payload)

    with pytest.raises(MigrationDigestError, match="run_identity"):
        freeze_matrix(source, tmp_path / "frozen.json")


def test_bind_requires_exact_owner_map_and_writes_per_owner_identity(tmp_path: Path) -> None:
    inventory = _matrix(_owner("a.py"))
    inventory["owners"][0]["run_identity"] = {}
    inventory_path = tmp_path / "inventory.json"
    identity_map_path = tmp_path / "identity-map.json"
    _write(inventory_path, inventory)
    _write(
        identity_map_path,
        {
            "schema_version": 1,
            "kind": "strategy_run_identity_map",
            "owner_count": 1,
            "owner_set_sha256": _sha256_json(["a.py"]),
            "owners": {"a.py": RUN_IDENTITY},
        },
    )

    bound = bind_run_identities(inventory_path, identity_map_path, tmp_path / "bound.json")

    assert bound["status"] == "frozen"
    assert bound["owners"][0]["run_identity"] == RUN_IDENTITY
    assert audit_matrix(tmp_path / "bound.json")["missing_run_identity_count"] == 0


def test_bind_rejects_missing_or_extra_owner_identity(tmp_path: Path) -> None:
    inventory_path = tmp_path / "inventory.json"
    identity_map_path = tmp_path / "identity-map.json"
    _write(inventory_path, _matrix(_owner("a.py")))
    _write(
        identity_map_path,
        {
            "schema_version": 1,
            "kind": "strategy_run_identity_map",
            "owner_count": 1,
            "owner_set_sha256": _sha256_json(["a.py"]),
            "owners": {"other.py": RUN_IDENTITY},
        },
    )

    with pytest.raises(MigrationDigestError, match="owner mismatch"):
        bind_run_identities(inventory_path, identity_map_path, tmp_path / "bound.json")


def test_freeze_sorts_owner_matrix_and_compare_allows_source_replacement(tmp_path: Path) -> None:
    baseline = tmp_path / "baseline.json"
    candidate = tmp_path / "candidate.json"
    _write(baseline, _matrix(_owner("z.py"), _owner("a.py")))
    _write(candidate, _matrix(_owner("a.py", source="d"), _owner("z.py", source="e")))
    freeze_matrix(baseline, tmp_path / "baseline.frozen.json")
    freeze_matrix(candidate, tmp_path / "candidate.frozen.json")

    comparison = compare_matrices(
        tmp_path / "baseline.frozen.json",
        tmp_path / "candidate.frozen.json",
    )

    assert comparison["equal"] is True
    assert comparison["source_changes"] == ["a.py", "z.py"]
    frozen = json.loads((tmp_path / "baseline.frozen.json").read_text(encoding="utf-8"))
    assert [owner["owner"] for owner in frozen["owners"]] == ["a.py", "z.py"]


def test_compare_reports_owner_set_and_evidence_differences(tmp_path: Path) -> None:
    baseline = tmp_path / "baseline.json"
    candidate = tmp_path / "candidate.json"
    _write(baseline, _matrix(_owner("a.py"), _owner("z.py")))
    _write(candidate, _matrix(_owner("a.py")))
    freeze_matrix(baseline, tmp_path / "baseline.frozen.json")
    freeze_matrix(candidate, tmp_path / "candidate.frozen.json")

    comparison = compare_matrices(
        tmp_path / "baseline.frozen.json",
        tmp_path / "candidate.frozen.json",
    )

    assert comparison["equal"] is False
    assert comparison["first_difference"] == {
        "kind": "owner_set",
        "missing": ["z.py"],
        "extra": [],
    }


def test_compare_reports_per_owner_run_identity_drift(tmp_path: Path) -> None:
    baseline = tmp_path / "baseline.json"
    candidate = tmp_path / "candidate.json"
    candidate_owner = _owner("a.py")
    candidate_owner["run_identity"] = {**RUN_IDENTITY, "engine": "broker"}
    _write(baseline, _matrix(_owner("a.py")))
    _write(candidate, _matrix(candidate_owner))
    freeze_matrix(baseline, tmp_path / "baseline.frozen.json")
    freeze_matrix(candidate, tmp_path / "candidate.frozen.json")

    comparison = compare_matrices(
        tmp_path / "baseline.frozen.json",
        tmp_path / "candidate.frozen.json",
    )

    assert comparison["equal"] is False
    assert comparison["first_difference"]["kind"] == "owner_run_identity"
    assert comparison["first_difference"]["field"] == "run_identity"


def test_equivalent_status_cannot_hide_missing_financial_digest(tmp_path: Path) -> None:
    payload = _matrix(_owner("a.py"))
    payload["owners"][0]["financial_digest"] = None
    source = tmp_path / "matrix.json"
    _write(source, payload)

    with pytest.raises(MigrationDigestError, match="financial_digest"):
        freeze_matrix(source, tmp_path / "frozen.json")


def test_audit_reports_inventory_gaps_without_claiming_completion(tmp_path: Path) -> None:
    source = tmp_path / "inventory.json"
    _write(
        source,
        {
            "schema_version": 1,
            "kind": "strategy_migration_matrix",
            "run_identity": {},
            "owners": [
                {
                    "owner": "a.py",
                    "source_sha256": "a" * 64,
                    "config_sha256": "b" * 64,
                    "migration_status": "pending",
                    "stage_digest": None,
                    "financial_digest": None,
                }
            ],
        },
    )

    audit = audit_matrix(source)

    assert audit["complete"] is False
    assert audit["owner_count"] == 1
    assert audit["missing_stage_digest_count"] == 1
    assert audit["missing_financial_digest_count"] == 1
    assert {item["kind"] for item in audit["blockers"]} == {
        "run_identity",
        "stage_digest",
        "financial_digest",
        "migration_status",
    }
