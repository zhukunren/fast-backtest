from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


_SECRET_PARTS = ("password", "passwd", "secret", "token", "api_key", "apikey", "credential")
_GIT_IDENTITY_ENV = "CODEX_GIT_IDENTITY_JSON"
_FORBIDDEN_BACKTEST_FLAGS = frozenset({"--allow-outside-generated", "--skip-static-check"})
_VALIDATION_MODULE_PREFIXES = (
    "strategies.",
    "strategy_library.builtin.",
    "strategy_library.custom.",
    "strategy_library.generated.",
    "strategy_library.validated.",
)


def _git_output(*args: str) -> str | None:
    creationflags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=str(ROOT),
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
            creationflags=creationflags,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout.strip() if completed.returncode == 0 else None


def _trusted_git_identity() -> dict[str, object]:
    commit = _git_output("rev-parse", "HEAD")
    if not commit:
        return {}
    status = _git_output("status", "--porcelain")
    if status is None:
        return {}
    branch = _git_output("rev-parse", "--abbrev-ref", "HEAD")
    return {
        "commit": commit,
        "branch": branch or "",
        "dirty": bool(status),
    }


def _sanitized_env(output_root: Path) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if key.casefold() not in {"pythonhome", "pythonpath"}
        and not any(part in key.casefold() for part in _SECRET_PARTS)
    }
    cache_root = output_root / ".worker_cache"
    env.update(
        {
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONPYCACHEPREFIX": str(cache_root / "pycache"),
            "NUMBA_CACHE_DIR": str(cache_root / "numba"),
            "RUN_META_GIT": "0",
            "N_JOBS": "1",
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "NUMEXPR_NUM_THREADS": "1",
        }
    )
    git_identity = _trusted_git_identity()
    if git_identity:
        env[_GIT_IDENTITY_ENV] = json.dumps(git_identity, ensure_ascii=True, sort_keys=True)
    return env


def _option_value(items: list[str], name: str) -> str:
    for index, item in enumerate(items):
        if item == name and index + 1 < len(items):
            return str(items[index + 1])
        if item.startswith(f"{name}="):
            return item.split("=", 1)[1]
    return ""


def _without_options(items: list[str], names: set[str]) -> list[str]:
    out: list[str] = []
    index = 0
    while index < len(items):
        item = items[index]
        matched = next((name for name in names if item == name or item.startswith(f"{name}=")), None)
        if matched is None:
            out.append(item)
            index += 1
            continue
        if item == matched:
            index += 2
        else:
            index += 1
    return out


def _reject_ambiguous_options(items: list[str]) -> None:
    counts: dict[str, int] = {}
    for item in items:
        if not item.startswith("--"):
            continue
        name = item.split("=", 1)[0]
        counts[name] = counts.get(name, 0) + 1
    duplicates = sorted(
        (name for name, count in counts.items() if count > 1 and name != "--override"),
        key=str.casefold,
    )
    if duplicates:
        raise ValueError(f"Codex worker rejects duplicate options: {duplicates}")


def _require_run_output_root(path: Path) -> Path:
    resolved = path.resolve()
    allowed = (ROOT / "output").resolve()
    try:
        relative = resolved.relative_to(allowed)
    except ValueError:
        raise ValueError(f"Codex worker output must be inside {allowed}: {resolved}") from None
    if not relative.parts:
        raise ValueError("Codex worker output must use a dedicated directory below output/")
    return resolved


def _require_module_reference(args: list[str], *, prefixes: tuple[str, ...]) -> str:
    module = _option_value(args, "--module").strip()
    if not module:
        raise ValueError("Codex worker requires an explicit --module import path")
    if not module.startswith(prefixes):
        raise ValueError(f"Codex worker module is outside approved strategy namespaces: {module}")
    return module


def _campaign_db_write_paths(args: list[str]) -> list[Path]:
    if not _option_value(args, "--campaign-id"):
        return []
    raw = _option_value(args, "--campaign-db")
    db_path = Path(raw) if raw else ROOT / "output" / "codex_campaigns" / "campaigns.sqlite3"
    if not db_path.is_absolute():
        db_path = ROOT / db_path
    db_path = db_path.resolve()
    allowed = (ROOT / "output" / "codex_campaigns").resolve()
    try:
        db_path.relative_to(allowed)
    except ValueError:
        raise ValueError(f"campaign DB must be inside {allowed}: {db_path}") from None
    return [
        db_path,
        Path(f"{db_path}-journal"),
        Path(f"{db_path}-shm"),
        Path(f"{db_path}-wal"),
    ]


def _run_worker(*, entrypoint: str, args: list[str], output_root: Path, timeout_sec: int) -> int:
    output_root.mkdir(parents=True, exist_ok=True)
    write_paths = [output_root.resolve(), *_campaign_db_write_paths(args)]
    command = [
        sys.executable,
        "-I",
        str(ROOT / "tools" / "codex_worker_bootstrap.py"),
        "--entrypoint",
        entrypoint,
        "--write-roots-json",
        json.dumps([str(path) for path in write_paths], ensure_ascii=True),
        "--",
        *args,
    ]
    creationflags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        completed = subprocess.run(
            command,
            cwd=str(ROOT),
            env=_sanitized_env(output_root),
            text=True,
            capture_output=True,
            timeout=max(1, int(timeout_sec)),
            check=False,
            creationflags=creationflags,
        )
    except subprocess.TimeoutExpired as exc:
        if exc.stdout:
            print(exc.stdout, end="" if str(exc.stdout).endswith("\n") else "\n")
        if exc.stderr:
            print(exc.stderr, end="" if str(exc.stderr).endswith("\n") else "\n", file=sys.stderr)
        print(f"Codex worker timed out after {max(1, int(timeout_sec))} seconds", file=sys.stderr)
        return 124
    if completed.stdout:
        print(completed.stdout, end="")
    if completed.stderr:
        print(completed.stderr, end="", file=sys.stderr)
    return int(completed.returncode)


def main(argv: Sequence[str] | None = None) -> int:
    args = list(argv) if argv is not None else list(sys.argv[1:])
    if not args or args[0] not in {"backtest", "validate"}:
        print(
            "usage: python tools/codex_strategy.py {backtest|validate} [underlying arguments]",
            file=sys.stderr,
        )
        return 2
    command = args.pop(0)
    _reject_ambiguous_options(args)
    timeout_text = _option_value(args, "--worker-timeout") or "3600"
    args = _without_options(args, {"--worker-timeout"})
    if command == "backtest":
        forbidden = sorted(
            {
                item
                for item in args
                if any(flag.startswith(item.split("=", 1)[0]) for flag in _FORBIDDEN_BACKTEST_FLAGS)
            },
            key=str.casefold,
        )
        if forbidden:
            raise ValueError(f"Codex worker forbids debug safety bypass flags: {forbidden}")
        module = _require_module_reference(args, prefixes=("strategy_library.generated.",))
        from tools.agent_strategy_backtest import default_output_dir

        output_text = _option_value(args, "--output-dir")
        output_root = _require_run_output_root(
            Path(output_text) if output_text else default_output_dir(module),
        )
        args = _without_options(args, {"--output-dir", "--n-jobs"})
        args.extend(["--output-dir", str(output_root), "--n-jobs", "1"])
        return _run_worker(entrypoint="backtest", args=args, output_root=output_root, timeout_sec=int(timeout_text))

    _require_module_reference(args, prefixes=_VALIDATION_MODULE_PREFIXES)
    output_text = _option_value(args, "--output-root")
    if output_text:
        output_root = _require_run_output_root(Path(output_text))
    else:
        from core.run_metadata import create_run_id

        output_root = _require_run_output_root(
            ROOT / "output" / "tools" / "strategy_validation" / f"codex_{create_run_id()}"
        )
        args.extend(["--output-root", str(output_root)])
    return _run_worker(entrypoint="validate", args=args, output_root=output_root, timeout_sec=int(timeout_text))


if __name__ == "__main__":
    raise SystemExit(main())
