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


def test_confirmed_strategy_deletion_uses_catalog_checks_without_a_dead_backtest_target(monkeypatch) -> None:
    from tools import verify_changed

    removed = "strategy_library/published/removed_owner/strategy.py"
    monkeypatch.setattr(verify_changed, "_is_file_or_unreadable", lambda path: False)
    monkeypatch.setattr(verify_changed, "_deleted_strategy_paths", lambda: {removed})
    plan = build_plan([removed])
    assert "strategy_backtest" not in plan.local_gates
    assert "python_format" not in plan.local_gates
    assert {"strategy_catalog", "web_tests"} <= set(plan.local_gates)
    assert plan.ci_gates == ("full_ci",)
    assert _runnable_gate("strategy_catalog", plan.changed_paths)[0][-3:] == [
        "tests/strategies/test_strategy_inventory.py",
        "tests/web/test_strategy_description_contract.py",
        "-q",
    ]


def test_missing_unconfirmed_strategy_keeps_its_required_backtest(monkeypatch) -> None:
    from tools import verify_changed

    monkeypatch.setattr(verify_changed, "_is_file_or_unreadable", lambda path: False)
    monkeypatch.setattr(verify_changed, "_deleted_strategy_paths", lambda: set())
    assert "strategy_backtest" in build_plan(["strategy_library/generated/unknown.py"]).local_gates


def test_local_formatting_targets_changed_sources_and_preserves_global_style_checks(monkeypatch) -> None:
    from tools import verify_changed
    from tools._support.validation.quality_gate_plan import ACTIVE_LINT_PATHS

    monkeypatch.setattr(verify_changed, "_is_file_or_unreadable", lambda path: True)
    command, _ = _runnable_gate("python_format", ["src/app/runtime.py"])
    assert command[5:] == ["src/app/runtime.py"]
    command, _ = _runnable_gate("python_format", ["src/app/runtime.py", "pyproject.toml"])
    assert command[5:] == list(ACTIVE_LINT_PATHS)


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
        ("plugins/jshs-strategy-research/.codex-plugin/plugin.json", {"authoring", "perf"}),
        ("src/backtest/panel_native/selection.py", {"perf", "hotpath", "topn"}),
        ("src/backtest/broker/entry_execution.py", {"execution_contract", "offline_smoke", "perf", "hotpath", "topn"}),
        ("src/backtest/target_weight/risk.py", {"execution_contract", "offline_smoke", "perf", "hotpath", "topn"}),
        ("src/backtest/allocation/transition.py", {"execution_contract", "offline_smoke", "perf", "hotpath", "topn"}),
        ("src/backtest/constraints.py", {"execution_contract"}),
        ("src/backtest/engines/registry.py", {"execution_contract"}),
        ("src/core/panel/storage.py", {"execution_contract"}),
        ("tools/build_panel_parquet.py", {"offline_smoke", "perf"}),
        ("tools/publish_strategy.py", {"authoring"}),
        ("tools/_support/strategies/strategy_publish_client.py", {"authoring"}),
        ("tools/_support/strategies/strategy_publish_package.py", {"authoring"}),
        ("tools/build_summary_table.py", {"offline_smoke", "perf"}),
        ("tools/update_data.py", {"offline_smoke", "perf"}),
        ("tools/_support/update_data_storage.py", {"offline_smoke", "perf"}),
        ("tools/_support/data/panel_daily_checkpoint.py", {"offline_smoke", "perf", "hotpath"}),
        ("tools/_support/data/panel_online_stream.py", {"offline_smoke", "perf", "hotpath"}),
        ("src/core/contracts/factor_authoring.py", {"authoring", "offline_smoke", "perf"}),
        ("projects/factor_research/__main__.py", {"authoring", "perf"}),
        ("projects/factor_research/workloads/m5/README.md", {"docs_contract", "changed_tests"}),
        ("projects/factor_research/src/factor_runtime/authoring_tools.py", {"authoring", "offline_smoke", "perf"}),
        ("projects/factor_research/src/factor_runtime/evaluator.py", {"changed_tests", "offline_smoke", "hotpath"}),
        ("projects/paper_q2_study/__main__.py", {"docs_contract", "changed_tests"}),
        ("web/domains/factors/templates.py", {"authoring", "web_tests"}),
        ("web/domains/factors/routes.py", {"authoring", "web_tests"}),
        ("web/systemd/fast-backtest-daily-refresh.timer", {"web_tests"}),
        ("tools/check_topn_slice.py", {"governance_tests", "full_local"}),
        ("tools/syntax_check.py", {"governance_tests", "full_local"}),
        ("tools/benchmark_quant_runtime.py", {"governance_tests", "full_local"}),
        ("tools/git_path_guard.py", {"governance_tests", "full_local"}),
        ("tools/_support/data_quality_targets.py", {"governance_tests", "full_local"}),
        ("tools/_support/git_environment.py", {"governance_tests", "full_local"}),
        ("tools/_support/pit_data_quality_audit.py", {"governance_tests", "full_local"}),
        ("tools/_support/verify_changed_commands.py", {"governance_tests", "full_local"}),
        ("web/library/queue_runtime.py", {"web_tests", "offline_smoke", "perf", "hotpath", "topn"}),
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


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("web/domains/codex/execution/isolation_lifecycle.py", "tests/authoring/test_strategy_execution_trust.py"),
        ("web/tasks/store.py", "tests/web/test_web_task_coordinator.py"),
        ("web/assistant/service.py", "tests/web/test_strategy_assistant.py"),
        ("src/backtest/broker/slot_risk_primitives.py", "tests/portfolio/test_slot_broker_shadow_ledger_primitives.py"),
        ("tools/update_panel_online.py", "tests/data/test_update_panel_online.py"),
        ("tools/_support/data/panel_online_io.py", "tests/web/test_server_panel_online.py"),
    ],
)
def test_production_only_change_runs_its_named_regressions(source, expected):
    plan = build_plan([source])
    assert "changed_tests" in plan.local_gates
    assert expected in plan_payload(plan)["test_files"]
    argv, _ = _runnable_gate("changed_tests", plan.paths_for_gate("changed_tests"))
    assert expected in argv and source not in argv


def test_absent_routed_regression_fails_closed(monkeypatch):
    from tools import verify_changed

    missing = "tests/portfolio/test_slot_broker_shadow_ledger_primitives.py"
    exists = verify_changed._is_file_or_unreadable
    monkeypatch.setattr(verify_changed, "_is_file_or_unreadable", lambda path: path != missing and exists(path))
    with pytest.raises(ValueError, match=missing):
        build_plan(["src/backtest/broker/slot_risk_primitives.py"])


def test_unknown_paths_fail_closed_to_local_full_gate() -> None:
    plan = build_plan(["new_product_surface.bin"])

    assert plan.unknown_paths == ("new_product_surface.bin",)
    assert plan.requires_local_full_gate is True
    assert plan_payload(plan)["status"] == "unmapped"


@pytest.mark.parametrize(
    "path",
    (
        "src/core/panel_native.py",
        "src/core/panel/contracts.py",
        "src/core/panel/storage.py",
        "src/core/panel/storage_validation.py",
        "src/core/panel/views.py",
        "src/backtest/constraints.py",
        "src/backtest/decisions/contracts.py",
        "src/backtest/engines/contracts.py",
        "src/backtest/engines/registry.py",
        "src/backtest/engines/decision_program_executor.py",
        "src/backtest/engines/vectorized.py",
        "src/backtest/engines/broker.py",
        "src/backtest/engines/rebalance.py",
        "src/backtest/engines/target_weight.py",
        "src/backtest/ledger_contracts.py",
        "src/backtest/portfolio_quotes.py",
        "src/backtest/runners/batch.py",
        "src/backtest/runners/batch_cache.py",
        "src/backtest/runners/batch_support.py",
        "src/backtest/runners/batch_parallel_support.py",
        "src/backtest/runners/batch_parallel_common.py",
        "data/market_data.py",
        "data/market_data_frames.py",
        "data/market_data_l2.py",
        "tools/multi_strategy_backtest.py",
        "tools/_support/strategies/strategy_batch_runner.py",
        "tools/_support/strategies/strategy_batch_worker.py",
        "tools/_support/strategies/strategy_batch_ledger.py",
    ),
)
def test_panel_execution_and_batch_owners_keep_hotpath_validation_after_module_splits(path: str) -> None:
    assert (MANIFEST_PATH.parent.parent / path).is_file(), f"update the routing regression for moved owner: {path}"
    plan = build_plan([path])

    assert not plan.unknown_paths
    assert "hotpath_runtime" in plan.matched_rules[path]
    assert {"offline_smoke", "perf", "hotpath", "topn"} <= set(plan.local_gates)
    assert plan.requires_full_ci


@pytest.mark.parametrize(
    "path",
    (
        "src/app/agent_backtest_feedback.py",
        "src/app/agent_backtest_service.py",
        "src/app/authoring_worker.py",
        "src/app/strategy_execution.py",
        "src/backtest/metrics/authoring_curve.py",
        "strategies/templates/iterative_template.py",
        "strategies/templates/native_feature_graph_template.py",
        "strategies/authoring/scaffold.py",
        "strategies/authoring/capabilities.py",
        "strategies/api.py",
        "strategies/static_check.py",
        "tools/codex_strategy.py",
        "tools/_support/strategies/strategy_batch_runner.py",
        "web/domains/codex/execution/backtest_worker.py",
    ),
)
def test_public_authoring_implementations_require_authoring_and_performance_validation(path: str) -> None:
    assert (MANIFEST_PATH.parent.parent / path).is_file(), f"update the routing regression for moved owner: {path}"
    plan = build_plan([path])

    assert not plan.unknown_paths
    assert "authoring_surface" in plan.matched_rules[path]
    assert {"authoring", "perf"} <= set(plan.local_gates)
    assert plan.requires_full_ci


@pytest.mark.parametrize(
    "path", ("strategy_library/generated/example.py", "strategy_library/published/example/strategy.py")
)
def test_generated_strategy_iteration_keeps_target_backtest_without_performance_smoke(path: str) -> None:
    plan = build_plan([path])

    assert "strategy_backtest" in plan.local_gates
    assert {"authoring", "perf", "hotpath"}.isdisjoint(plan.local_gates)
    assert plan.requires_full_ci


def test_strategy_lab_is_mapped_to_its_regression_and_existing_financial_gates() -> None:
    path = "projects/strategy_lab/src/strategy_lab/engine.py"
    plan = build_plan([path])
    assert plan.unknown_paths == ()
    assert {"strategy_lab", "authoring", "offline_smoke", "perf", "hotpath"} <= set(plan.local_gates)
    assert plan.ci_gates == ("full_ci",)
    command, cwd = _runnable_gate("strategy_lab", (path,))
    assert command[-2:] == ["projects/strategy_lab/tests", "-q"]
    assert cwd.is_dir()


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
    assert {"authoring", "perf"} <= set(plan.local_gates)
    assert plan.requires_full_ci


def test_plan_payload_reports_change_surface_metrics() -> None:
    payload = plan_payload(
        build_plan(
            ["src/backtest/panel_native/selection.py", "tests/architecture/test_verify_changed.py", "docs/README.md"]
        )
    )

    assert payload["change_surface"] == {
        "changed_path_count": 3,
        "python_module_count": 1,
        "python_module_paths": ["src/backtest/panel_native/selection.py"],
        "test_file_count": 1,
        "test_file_paths": ["tests/architecture/test_verify_changed.py"],
        "owner_count": 4,
        "owner_ids": ["documentation", "framework_runtime", "hotpath_runtime", "tests"],
        "paths_by_owner": {
            "documentation": ["docs/README.md"],
            "framework_runtime": ["src/backtest/panel_native/selection.py"],
            "hotpath_runtime": ["src/backtest/panel_native/selection.py"],
            "tests": ["tests/architecture/test_verify_changed.py"],
        },
        "local_gate_count": 8,
        "authority_doc_count": 5,
        "unknown_path_count": 0,
    }


def test_topn_gate_is_manual_when_no_local_signal_artifact_exists(monkeypatch) -> None:
    monkeypatch.setattr("tools.verify_changed._topn_input_available", lambda: False)

    assert _runnable_gate("topn", ("src/backtest/panel_native/selection.py",)) is None


def test_topn_gate_is_runnable_when_local_signal_artifact_exists(monkeypatch) -> None:
    monkeypatch.setattr("tools.verify_changed._topn_input_available", lambda: True)

    command = _runnable_gate("topn", ("src/backtest/panel_native/selection.py",))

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
                "strategy_library/published/demo/web_cache/cache.py",
                "web/library/runtime.py",
            )
        if normalized_args[:2] == ("ls-files", "--others"):
            return ("tests/test_example.py",)
        return ()

    monkeypatch.setattr("tools.verify_changed._git_output", fake_git_output)

    assert collect_changed_paths(tmp_path) == ("tests/test_example.py", "web/library/runtime.py")


def test_unreadable_python_paths_remain_in_validation_scope(monkeypatch) -> None:
    original_is_file = Path.is_file

    def failing_is_file(path: Path) -> bool:
        if path.name == "unreadable.py":
            raise PermissionError("access denied")
        return original_is_file(path)

    monkeypatch.setattr(Path, "is_file", failing_is_file)

    assert _python_paths(("src/core/unreadable.py",), existing_only=True) == ("src/core/unreadable.py",)
    assert _changed_test_paths(("tests/unreadable.py",)) == ("tests/unreadable.py",)


def test_manifest_file_is_valid_json() -> None:
    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    assert payload["schema_version"] == 1
    assert payload["default_rule"] == "unknown"


def test_execute_plan_streams_ordered_steps_and_stops_at_failure(monkeypatch, capsys):
    from tools import verify_changed

    plan = verify_changed.build_plan(("tests/architecture/test_verify_changed.py",))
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
    assert all(command[4] == "--force-exclude" for command in commands)
    assert tuple(path for command in commands for path in command[5:]) == paths


def test_execute_plan_batches_large_ruff_commands(monkeypatch) -> None:
    from tools import verify_changed

    paths = tuple(f"research/strategies/{'long_name_' * 8}{i}.py" for i in range(650))
    prefix = [verify_changed.sys.executable, "-m", "ruff", "check", "--force-exclude"]
    calls = []
    monkeypatch.setattr(verify_changed, "_runnable_gate", lambda *_: ([*prefix, *paths], verify_changed.ROOT))

    def run(command, **kwargs):
        assert len(verify_changed.subprocess.list2cmdline(command).encode("utf-16-le")) <= 32000
        calls.extend(command[len(prefix) :])
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(verify_changed, "run_live_command", run)
    plan = SimpleNamespace(local_gates=("ruff",), paths_for_gate=lambda gate: paths)
    assert verify_changed.execute_plan(plan) == 0
    assert tuple(calls) == paths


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


@pytest.mark.parametrize(
    ("relative", "expected_returncode"),
    (
        ("strategy_library/generated/example.py", 0),
        ("strategy_library/published/example/strategy.py", 0),
        ("src/core/example.py", 1),
    ),
)
def test_explicit_lint_paths_respect_existing_exclusions(tmp_path, monkeypatch, relative, expected_returncode):
    from tools import verify_changed

    (tmp_path / "pyproject.toml").write_bytes((verify_changed.ROOT / "pyproject.toml").read_bytes())
    source = tmp_path / relative
    source.parent.mkdir(parents=True)
    source.write_text("def example():\n    unused = 1\n", encoding="utf-8")
    monkeypatch.setattr(verify_changed, "ROOT", tmp_path)
    monkeypatch.setattr(verify_changed, "collect_changed_paths", lambda **kwargs: (relative,))

    assert verify_changed.main(["--staged", "--ruff-only"]) == expected_returncode
    command, cwd = verify_changed._runnable_gate("ruff", (relative,))
    assert verify_changed.subprocess.run(command, cwd=cwd, check=False).returncode == expected_returncode
