from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tools import codex_strategy


pytestmark = pytest.mark.unit


def test_codex_strategy_preserves_trusted_environment_and_parallelism(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("SAFE_SETTING", "visible")
    monkeypatch.setenv("BROKER_API_TOKEN", "available")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path / "untrusted_imports"))
    monkeypatch.delenv("N_JOBS", raising=False)
    monkeypatch.setattr(
        codex_strategy,
        "_trusted_git_identity",
        lambda: {"commit": "a" * 40, "branch": "main", "dirty": False},
    )
    env = codex_strategy._trusted_local_env(tmp_path)

    assert env["SAFE_SETTING"] == "visible"
    assert env["BROKER_API_TOKEN"] == "available"
    assert "PYTHONPATH" not in env
    assert env["RUN_META_GIT"] == "0"
    assert "N_JOBS" not in env
    assert json.loads(env["CODEX_GIT_IDENTITY_JSON"])["commit"] == "a" * 40

    captured: dict[str, object] = {}

    def _fake_run_worker(*, entrypoint, args, output_root, timeout_sec):
        captured.update(
            {
                "entrypoint": entrypoint,
                "args": list(args),
                "output_root": output_root,
                "timeout_sec": timeout_sec,
            }
        )
        return 0

    monkeypatch.setattr(codex_strategy, "_run_worker", _fake_run_worker)
    monkeypatch.setattr(codex_strategy, "ROOT", tmp_path)
    output_root = tmp_path / "output" / "run"

    rc = codex_strategy.main(
        [
            "backtest",
            "--module",
            "strategy_library.generated.demo",
            "--start-time",
            "20250102",
            "--end-time",
            "20250131",
            "--n-jobs",
            "8",
            "--skip-static-check",
            "--output-dir",
            str(output_root),
            "--worker-timeout",
            "12",
        ]
    )

    args = captured["args"]
    assert rc == 0
    assert captured["entrypoint"] == "backtest"
    assert captured["timeout_sec"] == 12
    assert captured["output_root"] == output_root.resolve()
    assert args.count("--n-jobs") == 1
    assert args[args.index("--n-jobs") + 1] == "8"
    assert "--skip-static-check" in args


def test_codex_strategy_rejects_broad_output_roots_and_ambiguous_options(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(codex_strategy, "ROOT", tmp_path)

    with pytest.raises(ValueError, match="output must be inside"):
        codex_strategy.main(
            [
                "backtest",
                "--module",
                "strategy_library.generated.demo",
                "--output-dir",
                str(tmp_path / "outside"),
            ]
        )
    with pytest.raises(ValueError, match="duplicate options"):
        codex_strategy.main(
            [
                "backtest",
                "--module",
                "strategy_library.generated.first",
                "--module",
                "strategy_library.generated.second",
            ]
        )
    with pytest.raises(ValueError, match="approved strategy namespaces"):
        codex_strategy.main(
            [
                "validate",
                "--module",
                str(tmp_path / "outside.py"),
            ]
        )


def test_codex_strategy_limits_campaign_database_location(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(codex_strategy, "ROOT", tmp_path)
    allowed_db = tmp_path / "output" / "codex_campaigns" / "research.sqlite3"

    paths = codex_strategy._campaign_db_write_paths(["--campaign-id", "campaign-a", "--campaign-db", str(allowed_db)])

    assert paths[0] == allowed_db.resolve()
    assert {path.name for path in paths[1:]} == {
        "research.sqlite3-journal",
        "research.sqlite3-shm",
        "research.sqlite3-wal",
    }
    with pytest.raises(ValueError, match="campaign DB must be inside"):
        codex_strategy._campaign_db_write_paths(
            [
                "--campaign-id",
                "campaign-a",
                "--campaign-db",
                str(tmp_path / "outside.sqlite3"),
            ]
        )


def test_codex_strategy_returns_stable_timeout_code(monkeypatch, tmp_path, capsys) -> None:
    monkeypatch.setattr(codex_strategy, "ROOT", tmp_path)
    monkeypatch.setattr(codex_strategy, "_trusted_git_identity", lambda: {})

    def _timeout(*args, **kwargs):
        assert args[0][1] == "-I"
        assert Path(args[0][2]).name == "agent_strategy_backtest.py"
        raise subprocess.TimeoutExpired(args[0], timeout=3, output="partial\n", stderr="stalled\n")

    monkeypatch.setattr(codex_strategy.subprocess, "run", _timeout)

    rc = codex_strategy._run_worker(
        entrypoint="backtest",
        args=["--module", "strategy_library.generated.demo"],
        output_root=tmp_path / "output" / "run",
        timeout_sec=3,
    )

    captured = capsys.readouterr()
    assert rc == 124
    assert "partial" in captured.out
    assert "stalled" in captured.err
    assert "timed out after 3 seconds" in captured.err
