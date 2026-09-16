from __future__ import annotations

import copy
import configparser
import fnmatch
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_tool(name: str):
    path = ROOT / "tools" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


grouping = _load_tool("coverage_grouping")
audit = _load_tool("audit_grouped_coverage")

GROUP_NAMES = (
    "config_contracts",
    "data_cache",
    "execution_netvalue_trading",
    "orchestration_allocation",
    "strategies_runtime_static_checks",
    "web_backend",
)
EXPECTED_FLOOR_RATCHETS = {
    "overall": {"statement": 84.70, "branch": 70.30, "combined": 81.05},
    "config_contracts": {"statement": 84.91, "branch": 72.50, "combined": 81.90},
    "data_cache": {"statement": 86.30, "branch": 76.10, "combined": 83.65},
    "execution_netvalue_trading": {
        "statement": 87.80,
        "branch": 70.70,
        "combined": 83.50,
    },
    "orchestration_allocation": {
        "statement": 87.50,
        "branch": 70.90,
        "combined": 83.30,
    },
    "strategies_runtime_static_checks": {
        "statement": 83.80,
        "branch": 65.10,
        "combined": 79.10,
    },
    "web_backend": {"statement": 81.90, "branch": 69.10, "combined": 78.50},
}
TEST_PATHS = (
    "config/0.py",
    "data/1.py",
    "backtest/2.py",
    "app/3.py",
    "strategies/4.py",
    "web/5.py",
)


def _policy(value: float = 0.0) -> dict[str, float]:
    return {"statement": value, "branch": value, "combined": value}


def _manifest() -> dict:
    return {
        "schema_version": 1,
        "inventory": {
            "coverage_sources": [
                "app",
                "backtest",
                "config",
                "core",
                "data",
                "runtime_lifecycle",
                "strategies",
                "strategy_library",
                "trading",
                "web",
            ],
            "product_roots": [
                "app",
                "backtest",
                "config",
                "core",
                "data",
                "runtime_lifecycle",
                "strategies",
                "strategy_library",
                "trading",
                "web",
            ],
            "exclusions": [],
        },
        "overall": {"floors": _policy(), "next_targets": _policy()},
        "groups": [
            {
                "name": name,
                "patterns": [TEST_PATHS[index]],
                "floors": _policy(),
                "next_targets": _policy(),
            }
            for index, name in enumerate(GROUP_NAMES)
        ],
    }


def _coverage_payload(paths: list[str]) -> dict:
    return {
        "meta": {"format": 3, "branch_coverage": True},
        "files": {
            path: {
                "summary": {
                    "covered_lines": 8,
                    "num_statements": 10,
                    "covered_branches": 3,
                    "num_branches": 4,
                }
            }
            for path in paths
        },
    }


def _kinds(payload: dict) -> set[str]:
    return {str(item["kind"]) for item in payload["violations"]}


def test_grouped_coverage_aggregates_original_counts_and_sorts_groups(tmp_path: Path) -> None:
    paths = list(reversed(TEST_PATHS))

    payload = audit.audit_grouped_coverage(
        root=tmp_path,
        manifest=_manifest(),
        coverage_payload=_coverage_payload(paths),
        tracked_paths=paths,
        enforce_floor_ratchets=False,
    )

    assert payload["ok"] is True
    assert [group["name"] for group in payload["groups"]] == sorted(GROUP_NAMES, key=str.casefold)
    assert payload["overall"]["metrics"] == {
        "statement": {"covered": 48, "total": 60, "percent": 80.0},
        "branch": {"covered": 18, "total": 24, "percent": 75.0},
        "combined": {"covered": 66, "total": 84, "percent": 78.57},
    }
    first = payload["groups"][0]
    assert first["metrics"]["combined"] == {"covered": 11, "total": 14, "percent": 78.57}


def test_grouped_coverage_fails_closed_for_missing_coverage_file(tmp_path: Path) -> None:
    paths = list(TEST_PATHS)
    coverage = _coverage_payload(paths[:-1])

    payload = audit.audit_grouped_coverage(
        root=tmp_path,
        manifest=_manifest(),
        coverage_payload=coverage,
        tracked_paths=paths,
        enforce_floor_ratchets=False,
    )

    assert payload["ok"] is False
    assert "grouped_file_missing_from_coverage" in _kinds(payload)


def test_grouped_coverage_fails_for_floor_regression(tmp_path: Path) -> None:
    manifest = _manifest()
    manifest["groups"][2]["floors"]["combined"] = 80.0
    manifest["groups"][2]["next_targets"]["combined"] = 80.0
    paths = list(TEST_PATHS)

    payload = audit.audit_grouped_coverage(
        root=tmp_path,
        manifest=manifest,
        coverage_payload=_coverage_payload(paths),
        tracked_paths=paths,
        enforce_floor_ratchets=False,
    )

    failure = next(item for item in payload["violations"] if item["kind"] == "coverage_floor_not_met")
    assert failure == {
        "kind": "coverage_floor_not_met",
        "scope": "execution_netvalue_trading",
        "metric": "combined",
        "actual_percent": 78.571429,
        "floor_percent": 80.0,
    }


def test_grouped_coverage_rejects_ungrouped_and_multiply_grouped_files(tmp_path: Path) -> None:
    manifest = _manifest()
    manifest["groups"][1]["patterns"].append(TEST_PATHS[0])
    paths = [*TEST_PATHS, "core/new.py"]

    payload = audit.audit_grouped_coverage(
        root=tmp_path,
        manifest=manifest,
        coverage_payload=_coverage_payload(paths),
        tracked_paths=paths,
        enforce_floor_ratchets=False,
    )

    assert {"ungrouped_product_file", "multiply_grouped_product_file"} <= _kinds(payload)


def test_grouped_coverage_rejects_framework_strategy_exclusion(tmp_path: Path) -> None:
    manifest = _manifest()
    manifest["inventory"]["exclusions"].append(
        {"pattern": "strategies/**", "reason": "Must not be allowed."}
    )

    payload = audit.audit_grouped_coverage(
        root=tmp_path,
        manifest=manifest,
        coverage_payload=_coverage_payload(list(TEST_PATHS)),
        tracked_paths=TEST_PATHS,
        enforce_floor_ratchets=False,
    )

    assert "invalid_manifest" in _kinds(payload)
    assert any("not allowlisted" in item["detail"] for item in payload["violations"])


def test_grouped_coverage_requires_branch_data(tmp_path: Path) -> None:
    paths = list(TEST_PATHS)
    coverage = _coverage_payload(paths)
    coverage["meta"]["branch_coverage"] = False

    payload = audit.audit_grouped_coverage(
        root=tmp_path,
        manifest=_manifest(),
        coverage_payload=coverage,
        tracked_paths=paths,
        enforce_floor_ratchets=False,
    )

    assert "branch_coverage_not_enabled" in _kinds(payload)


def test_product_inventory_includes_untracked_files_and_deduplicates(
    tmp_path: Path,
    monkeypatch,
) -> None:
    for relative_path in ("web/z.py", "backtest/a.py", "app/B.py", "tests/ignored.py"):
        path = tmp_path / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
    commands: list[tuple[str, ...]] = []
    outputs = iter(
        (
            b"web/z.py\0backtest/a.py\0",
            b"backtest/a.py\0app/B.py\0tests/ignored.py\0",
        )
    )

    def fake_run(command, **_kwargs):
        commands.append(tuple(command))
        return subprocess.CompletedProcess(command, 0, stdout=next(outputs), stderr=b"")

    monkeypatch.setattr(grouping.subprocess, "run", fake_run)

    paths = audit.collect_tracked_product_files(
        root=tmp_path,
        product_roots=("app", "backtest", "web"),
    )

    assert paths == ["app/B.py", "backtest/a.py", "web/z.py"]
    assert commands == [
        ("git", "ls-files", "-z", "--", "*.py"),
        ("git", "ls-files", "--others", "--exclude-standard", "-z", "--", "*.py"),
    ]


def test_untracked_product_file_cannot_bypass_group_classification(
    tmp_path: Path,
    monkeypatch,
) -> None:
    for relative_path in ("config/0.py", "backtest/unclassified.py"):
        path = tmp_path / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
    outputs = iter((b"config/0.py\0", b"backtest/unclassified.py\0"))

    def fake_run(command, **_kwargs):
        return subprocess.CompletedProcess(command, 0, stdout=next(outputs), stderr=b"")

    monkeypatch.setattr(grouping.subprocess, "run", fake_run)

    payload = audit.audit_grouped_coverage(
        root=tmp_path,
        manifest=_manifest(),
        coverage_payload=_coverage_payload(["config/0.py"]),
        enforce_floor_ratchets=False,
    )

    assert "ungrouped_product_file" in _kinds(payload)
    assert {item.get("path") for item in payload["violations"]} >= {
        "backtest/unclassified.py"
    }


@pytest.mark.parametrize("failing_call", (0, 1), ids=("tracked", "untracked"))
def test_product_inventory_fails_closed_when_either_git_command_fails(
    tmp_path: Path,
    monkeypatch,
    failing_call: int,
) -> None:
    call_count = 0

    def fake_run(command, **_kwargs):
        nonlocal call_count
        current_call = call_count
        call_count += 1
        if current_call == failing_call:
            return subprocess.CompletedProcess(command, 2, stdout=b"", stderr=b"git failed")
        return subprocess.CompletedProcess(command, 0, stdout=b"config/0.py\0", stderr=b"")

    monkeypatch.setattr(grouping.subprocess, "run", fake_run)

    payload = audit.audit_grouped_coverage(
        root=tmp_path,
        manifest=_manifest(),
        coverage_payload=_coverage_payload(["config/0.py"]),
        enforce_floor_ratchets=False,
    )

    assert _kinds(payload) == {"inventory_collection_failed"}
    assert "git failed" in payload["violations"][0]["detail"]
    assert call_count == failing_call + 1


def test_current_manifest_exactly_classifies_tracked_product_inventory() -> None:
    manifest = json.loads(
        (ROOT / "config" / "coverage-groups-v1.json").read_text(encoding="utf-8")
    )
    paths = audit.collect_tracked_product_files(
        root=ROOT,
        product_roots=manifest["inventory"]["product_roots"],
    )

    grouped, exclusions, violations = audit._classification(manifest, paths)

    assert audit.validate_manifest(manifest) == []
    assert violations == []
    assert set(grouped) == set(GROUP_NAMES)
    assert sum(map(len, grouped.values())) + len(exclusions) == len(paths)
    assert grouped["strategies_runtime_static_checks"]
    execution_paths = set(grouped["execution_netvalue_trading"])
    dynamic_paths = {
        path
        for path in paths
        if path == "backtest/portfolio_quotes.py" or path.startswith("backtest/target_weight/")
    }
    assert dynamic_paths
    assert dynamic_paths <= execution_paths
    assert all(item["reason"] for item in exclusions)
    assert paths == sorted(paths, key=str.casefold)

    grouped_paths = [path for group_paths in grouped.values() for path in group_paths]
    complete_coverage = _coverage_payload(grouped_paths)
    for record in complete_coverage["files"].values():
        record["summary"]["covered_lines"] = record["summary"]["num_statements"]
        record["summary"]["covered_branches"] = record["summary"]["num_branches"]
    payload = audit.audit_grouped_coverage(
        root=ROOT,
        manifest=manifest,
        coverage_payload=complete_coverage,
        tracked_paths=paths,
    )
    assert payload["ok"] is True
    assert payload["violations"] == []
    assert payload["inventory"]["tracked_product_file_count"] == len(paths)
    assert payload["inventory"]["grouped_file_count"] == sum(map(len, grouped.values()))
    assert payload["inventory"]["excluded_file_count"] == len(exclusions)


def test_current_manifest_floors_match_independent_v1_ratchets() -> None:
    manifest = json.loads(
        (ROOT / "config" / "coverage-groups-v1.json").read_text(encoding="utf-8")
    )

    assert grouping.COVERAGE_FLOOR_RATCHETS == EXPECTED_FLOOR_RATCHETS
    assert audit.validate_manifest(manifest) == []

    regressed = copy.deepcopy(manifest)
    regressed["overall"]["floors"]["combined"] = 0.0
    for group in regressed["groups"]:
        group["floors"] = _policy()

    errors = audit.validate_manifest(regressed)

    assert "overall.floors.combined must equal the V1 ratchet 81.05, got 0.0" in errors
    assert any("config_contracts" in error and "must equal the V1 ratchet" in error for error in errors)


def test_manifest_validation_rejects_extra_zero_floor_group() -> None:
    manifest = _manifest()
    manifest["groups"].append(
        {
            "name": "debt_escape",
            "patterns": ["future_product/**"],
            "floors": _policy(),
            "next_targets": _policy(),
        }
    )

    errors = audit.validate_manifest(manifest, enforce_floor_ratchets=False)

    assert "unexpected groups: debt_escape" in errors


def test_coverage_config_omits_only_named_generated_and_web_snapshots() -> None:
    parser = configparser.ConfigParser()
    config_path = ROOT / "config" / "coverage-v1.ini"
    assert parser.read(config_path, encoding="utf-8") == [str(config_path)]
    omitted = {
        line.strip().replace("\\", "/")
        for line in parser["report"]["omit"].splitlines()
        if line.strip()
    }

    assert "strategy_library/generated/*" in omitted
    assert "web/.claude/*" in omitted
    assert "web/data/*" in omitted
    assert "web/strategy_library/*" in omitted
    assert not any(pattern.startswith("strategies/") for pattern in omitted)
    assert parser["report"].getboolean("include_namespace_packages") is True

    manifest = json.loads(
        (ROOT / "config" / "coverage-groups-v1.json").read_text(encoding="utf-8")
    )
    paths = audit.collect_tracked_product_files(
        root=ROOT,
        product_roots=manifest["inventory"]["product_roots"],
    )
    _, exclusions, _ = audit._classification(manifest, paths)
    excluded_paths = {str(item["path"]) for item in exclusions}
    omitted_tracked_paths = {
        path
        for path in paths
        if any(fnmatch.fnmatchcase(path.casefold(), pattern.casefold()) for pattern in omitted)
    }
    assert omitted_tracked_paths == excluded_paths


def test_manifest_validation_rejects_target_below_floor() -> None:
    manifest = copy.deepcopy(_manifest())
    manifest["overall"]["floors"]["combined"] = 80.0
    manifest["overall"]["next_targets"]["combined"] = 79.9

    errors = audit.validate_manifest(manifest, enforce_floor_ratchets=False)

    assert "overall.next_targets.combined is below its floor" in errors


def test_manifest_validation_rejects_shrunk_product_inventory() -> None:
    manifest = _manifest()
    manifest["inventory"]["product_roots"].remove("data")
    manifest["inventory"]["coverage_sources"].remove("data")

    errors = audit.validate_manifest(manifest, enforce_floor_ratchets=False)

    assert "inventory.product_roots must equal the fixed active V1 source set" in errors
    assert "inventory.coverage_sources must equal the fixed active V1 source set" in errors
