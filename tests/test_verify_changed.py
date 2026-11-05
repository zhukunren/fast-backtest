from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.verify_changed import (
    MANIFEST_PATH,
    _changed_test_paths,
    _decode_git_path,
    _python_paths,
    _runnable_gate,
    build_plan,
    collect_changed_paths,
    load_manifest,
    plan_payload,
)

pytestmark = pytest.mark.unit


def test_change_impact_manifest_is_well_formed_and_unique() -> None:
    rules, default_rule, authority_docs = load_manifest()

    assert MANIFEST_PATH.is_file()
    assert default_rule == "unknown"
    assert authority_docs["unknown"]
    assert len({rule.rule_id for rule in rules}) == len(rules)
    assert all(rule.patterns and rule.local_gates for rule in rules)


@pytest.mark.parametrize("relative", ["SKILL.md", "references/panel_strategy_skeleton.py"])
def test_companion_strategy_skill_uses_the_authoring_validation_contract(relative) -> None:
    plan = build_plan([f"plugins/jshs-strategy-research/skills/strategy-research/{relative}"])
    assert not plan.unknown_paths
    assert "authoring" in plan.local_gates
    assert plan.requires_full_ci


@pytest.mark.parametrize(
    ("path", "expected_gates"),
    (
        ("docs/README.md", {"docs_contract"}),
        ("config/config.ini", {"config_contract", "offline_smoke"}),
        ("backtest/panel_native/selection.py", {"perf", "hotpath", "topn"}),
        ("backtest/broker/entry_execution.py", {"offline_smoke", "perf", "hotpath", "topn"}),
        ("backtest/allocation/transition.py", {"offline_smoke", "perf", "hotpath", "topn"}),
        ("tools/build_panel_parquet.py", {"offline_smoke", "perf"}),
        ("core/factor_authoring.py", {"authoring", "offline_smoke", "perf"}),
        ("factor_runtime/authoring_tools.py", {"authoring", "offline_smoke", "perf"}),
        ("web/domains/factors/templates.py", {"authoring", "web_tests"}),
        ("web/domains/factors/routes.py", {"authoring", "web_tests"}),
        ("tools/check_topn_slice.py", {"governance_tests", "full_local"}),
        ("tools/benchmark_quant_runtime.py", {"governance_tests", "full_local"}),
        (".gitignore", {"governance_tests", "full_local"}),
        (".editorconfig", {"python_format", "frontend_format", "governance_tests"}),
        ("pyproject.toml", {"python_format", "frontend_format", "full_local"}),
        ("web/frontend/.prettierrc.json", {"frontend_format", "frontend_unit"}),
        ("cleanup_cache.ps1", {"governance_tests", "full_local"}),
        ("strategy_library/generated/demo.py", {"strategy_backtest"}),
        ("web/frontend/src/app/ResearchWorkspaceShell.vue", {"frontend_format", "frontend_unit"}),
    ),
)
def test_build_plan_routes_common_change_surfaces(path: str, expected_gates: set[str]) -> None:
    plan = build_plan([path])

    assert plan.unknown_paths == ()
    assert expected_gates <= set(plan.local_gates)
    assert plan.ci_gates == ("full_ci",)
    assert plan.authority_docs
    assert plan.guidance


def test_unknown_paths_fail_closed_to_local_full_gate() -> None:
    plan = build_plan(["new_product_surface.bin"])

    assert plan.unknown_paths == ("new_product_surface.bin",)
    assert plan.requires_local_full_gate is True
    assert plan_payload(plan)["status"] == "unmapped"


@pytest.fixture
def tool_registry_manifest(tmp_path):
    path = tmp_path / "change-impact.json"
    path.write_bytes(MANIFEST_PATH.read_bytes())
    return path, tmp_path / "module_inventory.json"


@pytest.mark.parametrize("rule", ["authoring_surfac", "unknown", "authoring_surface "])
def test_unknown_tool_validation_rule_is_rejected_before_planning(tool_registry_manifest, rule):
    manifest, inventory = tool_registry_manifest
    inventory.write_text(
        json.dumps(
            {
                "tool_entrypoint_policy": {
                    "entries": {"tools/new_author.py": {"category": "public", "change_rule": rule}}
                }
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="tool registry has unknown change rules"):
        build_plan(["tools/new_author.py"], manifest_path=manifest)


@pytest.mark.parametrize(
    "registry", [[], None, {}, {"tool_entrypoint_policy": []}, {"tool_entrypoint_policy": {"entries": []}}]
)
def test_malformed_tool_registry_cannot_produce_a_validation_plan(tool_registry_manifest, registry):
    manifest, inventory = tool_registry_manifest
    inventory.write_text(json.dumps(registry), encoding="utf-8")
    with pytest.raises(ValueError, match="tool_entrypoint_policy.entries must be a non-empty object"):
        build_plan(["tools/new_author.py"], manifest_path=manifest)


def test_new_author_tool_gets_required_gates_from_its_single_registration(tool_registry_manifest):
    manifest, inventory = tool_registry_manifest
    inventory.write_text(
        json.dumps(
            {
                "tool_entrypoint_policy": {
                    "entries": {
                        "tools/new_author.py": {
                            "category": "public",
                            "change_rule": "authoring_surface",
                            "maintainability_exempt": True,
                        }
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    plan = build_plan(["tools/new_author.py"], manifest_path=manifest)
    assert plan.unknown_paths == ()
    assert "authoring_surface" in plan.matched_rules["tools/new_author.py"]
    assert "authoring" in plan.local_gates and plan.requires_full_ci


def test_plan_payload_reports_change_surface_metrics() -> None:
    payload = plan_payload(
        build_plan(["backtest/panel_native/selection.py", "tests/test_verify_changed.py", "docs/README.md"])
    )

    assert payload["change_surface"] == {
        "changed_path_count": 3,
        "python_module_count": 1,
        "python_module_paths": ["backtest/panel_native/selection.py"],
        "test_file_count": 1,
        "test_file_paths": ["tests/test_verify_changed.py"],
        "owner_count": 4,
        "owner_ids": ["documentation", "framework_runtime", "hotpath_runtime", "tests"],
        "paths_by_owner": {
            "documentation": ["docs/README.md"],
            "framework_runtime": ["backtest/panel_native/selection.py"],
            "hotpath_runtime": ["backtest/panel_native/selection.py"],
            "tests": ["tests/test_verify_changed.py"],
        },
        "local_gate_count": 8,
        "authority_doc_count": 5,
        "unknown_path_count": 0,
    }


def test_topn_gate_is_manual_when_no_local_signal_artifact_exists(monkeypatch) -> None:
    monkeypatch.setattr("tools.verify_changed._topn_input_available", lambda: False)

    assert _runnable_gate("topn", ("backtest/panel_native/selection.py",)) is None


def test_topn_gate_is_runnable_when_local_signal_artifact_exists(monkeypatch) -> None:
    monkeypatch.setattr("tools.verify_changed._topn_input_available", lambda: True)

    command = _runnable_gate("topn", ("backtest/panel_native/selection.py",))

    assert command is not None
    assert command[0][-4:] == ["--date", "2025-05-16", "--top", "10"]


def test_decode_git_c_quoted_non_ascii_path() -> None:
    quoted = r'"docs/claude\346\224\271\350\277\233\350\256\241\345\210\222/PRACTICAL_IMPROVEMENT_PLAN.md"'

    assert _decode_git_path(quoted) == "docs/claude改进计划/PRACTICAL_IMPROVEMENT_PLAN.md"


def test_build_plan_deduplicates_and_sorts_paths() -> None:
    plan = build_plan(["./docs/README.md", "docs/README.md", "README.md"])

    assert plan.changed_paths == ("docs/README.md", "README.md")
    assert tuple(plan.matched_rules) == plan.changed_paths


def test_staged_collection_does_not_add_untracked_files(monkeypatch, tmp_path: Path) -> None:
    calls: list[tuple[str, ...]] = []

    def fake_git_output(_repo_root: Path, args: tuple[str, ...]) -> tuple[str, ...]:
        normalized_args = tuple(args)
        calls.append(normalized_args)
        if normalized_args[:3] == ("diff", "--cached", "--name-only"):
            return ("docs/README.md",)
        if normalized_args[:2] == ("ls-files", "--others"):
            return ("untracked.py",)
        return ()

    monkeypatch.setattr("tools.verify_changed._git_output", fake_git_output)

    assert collect_changed_paths(tmp_path, staged=True) == ("docs/README.md",)
    assert all(args[:2] != ("ls-files", "--others") for args in calls)


def test_collection_excludes_known_runtime_artifacts(monkeypatch, tmp_path: Path) -> None:
    def fake_git_output(_repo_root: Path, args: tuple[str, ...]) -> tuple[str, ...]:
        normalized_args = tuple(args)
        if normalized_args[:2] == ("diff", "HEAD"):
            return (
                "web/.pytest_tmp_tushare_full/fixture/strategy.py",
                "web/.vite/deps/vue.js",
                "web/strategy_library/demo/web_cache/cache.py",
                "web/library_runtime.py",
            )
        if normalized_args[:2] == ("ls-files", "--others"):
            return ("tests/test_example.py",)
        return ()

    monkeypatch.setattr("tools.verify_changed._git_output", fake_git_output)

    assert collect_changed_paths(tmp_path) == ("tests/test_example.py", "web/library_runtime.py")


def test_unreadable_python_paths_remain_in_validation_scope(monkeypatch) -> None:
    original_is_file = Path.is_file

    def failing_is_file(path: Path) -> bool:
        if path.name == "unreadable.py":
            raise PermissionError("access denied")
        return original_is_file(path)

    monkeypatch.setattr(Path, "is_file", failing_is_file)

    assert _python_paths(("core/unreadable.py",), existing_only=True) == ("core/unreadable.py",)
    assert _changed_test_paths(("tests/unreadable.py",)) == ("tests/unreadable.py",)


def test_manifest_file_is_valid_json() -> None:
    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    assert payload["schema_version"] == 1
    assert payload["default_rule"] == "unknown"


def test_execute_plan_streams_ordered_steps_and_stops_at_failure(monkeypatch, capsys):
    from tools import verify_changed

    plan = verify_changed.build_plan(("tests/test_verify_changed.py",))
    calls = []
    monkeypatch.setattr(verify_changed, "_runnable_gate", lambda name, paths: ([name], verify_changed.ROOT))

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=7)

    monkeypatch.setattr(verify_changed, "run_live_command", run)
    assert verify_changed.execute_plan(plan, heartbeat_seconds=0.1) == 7
    assert len(calls) == 1
    assert calls[0][1]["label"].startswith("1/")
    assert calls[0][1]["heartbeat_seconds"] == 0.1
    assert calls[0][1]["capture_output"] is False
    assert "returncode=7" in capsys.readouterr().out


def test_execute_plan_preserves_manual_validation_exit_code(monkeypatch, capsys):
    from tools import verify_changed

    plan = verify_changed.build_plan(("strategy_library/generated/example.py",))
    monkeypatch.setattr(verify_changed, "_runnable_gate", lambda name, paths: None)
    monkeypatch.setattr(verify_changed, "run_live_command", lambda *args, **kwargs: pytest.fail("manual step executed"))
    assert verify_changed.execute_plan(plan) == 2
    assert "[MANUAL]" in capsys.readouterr().out


def test_ruff_only_batches_large_staged_path_sets(monkeypatch) -> None:
    from tools import verify_changed

    paths = tuple(f"strategies/generated/{'long_strategy_name_' * 5}{index}.py" for index in range(1000))
    commands = []
    monkeypatch.setattr(verify_changed, "collect_changed_paths", lambda **kwargs: paths)
    monkeypatch.setattr(verify_changed, "_python_paths", lambda values, **kwargs: values)

    def run(command, **kwargs):
        assert len(verify_changed.subprocess.list2cmdline(command).encode("utf-16-le")) <= 32000
        commands.append(command)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(verify_changed.subprocess, "run", run)
    assert verify_changed.main(["--staged", "--ruff-only"]) == 0
    assert len(commands) > 1
    assert tuple(path for command in commands for path in command[4:]) == paths


def test_ruff_only_propagates_batch_failure(monkeypatch) -> None:
    from tools import verify_changed

    paths = tuple(f"strategies/generated/{'long_strategy_name_' * 5}{index}.py" for index in range(1000))
    commands = []
    monkeypatch.setattr(verify_changed, "collect_changed_paths", lambda **kwargs: paths)
    monkeypatch.setattr(verify_changed, "_python_paths", lambda values, **kwargs: values)

    def run(command, **kwargs):
        commands.append(command)
        return SimpleNamespace(returncode=2)

    monkeypatch.setattr(verify_changed.subprocess, "run", run)
    assert verify_changed.main(["--staged", "--ruff-only"]) == 2
    assert len(commands) == 1
