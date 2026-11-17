from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import audit_web_strategy_drift as drift

SOURCE = 'class Strategy:\n    def signals(self, frame):\n        return frame["close"] > frame["open"]\n'


def _owner(root: Path, name: str, *, reference: bool = True, engine: str = "slot_broker") -> Path:
    directory = root / "web/strategy_library" / name
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "config.ini").write_text(
        f"[strategy]\nmodule = strategy.py\n[portfolio]\nengine = {engine}\n", encoding="utf-8"
    )
    (directory / "strategy.py").write_text(SOURCE, encoding="utf-8")
    if reference:
        path = root / "strategy_library/generated" / f"{name}.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(SOURCE, encoding="utf-8")
    return directory


@pytest.fixture
def catalog(tmp_path: Path) -> Path:
    _owner(tmp_path, "alpha")
    directory = _owner(tmp_path, "beta")
    (directory / "strategy.py").write_text(SOURCE + "\n# independent source review\n", encoding="utf-8")
    return tmp_path


def test_registered_new_name_uses_its_decision_contract(catalog):
    from dataclasses import replace

    from backtest.engines.registry import ENGINE_REGISTRY, EngineCatalog, EngineRegistration

    dynamic = replace(ENGINE_REGISTRY["target_weight"].definition, engine_id="different_program")
    signal = replace(ENGINE_REGISTRY["slot"].definition, engine_id="different_signal")
    engines = EngineCatalog(
        (
            *ENGINE_REGISTRY.values(),
            EngineRegistration(dynamic, ENGINE_REGISTRY["target_weight"].factory),
            EngineRegistration(signal, ENGINE_REGISTRY["slot"].factory),
        )
    )
    _owner(catalog, "weights", reference=False, engine=dynamic.engine_id)
    _owner(catalog, "signals", engine=signal.engine_id)
    report = drift.build_drift_report(catalog, current_catalog=True, engine_catalog=engines)
    assert report["status"] != "blocked"
    assert {row["name"] for row in report["rows"]} == {"alpha", "beta", "signals"}
    _owner(catalog, "unknown", engine="not_registered")
    assert drift.build_drift_report(catalog, current_catalog=True, engine_catalog=engines)["status"] == "blocked"


def test_current_working_catalog_is_valid_without_a_fixed_strategy_count() -> None:
    report = drift.build_drift_report(current_catalog=True)
    assert report["status"] == "ok", report["catalog_failures"]
    assert [row["name"] for row in report["rows"]] == sorted((row["name"] for row in report["rows"]), key=str.casefold)


def test_reference_drift_and_exact_baseline_comparison_remain_available(catalog: Path) -> None:
    report = drift.build_drift_report(catalog)
    assert report["counts"] == {
        "web_owners": 2,
        "canonical_missing": 0,
        "in_sync": 1,
        "source_drift": 1,
        "logic_drift": 0,
        "drift": 1,
    }
    assert report["similarity"]["min"] == report["similarity"]["max"] == 1.0
    assert drift.compare_drift_baseline(report, drift.build_drift_report(catalog)) == []
    baseline = {**report, "rows": [*report["rows"]]}
    baseline["rows"][0] = {**baseline["rows"][0], "status": "logic_drift"}
    assert drift.compare_drift_baseline(report, baseline) == ["rows"]


def test_catalog_add_remove_and_independent_source_do_not_rewrite_history(catalog: Path, monkeypatch) -> None:
    baseline = drift.build_drift_report(catalog)
    path = catalog / "baseline.json"
    path.write_text(json.dumps(baseline), encoding="utf-8")
    before = path.read_bytes()
    _owner(catalog, "new_owner", reference=False)
    (catalog / "web/strategy_library/alpha/config.ini").unlink()
    (catalog / "web/strategy_library/alpha/strategy.py").unlink()
    monkeypatch.setattr(drift, "ROOT", catalog)
    output = catalog / "report.json"
    assert drift.main(["--current-catalog", "--baseline", str(path), "--json-out", str(output)]) == 0
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["catalog_changes"] == {"added": ["new_owner"], "removed": ["alpha"], "changed": []}
    assert report["counts"]["canonical_missing"] == 1
    assert path.read_bytes() == before
    assert drift.compare_drift_baseline(report, baseline)
    assert drift.build_drift_report(catalog)["status"] == "blocked"


@pytest.mark.parametrize("fault", ["missing_source", "external_module", "invalid_python"])
def test_active_config_with_invalid_source_is_a_failure(catalog: Path, fault: str) -> None:
    directory = catalog / "web/strategy_library/alpha"
    if fault == "missing_source":
        (directory / "strategy.py").unlink()
    elif fault == "external_module":
        (directory / "config.ini").write_text(
            "[strategy]\nmodule = strategy_library.generated.alpha\n", encoding="utf-8"
        )
    else:
        (directory / "strategy.py").write_text("class Strategy(:", encoding="utf-8")
    report = drift.build_drift_report(catalog, current_catalog=True)
    assert report["status"] == "blocked"
    assert len(report["catalog_failures"]) == 1
    assert "alpha/config.ini" in report["catalog_failures"][0]


def test_deleted_git_index_paths_are_not_current_catalog_members(catalog: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        drift.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            stdout=b"web/strategy_library/deleted/config.ini\0web/strategy_library/alpha/config.ini\0"
        ),
    )
    assert drift._repo_files(catalog, "web/strategy_library/*/config.ini") == ["web/strategy_library/alpha/config.ini"]


def test_unfinished_reference_draft_does_not_invalidate_an_independent_web_owner(catalog: Path) -> None:
    (catalog / "strategy_library/generated/alpha.py").write_text("class Strategy(:", encoding="utf-8")
    current = drift.build_drift_report(catalog, current_catalog=True)
    assert current["status"] == "ok"
    assert current["rows"][0]["canonical_error"] == "SyntaxError"
    assert drift.build_drift_report(catalog)["status"] == "blocked"


def test_target_weight_is_validated_but_not_compared_as_a_signal_owner(catalog: Path) -> None:
    directory = _owner(catalog, "weights", reference=False, engine="target_weight")
    assert not drift._is_signal_web_owner(catalog, "web/strategy_library/weights/strategy.py")
    assert drift.build_drift_report(catalog, current_catalog=True)["counts"]["web_owners"] == 2
    (directory / "strategy.py").unlink()
    assert drift.build_drift_report(catalog, current_catalog=True)["status"] == "blocked"


def test_frozen_disposition_validation_remains_strict(catalog: Path) -> None:
    report = drift.build_drift_report(catalog)
    report["rows"][0]["status"] = "logic_drift"
    entry = {
        "name": "alpha",
        "canonical_path": "strategy_library/generated/alpha.py",
        "disposition": "retain",
        "rationale": "Independent owner",
        "next_review": "2027-01-01",
    }
    path = catalog / "dispositions.json"
    payload = {"schema_version": 1, "allowed_dispositions": ["retain"], "rows": [entry]}
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert drift._validate_dispositions(report, path) == []
    payload["rows"].append({**entry, "name": "stale"})
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert any("non-logic-drift owners" in failure for failure in drift._validate_dispositions(report, path))
