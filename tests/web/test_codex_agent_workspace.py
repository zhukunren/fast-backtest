from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.support.env import try_test_symlink
from web.domains.codex.execution.agent_workspace import (
    prepare_workspace,
    read_task_file,
    seed_task_files,
    write_task_json,
)
from web.domains.codex.requests.contract import authoring_template, normalize_request, validate_candidate


@pytest.fixture
def workspace_repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    project = Path(__file__).resolve().parents[2]
    for relative in (
        "strategies/templates/iterative_template.py",
        "strategy_library/generated/target_weight_reference.py",
        "web/domains/codex/execution/agent_cli.py",
    ):
        destination = root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(project / relative, destination)
    return root


def test_workspace_contains_actual_uncommitted_project_and_preserves_source(tmp_path, workspace_repo, monkeypatch):
    root, output = workspace_repo, tmp_path / "runs"
    (root / "AGENTS.md").write_text("original")
    subprocess.run(["git", "add", "AGENTS.md"], cwd=root, check=True)
    (root / "AGENTS.md").write_text("uncommitted rules")
    (root / "new_source.py").write_text("untracked code")
    (root / ".env").write_text("private")
    (root / "output").mkdir()
    (root / "output/old_result").write_text("not source")
    (root / ".venv").mkdir()
    (root / "config").mkdir()
    (root / "config/config.ini").write_text("[test]\napi_token = fixture-secret\nsetting = retained\n")
    users = root / "config/principals.json"
    users.write_text("{}")
    monkeypatch.setenv("WEB_CODEX_USERS_FILE", str(users))
    (root / "web/domains/codex/execution/agent_cli.py").write_text("task command")
    workspace = prepare_workspace(
        root, output, "task.py", {"iterations": 1, "portfolio_num_j": 3, "portfolio_num_i": 2}, 60
    )
    assert (workspace / "AGENTS.md").read_text() == "uncommitted rules"
    assert (workspace / "new_source.py").read_text() == "untracked code"
    assert not (workspace / ".env").exists() and not (workspace / "output").exists()
    task_file = workspace / ".codex-task/task.json"
    assert Path(sys.executable).name in json.loads(task_file.read_text(encoding="utf-8"))["backtest_command"]
    assert not (workspace / ".venv").exists()
    assert not (workspace / "config/principals.json").exists()
    assert (workspace / "config/config.ini").read_text() == "[test]\napi_token = <redacted>\nsetting = retained\n"
    (workspace / "new_source.py").write_text("edited by agent")
    source = workspace / "strategy_library/generated/task.py"
    description = workspace / ".codex-task/strategy_description.json"
    source.write_text("agent's strategy")
    description.write_text('{"agent":"description"}')
    (root / "web/domains/codex/execution/agent_cli.py").write_text("updated submission protocol")
    assert (root / "new_source.py").read_text() == "untracked code"
    assert prepare_workspace(root, output, "task.py", {}, 60) == workspace
    assert (workspace / "new_source.py").read_text() == "edited by agent"
    assert source.read_text() == "agent's strategy"
    assert description.read_text() == '{"agent":"description"}'
    assert (workspace / ".codex-task/backtest.py").read_text() == "updated submission protocol"
    assert json.loads(task_file.read_text(encoding="utf-8"))["source"].endswith("task.py")


@pytest.mark.parametrize(
    ("engine", "mode"),
    [
        ("slot_broker", "curve"),
        ("slot", "assess"),
        (None, "single"),
        ("target_weight", "curve"),
        ("target_weight", "assess"),
    ],
)
def test_seeded_strategies_compile_with_fixed_contract_and_require_description(
    tmp_path, workspace_repo, monkeypatch, engine, mode
):
    from strategies.api import load_strategy_descriptor

    raw = {
        "requirement": "按用户规则实现",
        "start_date": "20240101",
        "end_date": "20250101",
        "portfolio_engine": engine,
        "run_mode": mode,
    }
    if mode == "single":
        raw["single_stock_code"] = "600001.SH"
    else:
        raw["min_win_rate"] = 0.5
        if engine == "target_weight":
            raw.update(target_exposure=0.7, max_positions=4, rebalance_frequency="week_end")
        else:
            raw.update(portfolio_num_j=3, portfolio_num_i=2)
    request = normalize_request(raw)
    module_name = f"startup_{engine}_{mode}"
    workspace = prepare_workspace(workspace_repo, tmp_path / "runs", module_name + ".py", request, 60)
    task = json.loads((workspace / ".codex-task/task.json").read_text(encoding="utf-8"))
    assert task["template"] == authoring_template(request)
    assert Path(sys.executable).name in task["backtest_command"]
    assert ".codex-task/backtest.py" in task["backtest_command"]
    source = (workspace / task["source"]).read_text(encoding="utf-8")
    description = json.loads((workspace / task["description"]).read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match=r"profile.title"):
        validate_candidate({"source": source, "description": description}, request)

    monkeypatch.syspath_prepend(str(workspace / "strategy_library/generated"))
    descriptor = load_strategy_descriptor(module_name, reload_module=True)
    meta = descriptor.strategy.STRATEGY_META
    assert meta["name"] == module_name
    if mode == "single":
        assert descriptor.plan.execution_mode == "single"
        assert callable(descriptor.strategy.build_single_signals)
    else:
        assert descriptor.plan.shared_plan.feature_plan is not None
        if engine == "target_weight":
            construction = meta["portfolio_construction"]
            assert (
                construction["target_exposure"],
                construction["max_positions"],
                construction["rebalance_frequency"],
            ) == (0.7, 4, "week_end")
            assert not hasattr(descriptor.strategy, "compute_signals")
            assert not {"portfolio_num_j", "portfolio_num_i", "sort_spec", "validation"}.intersection(meta)
            assert descriptor.strategy.STRATEGY_DESCRIPTION == {}
        else:
            assert (meta["portfolio_num_j"], meta["portfolio_num_i"]) == (3, 2)


def test_seeding_keeps_existing_source_and_description(tmp_path):
    (tmp_path / "strategy_library/generated").mkdir(parents=True)
    (tmp_path / ".codex-task").mkdir()
    source = tmp_path / "strategy_library/generated/existing.py"
    description = tmp_path / ".codex-task/strategy_description.json"
    source.write_text("existing strategy")
    description.write_text('{"existing":true}')
    seed_task_files(tmp_path, "existing.py", {"portfolio_engine": "saved_custom_preset"})
    assert source.read_text() == "existing strategy"
    assert description.read_text() == '{"existing":true}'


def test_workspace_uses_the_admitted_custom_preset_for_source_and_task(tmp_path, workspace_repo, monkeypatch):
    from core.exceptions import DataValidationError
    from strategies.api import load_strategy_descriptor
    from tests.support.codex_input_contract import extended_catalog
    from web.strategies.execution_plan import StrategyExecutionPlan

    catalog, labels = extended_catalog()
    engine = "preset_b"
    raw = dict(
        requirement="固定目标权重",
        start_date="20240101",
        end_date="20250101",
        portfolio_engine=engine,
        run_mode="curve",
        min_return=0.1,
        target_exposure=0.7,
        max_positions=4,
        rebalance_frequency="week_end",
    )
    request = normalize_request(raw, engine_catalog=catalog, engine_labels=labels)
    plan = StrategyExecutionPlan(catalog.resolve(engine, "curve"), isolated=False)
    run_root = tmp_path / "runs"
    workspace = prepare_workspace(workspace_repo, run_root, "custom_weights.py", request, 60, execution_plan=plan)
    task = json.loads((workspace / ".codex-task/task.json").read_text(encoding="utf-8"))
    assert task["template"] == "strategy_library/generated/target_weight_reference.py"
    assert task["request"]["portfolio_engine"] == engine
    monkeypatch.syspath_prepend(str((workspace / task["source"]).parent))
    strategy = load_strategy_descriptor("custom_weights", reload_module=True).strategy
    construction = strategy.STRATEGY_META["portfolio_construction"]
    assert (construction["target_exposure"], construction["max_positions"], construction["rebalance_frequency"]) == (
        0.7,
        4,
        "week_end",
    )
    assert construction["mode"] == "target_weight"
    # Resume can refresh the command using the saved workspace without loading a catalog.
    assert prepare_workspace(workspace_repo, run_root, "custom_weights.py", request, 60) == workspace
    with pytest.raises(DataValidationError, match="differs from the admitted execution plan"):
        prepare_workspace(
            workspace_repo, tmp_path / "other", "other.py", {**request, "run_mode": "assess"}, 60, execution_plan=plan
        )


@pytest.mark.parametrize("source_name", ["../outside.py", "/tmp/outside.py", "description.json"])
def test_seeding_rejects_source_paths_outside_generated(tmp_path, source_name):
    with pytest.raises(ValueError, match="文件名"):
        seed_task_files(tmp_path, source_name, {})


def test_task_files_reject_symlinks_escape(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "private"
    outside.write_text("private")
    linked = workspace / "linked"
    if not try_test_symlink(linked, outside):
        pytest.skip("creating a symbolic link requires host permission")
    with pytest.raises(ValueError, match="外部"):
        read_task_file(linked, workspace)
    with pytest.raises(ValueError, match="外部"):
        write_task_json(linked, {}, workspace)
    target = workspace / "nested"
    assert try_test_symlink(target, tmp_path, directory=True)
    with pytest.raises(ValueError, match="外部"):
        write_task_json(target / "new.json", {}, workspace)


def test_task_files_reject_oversize(tmp_path):
    path = tmp_path / "file"
    path.write_text("12345")
    with pytest.raises(ValueError, match="大小"):
        read_task_file(path, tmp_path, 4)


def test_external_runtime_has_its_own_credentials_state_and_readonly_host_skills(tmp_path):
    from web.domains.codex.execution.agent_runtime import systemd_command, task_codex_home

    host, workspace = tmp_path / "host", tmp_path / "task/workspace"
    host.mkdir()
    workspace.mkdir(parents=True)
    (host / "auth.json").write_text('{"credential":"private-credential-sentinel"}')
    (host / "config.toml").write_text('model="same-as-cli"')
    (host / "skills").mkdir()
    home = task_codex_home(host, workspace)
    assert home != host and home.parent == workspace.parent
    # Windows reports DOS read/write attributes rather than POSIX mode bits.
    # Credential isolation and independent writes below remain cross-platform.
    if __import__("os").name == "posix":
        assert home.stat().st_mode & 0o777 == 0o700
        assert (home / "auth.json").stat().st_mode & 0o777 == 0o600
        assert (home / "skills").resolve() == host / "skills"
    assert (home / "config.toml").read_text() == (host / "config.toml").read_text()
    (home / "auth.json").write_text("updated-in-task")
    assert "private-credential-sentinel" in (host / "auth.json").read_text()
    if __import__("pathlib").Path("/run/systemd/system").is_dir():
        args = systemd_command(
            ["python", "-m", "worker"], workspace=workspace, home=home, unit="test.service", memory=1024
        )
        assert "--property=ProtectSystem=strict" in args
        assert "--property=NoNewPrivileges=yes" in args
        assert "--property=KillMode=control-group" in args
        assert "--property=ReadWritePaths=" + str(workspace) + " " + str(home) in args
        assert "private-credential-sentinel" not in " ".join(args)
