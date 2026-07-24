"""Process and worktree identity helpers for the V1 D4 release harness."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import psutil

try:
    from tools.v1_d4_schedule import measurement_iterations_for_engine
except ModuleNotFoundError:
    from v1_d4_schedule import measurement_iterations_for_engine  # type: ignore[no-redef]


def _git(repo_root: Path, *args: str, binary: bool = False) -> bytes | str:
    command = ["git", "-c", f"safe.directory={Path(repo_root).resolve().as_posix()}", *args]
    completed = subprocess.run(command, cwd=repo_root, capture_output=True, check=False)
    if completed.returncode != 0:
        return b"" if binary else ""
    return completed.stdout if binary else completed.stdout.decode("utf-8", errors="replace").strip()


def _worktree_content_hash(repo_root: Path) -> str:
    digest = hashlib.sha256()
    digest.update(
        _git(
            repo_root,
            "diff",
            "--binary",
            "--no-ext-diff",
            "--no-textconv",
            "HEAD",
            "--",
            binary=True,
        )
    )
    raw = _git(repo_root, "ls-files", "--others", "--exclude-standard", "-z", binary=True)
    names = sorted(
        (item.decode("utf-8", errors="surrogateescape") for item in raw.split(b"\0") if item),
        key=str.casefold,
    )
    for name in names:
        digest.update(b"\0untracked\0")
        digest.update(name.encode("utf-8", errors="surrogateescape"))
        path = repo_root / name
        digest.update(path.read_bytes() if path.is_file() else b"missing")
    return digest.hexdigest()


def release_identity(repo_root: Path) -> dict[str, object]:
    repo_root = Path(repo_root).resolve()
    status = str(_git(repo_root, "status", "--porcelain=v1", "--untracked-files=all"))
    dirty = bool(status)
    return {
        "commit": _git(repo_root, "rev-parse", "HEAD"),
        "branch": _git(repo_root, "rev-parse", "--abbrev-ref", "HEAD"),
        "dirty": dirty,
        "status_sha256": hashlib.sha256(status.encode("utf-8")).hexdigest() if dirty else "",
        "worktree_sha256": _worktree_content_hash(repo_root) if dirty else "",
    }


def _process_tree_rss(
    process: psutil.Process,
    known_processes: dict[int, psutil.Process],
) -> int:
    try:
        for child in process.children(recursive=True):
            known_processes[child.pid] = child
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass
    total = 0
    for pid, item in list(known_processes.items()):
        try:
            total += int(item.memory_info().rss)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            known_processes.pop(pid, None)
            continue
    return total


def _resolve_cpu_affinity(available: list[int], index: int) -> int:
    if not available:
        raise ValueError("D4 probe process has no available CPU affinity")
    try:
        return int(available[index])
    except IndexError as exc:
        raise ValueError(f"D4 cpu-affinity-index is out of range: {index}") from exc


def run_release_probe(
    args,
    *,
    script_path: Path,
    release_name: str,
    repo_root: Path,
    engine_id: str,
    run_index: int,
    output_root: Path,
) -> dict[str, object]:
    run_root = output_root / "runs" / f"{engine_id}_{run_index:02d}_{release_name}"
    probe_output = run_root / "probe.json"
    run_output_root = run_root / "release_output"
    command = [
        sys.executable,
        str(Path(script_path).resolve()),
        "--probe",
        "--repo-root",
        str(repo_root),
        "--release-name",
        release_name,
        "--engine",
        engine_id,
        "--strategy",
        args.strategy,
        "--stock-codes",
        args.stock_codes,
        "--fixed-weights",
        args.fixed_weights,
        "--measurement-iterations",
        str(measurement_iterations_for_engine(args.measurement_iterations, engine_id)),
        "--internal-warmup-iterations",
        str(args.internal_warmup_iterations),
        "--start-date",
        args.start_date,
        "--end-date",
        args.end_date,
        "--panel-path",
        str(Path(args.panel_path).resolve()),
        "--panel-sha256",
        args.panel_sha256,
        "--probe-output",
        str(probe_output),
        "--run-output-root",
        str(run_output_root),
    ]
    run_root.mkdir(parents=True, exist_ok=True)
    stdout_path = run_root / "stdout.log"
    stderr_path = run_root / "stderr.log"
    started = time.perf_counter()
    with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
        env = os.environ.copy()
        env.update(
            {
                "MKL_NUM_THREADS": "1",
                "NUMEXPR_NUM_THREADS": "1",
                "OMP_NUM_THREADS": "1",
                "OPENBLAS_NUM_THREADS": "1",
                "PYTHONHASHSEED": "0",
            }
        )
        child = subprocess.Popen(command, cwd=repo_root, env=env, stdout=stdout, stderr=stderr)
        tracked = psutil.Process(child.pid)
        target_cpu = _resolve_cpu_affinity(tracked.cpu_affinity(), args.cpu_affinity_index)
        tracked.cpu_affinity([target_cpu])
        known_processes = {tracked.pid: tracked}
        peak_rss = 0
        while child.poll() is None:
            peak_rss = max(peak_rss, _process_tree_rss(tracked, known_processes))
            time.sleep(0.01)
        returncode = int(child.wait())
        peak_rss = max(peak_rss, _process_tree_rss(tracked, known_processes))
    duration = time.perf_counter() - started
    if returncode != 0 or not probe_output.is_file():
        tail = stderr_path.read_text(encoding="utf-8", errors="replace")[-4000:]
        raise RuntimeError(f"{release_name}/{engine_id} probe failed rc={returncode}: {tail}")
    payload = json.loads(probe_output.read_text(encoding="utf-8"))
    payload["duration_sec"] = duration
    payload["cpu_affinity"] = [target_cpu]
    payload["peak_rss_bytes"] = peak_rss
    payload["run_output_root"] = str(run_output_root)
    return payload


def tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    if not root.is_dir():
        return digest.hexdigest()
    files = sorted(
        (path for path in root.rglob("*") if path.is_file()),
        key=lambda path: path.as_posix().casefold(),
    )
    for path in files:
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


__all__ = ["release_identity", "run_release_probe", "tree_hash"]
