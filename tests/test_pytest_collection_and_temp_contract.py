from __future__ import annotations

import configparser
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

from tests_support.pytest_contract_probes import (
    CONCURRENT_TEMP_PROBE,
    ENVIRONMENT_ISOLATION_PROBE,
    FAILED_CLOSE_PROBE,
    TEMP_PROBE,
)
from core.local_artifact_paths import pytest_workspace_root
from tests_support.pytest_temp import ACTIVE_MARKER_SUFFIX, cleanup_stale_entries


ROOT = Path(__file__).resolve().parents[1]
PYTEST_INI = ROOT / "pytest.ini"
DEFAULT_TEMP_ROOT = pytest_workspace_root()

_COLLECTION_SCRIPT = r"""
import json
import os
from pathlib import Path
import sys

import pytest


class NodeIdReporter:
    def pytest_collection_finish(self, session):
        nodeids = sorted((item.nodeid for item in session.items), key=str.casefold)
        Path(os.environ["WP02_COLLECTION_OUT"]).write_text(
            json.dumps(nodeids),
            encoding="utf-8",
        )


raise SystemExit(
    pytest.main(["--collect-only", "-q", *sys.argv[1:]], plugins=[NodeIdReporter()])
)
"""

def _subprocess_env(**updates: str) -> dict[str, str]:
    env = os.environ.copy()
    env.update(updates)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    return env


@pytest.fixture
def repository_probe_file(request: pytest.FixtureRequest) -> Path:
    probe_dir = (
        ROOT
        / "output"
        / "tools"
        / "wp02_contract"
        / f"{os.getpid()}_{uuid.uuid4().hex}"
    )
    probe_dir.mkdir(parents=True)
    path = probe_dir / "test_probe.py"

    def _cleanup() -> None:
        shutil.rmtree(probe_dir)

    request.addfinalizer(_cleanup)
    return path


def _run_collection(output_path: Path, *paths: str) -> tuple[str, ...]:
    completed = subprocess.run(
        [sys.executable, "-c", _COLLECTION_SCRIPT, *paths],
        cwd=str(ROOT),
        env=_subprocess_env(WP02_COLLECTION_OUT=str(output_path)),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    assert completed.returncode == 0, (
        f"pytest collection failed with exit code {completed.returncode}\n"
        f"stdout:\n{completed.stdout}\n"
        f"stderr:\n{completed.stderr}"
    )
    nodeids = json.loads(output_path.read_text(encoding="utf-8"))
    assert isinstance(nodeids, list)
    assert all(isinstance(nodeid, str) for nodeid in nodeids)
    return tuple(nodeids)


def _run_temp_probe(
    probe_file: Path,
    output_path: Path,
    *pytest_args: str,
) -> dict[str, str]:
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", *pytest_args, str(probe_file)],
        cwd=str(ROOT),
        env=_subprocess_env(
            PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
            WP02_TEMP_PROBE_OUT=str(output_path),
        ),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    assert completed.returncode == 0, (
        f"pytest temp probe failed with exit code {completed.returncode}\n"
        f"stdout:\n{completed.stdout}\n"
        f"stderr:\n{completed.stderr}"
    )
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    assert set(payload) == {"basetemp", "tmp_path"}
    assert all(isinstance(value, str) for value in payload.values())
    return payload


def _run_environment_probe(probe_file: Path, output_path: Path) -> dict[str, object]:
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(probe_file)],
        cwd=str(ROOT),
        env=_subprocess_env(
            PORTFOLIO_ENGINE="broker",
            PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
            WEB_ADMIN_TOKEN="inherited-secret",
            WEB_TASK_STATE_DB=str(output_path.parent / "inherited.sqlite3"),
            WP02_TEMP_PROBE_OUT=str(output_path),
        ),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    assert completed.returncode == 0, (
        f"pytest environment probe failed with exit code {completed.returncode}\n"
        f"stdout:\n{completed.stdout}\n"
        f"stderr:\n{completed.stderr}"
    )
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def _run_failed_close_probe(
    probe_file: Path,
    output_path: Path,
    *,
    ci: bool,
) -> tuple[subprocess.CompletedProcess[str], dict[str, str]]:
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(probe_file)],
        cwd=str(ROOT),
        env=_subprocess_env(
            CI="true" if ci else "false",
            PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
            WP02_TEMP_PROBE_OUT=str(output_path),
        ),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    assert output_path.is_file(), (
        "cleanup-failure probe did not reach its test body\n"
        f"stdout:\n{completed.stdout}\n"
        f"stderr:\n{completed.stderr}"
    )
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    assert set(payload) == {"basetemp", "tmp_path"}
    assert all(isinstance(value, str) for value in payload.values())
    return completed, payload


def _top_level_temp_names(prefix: str) -> tuple[str, ...]:
    if not DEFAULT_TEMP_ROOT.is_dir():
        return ()
    return tuple(
        sorted(
            (
                entry.name
                for entry in DEFAULT_TEMP_ROOT.iterdir()
                if entry.is_dir() and entry.name.startswith(prefix)
            ),
            key=str.casefold,
        )
    )


def _top_level_marker_names() -> tuple[str, ...]:
    if not DEFAULT_TEMP_ROOT.is_dir():
        return ()
    return tuple(
        sorted(
            (
                entry.name
                for entry in DEFAULT_TEMP_ROOT.iterdir()
                if entry.is_file()
                and entry.name.startswith(".run_")
                and entry.name.endswith(ACTIVE_MARKER_SUFFIX)
            ),
            key=str.casefold,
        )
    )


def _active_marker_for(run_dir: Path) -> Path:
    return run_dir.parent / f".{run_dir.name}{ACTIVE_MARKER_SUFFIX}"


def _release_and_collect_processes(
    processes: list[subprocess.Popen[str]],
    release_file: Path,
) -> list[tuple[int, str, str]]:
    release_error: OSError | None = None
    try:
        release_file.write_text("release", encoding="utf-8")
    except OSError as exc:
        release_error = exc
        for process in processes:
            if process.poll() is None:
                process.terminate()
    results: list[tuple[int, str, str]] = []
    for process in processes:
        try:
            stdout, stderr = process.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
            stdout, stderr = process.communicate()
        assert process.returncode is not None
        results.append((process.returncode, stdout, stderr))
    if release_error is not None:
        raise release_error
    return results


def test_pytest_ini_defines_the_single_full_collection_scope() -> None:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(PYTEST_INI, encoding="utf-8")
    pytest_config = parser["pytest"]

    testpaths = pytest_config.get("testpaths", "").split()
    assert sorted(testpaths, key=str.casefold) == ["tests", "web/tests"]

    addopts = shlex.split(pytest_config.get("addopts", ""), posix=True)
    assert "--basetemp" not in addopts
    assert not any(option.startswith("--basetemp=") for option in addopts)


@pytest.mark.integration
def test_default_collection_matches_explicit_full_collection(tmp_path: Path) -> None:
    default_nodeids = _run_collection(tmp_path / "default-nodeids.json")
    explicit_nodeids = _run_collection(
        tmp_path / "explicit-nodeids.json",
        "tests",
        "web/tests",
    )

    assert default_nodeids == explicit_nodeids


@pytest.mark.integration
def test_explicit_basetemp_is_respected(
    tmp_path: Path,
    repository_probe_file: Path,
) -> None:
    probe_file = repository_probe_file
    probe_file.write_text(TEMP_PROBE, encoding="utf-8")
    explicit_basetemp = tmp_path / "caller-owned-basetemp"
    before_runs = set(_top_level_temp_names("run_"))
    before_markers = set(_top_level_marker_names())

    payload = _run_temp_probe(
        probe_file,
        tmp_path / "explicit-result.json",
        "--basetemp",
        str(explicit_basetemp),
    )

    assert Path(payload["basetemp"]) == explicit_basetemp.resolve()
    Path(payload["tmp_path"]).relative_to(explicit_basetemp.resolve())
    assert set(_top_level_temp_names("run_")) - before_runs == set()
    assert set(_top_level_marker_names()) - before_markers == set()


@pytest.mark.integration
def test_pytest_clears_inherited_product_environment_before_test_imports(
    tmp_path: Path,
    repository_probe_file: Path,
) -> None:
    repository_probe_file.write_text(ENVIRONMENT_ISOLATION_PROBE, encoding="utf-8")
    payload = _run_environment_probe(
        repository_probe_file,
        tmp_path / "environment-isolation.json",
    )

    assert payload["portfolio_engine"] is None
    assert payload["web_admin_token"] is None
    basetemp = Path(str(payload["basetemp"]))
    task_state = Path(str(payload["task_state"]))
    assert task_state == basetemp / "web_task_state.sqlite3"


@pytest.mark.integration
def test_consecutive_default_sessions_leave_no_orphan_temp_dirs(
    tmp_path: Path,
    repository_probe_file: Path,
) -> None:
    probe_file = repository_probe_file
    probe_file.write_text(TEMP_PROBE, encoding="utf-8")
    before_tmp_paths = set(_top_level_temp_names("tmp_path_"))

    payloads = [
        _run_temp_probe(probe_file, tmp_path / f"default-result-{index}.json")
        for index in range(2)
    ]

    run_dirs = [Path(payload["basetemp"]) for payload in payloads]
    assert run_dirs[0] != run_dirs[1]
    for payload, run_dir in zip(payloads, run_dirs, strict=True):
        assert run_dir.parent == DEFAULT_TEMP_ROOT.resolve()
        assert run_dir.name.startswith("run_")
        Path(payload["tmp_path"]).relative_to(run_dir)
        assert not run_dir.exists(), f"completed pytest run was not cleaned: {run_dir}"

    added_tmp_paths = sorted(
        set(_top_level_temp_names("tmp_path_")) - before_tmp_paths,
        key=str.casefold,
    )
    assert added_tmp_paths == []


@pytest.mark.integration
def test_concurrent_default_sessions_are_isolated_and_fully_cleaned(
    tmp_path: Path,
    repository_probe_file: Path,
) -> None:
    process_count = 4
    probe_file = repository_probe_file
    probe_file.write_text(CONCURRENT_TEMP_PROBE, encoding="utf-8")
    release_file = tmp_path / "release-concurrent-probes"
    output_paths = [tmp_path / f"concurrent-result-{index}.json" for index in range(process_count)]
    ready_paths = [tmp_path / f"concurrent-ready-{index}.json" for index in range(process_count)]
    before_runs = set(_top_level_temp_names("run_"))
    before_markers = set(_top_level_marker_names())
    processes: list[subprocess.Popen[str]] = []
    process_results: list[tuple[int, str, str]] = []
    try:
        for output_path, ready_path in zip(output_paths, ready_paths, strict=True):
            processes.append(
                subprocess.Popen(
                    [sys.executable, "-m", "pytest", "-q", str(probe_file)],
                    cwd=str(ROOT),
                    env=_subprocess_env(
                        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                        WP02_TEMP_PROBE_OUT=str(output_path),
                        WP02_TEMP_READY_OUT=str(ready_path),
                        WP02_TEMP_RELEASE=str(release_file),
                    ),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
            )
        deadline = time.monotonic() + 30
        while not all(path.is_file() for path in ready_paths):
            if time.monotonic() >= deadline or any(
                process.poll() is not None for process in processes
            ):
                break
            time.sleep(0.02)

        all_ready = all(path.is_file() for path in ready_paths)
        active_payloads = (
            [json.loads(path.read_text(encoding="utf-8")) for path in ready_paths]
            if all_ready
            else []
        )
        missing_while_active: list[str] = []
        for payload in active_payloads:
            run_dir = Path(payload["basetemp"])
            for expected_path in (run_dir, _active_marker_for(run_dir)):
                if not expected_path.exists():
                    missing_while_active.append(str(expected_path))
    finally:
        process_results = _release_and_collect_processes(processes, release_file)

    diagnostics = "\n\n".join(
        f"process {index}: exit={returncode}\nstdout:\n{stdout}\nstderr:\n{stderr}"
        for index, (returncode, stdout, stderr) in enumerate(process_results)
    )
    assert all_ready, f"not all concurrent probes reached the barrier\n{diagnostics}"
    assert missing_while_active == []
    assert all(returncode == 0 for returncode, _, _ in process_results), diagnostics

    payloads = [
        json.loads(output_path.read_text(encoding="utf-8"))
        for output_path in output_paths
    ]
    run_dirs = [Path(payload["basetemp"]) for payload in payloads]
    assert len(set(run_dirs)) == process_count
    for payload, run_dir in zip(payloads, run_dirs, strict=True):
        assert run_dir.parent == DEFAULT_TEMP_ROOT.resolve()
        assert run_dir.name.startswith("run_")
        Path(payload["tmp_path"]).relative_to(run_dir)
        assert not run_dir.exists(), f"concurrent pytest run was not cleaned: {run_dir}"
        marker = _active_marker_for(run_dir)
        assert not marker.exists(), f"concurrent pytest marker was not cleaned: {marker}"

    assert set(_top_level_temp_names("run_")) - before_runs == set()
    assert set(_top_level_marker_names()) - before_markers == set()


@pytest.mark.integration
def test_teardown_delete_failure_warns_locally_and_fails_in_ci(
    tmp_path: Path,
    repository_probe_file: Path,
) -> None:
    probe_file = repository_probe_file
    probe_file.write_text(FAILED_CLOSE_PROBE, encoding="utf-8")
    leftover_paths: list[Path] = []

    try:
        local_completed, local_payload = _run_failed_close_probe(
            probe_file,
            tmp_path / "local-close-failure.json",
            ci=False,
        )
        local_run = Path(local_payload["basetemp"])
        leftover_paths.extend((local_run, _active_marker_for(local_run)))
        local_output = f"{local_completed.stdout}\n{local_completed.stderr}"
        assert local_completed.returncode == 0, local_output
        assert str(local_run.absolute()) in local_output
        assert "warning" in local_output.casefold()
        assert "PermissionError" in local_output

        cleanup_stale_entries(DEFAULT_TEMP_ROOT, strict=True)
        assert all(not path.exists() for path in leftover_paths)
        leftover_paths.clear()

        ci_completed, ci_payload = _run_failed_close_probe(
            probe_file,
            tmp_path / "ci-close-failure.json",
            ci=True,
        )
        ci_run = Path(ci_payload["basetemp"])
        leftover_paths.extend((ci_run, _active_marker_for(ci_run)))
        ci_output = f"{ci_completed.stdout}\n{ci_completed.stderr}"
        assert ci_completed.returncode != 0, ci_output
        assert str(ci_run.absolute()) in ci_output
        assert "PermissionError" in ci_output
    finally:
        cleanup_stale_entries(DEFAULT_TEMP_ROOT, strict=True)

    assert all(not path.exists() for path in leftover_paths)
