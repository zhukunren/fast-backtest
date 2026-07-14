from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from core.research_campaign import initialize_campaign
from tools import codex_strategy


ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.unit


def test_codex_worker_audit_policy_blocks_network_process_and_outside_write(tmp_path) -> None:
    allowed_root = tmp_path / "allowed"
    outside_path = tmp_path / "outside.txt"
    script = r"""
import json
import socket
import subprocess
import sys
from pathlib import Path

from tools.codex_worker_bootstrap import install_worker_audit_policy

allowed = Path(sys.argv[1])
outside = Path(sys.argv[2])
allowed.mkdir(parents=True, exist_ok=True)
outside.write_text("keep", encoding="utf-8")
sys.dont_write_bytecode = True
install_worker_audit_policy((allowed,))
results = {}
(allowed / "inside.txt").write_text("ok", encoding="utf-8")
(allowed / "inside.txt").replace(allowed / "inside-renamed.txt")
for name, action in (
    ("network", lambda: socket.socket()),
    ("process", lambda: subprocess.run([sys.executable, "-V"], check=False)),
    ("outside_write", lambda: outside.write_text("denied", encoding="utf-8")),
    ("outside_remove", lambda: outside.unlink()),
    ("outside_mkdir", lambda: outside.with_suffix(".dir").mkdir()),
):
    try:
        action()
    except PermissionError:
        results[name] = "denied"
    else:
        results[name] = "allowed"
print(json.dumps(results, sort_keys=True))
"""

    completed = subprocess.run(
        [sys.executable, "-c", script, str(allowed_root), str(outside_path)],
        cwd=str(ROOT),
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )

    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout) == {
        "network": "denied",
        "outside_mkdir": "denied",
        "outside_remove": "denied",
        "outside_write": "denied",
        "process": "denied",
    }
    assert (allowed_root / "inside-renamed.txt").read_text(encoding="utf-8") == "ok"
    assert outside_path.read_text(encoding="utf-8") == "keep"


def test_codex_worker_bootstrap_forwards_underlying_cli_options(tmp_path) -> None:
    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "codex_worker_bootstrap.py"),
            "--entrypoint",
            "backtest",
            "--write-roots-json",
            json.dumps([str(tmp_path)]),
            "--",
            "--help",
        ],
        cwd=str(ROOT),
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )

    assert completed.returncode == 0, completed.stderr
    assert "--module" in completed.stdout
    assert "--campaign-id" in completed.stdout


def test_codex_worker_policy_allows_only_registered_campaign_database_files(tmp_path) -> None:
    db_path = tmp_path / "codex_campaigns" / "campaigns.sqlite3"
    initialize_campaign(
        db_path,
        campaign_id="campaign-a",
        max_candidates=2,
        sealed_protocol_sha256="1" * 64,
    )
    script = r"""
import json
import sys
from pathlib import Path

from core.research_campaign import get_campaign
from tools.codex_worker_bootstrap import install_worker_audit_policy

db = Path(sys.argv[1]).resolve()
roots = (db, Path(f"{db}-journal"), Path(f"{db}-shm"), Path(f"{db}-wal"))
install_worker_audit_policy(roots)
print(json.dumps(get_campaign(db, campaign_id="campaign-a"), sort_keys=True))
"""

    completed = subprocess.run(
        [sys.executable, "-c", script, str(db_path)],
        cwd=str(ROOT),
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )

    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout)["status"] == "open"


def test_codex_strategy_sanitizes_secrets_and_forces_serial_worker(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("SAFE_SETTING", "visible")
    monkeypatch.setenv("BROKER_API_TOKEN", "hidden")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path / "untrusted_imports"))
    monkeypatch.setattr(
        codex_strategy,
        "_trusted_git_identity",
        lambda: {"commit": "a" * 40, "branch": "main", "dirty": False},
    )
    env = codex_strategy._sanitized_env(tmp_path)

    assert env["SAFE_SETTING"] == "visible"
    assert "BROKER_API_TOKEN" not in env
    assert "PYTHONPATH" not in env
    assert env["RUN_META_GIT"] == "0"
    assert env["N_JOBS"] == "1"
    assert env["OMP_NUM_THREADS"] == "1"
    assert env["OPENBLAS_NUM_THREADS"] == "1"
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
    assert args[args.index("--n-jobs") + 1] == "1"
    assert "8" not in args


def test_codex_strategy_rejects_broad_output_roots_and_debug_bypasses(monkeypatch, tmp_path) -> None:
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
    with pytest.raises(ValueError, match="debug safety bypass"):
        codex_strategy.main(
            [
                "backtest",
                "--module",
                "strategy_library.generated.demo",
                "--output-dir",
                str(tmp_path / "output" / "run"),
                "--skip-static-check",
            ]
        )
    with pytest.raises(ValueError, match="debug safety bypass"):
        codex_strategy.main(
            [
                "backtest",
                "--module",
                "strategy_library.generated.demo",
                "--output-dir",
                str(tmp_path / "output" / "run"),
                "--skip-static",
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
        assert "--" in args[0]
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
