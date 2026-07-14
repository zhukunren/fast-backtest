from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _is_within(path: Path, roots: tuple[Path, ...]) -> bool:
    for root in roots:
        try:
            path.relative_to(root)
        except ValueError:
            continue
        return True
    return False


def install_worker_audit_policy(write_roots: tuple[Path, ...]) -> None:
    roots = tuple(path.resolve() for path in write_roots)
    # Generated source cannot import ctypes (static gate). Runtime libraries such
    # as NumPy legitimately load Windows DLLs through ctypes during import.
    denied_prefixes = ("socket.", "subprocess.")
    denied_events = {
        "os.system",
        "os.spawn",
        "os.posix_spawn",
        "webbrowser.open",
    }
    single_path_write_events = {
        "os.chmod",
        "os.mkdir",
        "os.remove",
        "os.rmdir",
        "os.truncate",
        "os.unlink",
    }
    two_path_write_events = {"os.link", "os.rename", "os.replace", "os.symlink"}

    def _require_write_path_allowed(raw_path: object) -> None:
        if not isinstance(raw_path, (str, bytes, os.PathLike)):
            return
        path = Path(os.fsdecode(raw_path)).expanduser()
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path.absolute()
        if not _is_within(resolved, roots):
            raise PermissionError(f"Codex worker write denied outside run roots: {resolved}")

    def _audit(event: str, args: tuple[object, ...]) -> None:
        if event in denied_events or event.startswith(denied_prefixes):
            raise PermissionError(f"Codex worker capability denied: {event}")
        if event in single_path_write_events and args:
            _require_write_path_allowed(args[0])
            return
        if event in two_path_write_events:
            for raw_path in args[:2]:
                _require_write_path_allowed(raw_path)
            return
        if event != "open" or not args:
            return
        raw_path = args[0]
        if not isinstance(raw_path, (str, bytes, os.PathLike)):
            return
        mode = str(args[1] if len(args) > 1 else "r")
        flags = int(args[2]) if len(args) > 2 and isinstance(args[2], int) else 0
        writing = any(token in mode for token in ("w", "a", "x", "+")) or bool(
            flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
        )
        if not writing:
            return
        _require_write_path_allowed(raw_path)

    sys.addaudithook(_audit)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--entrypoint", choices=("backtest", "validate"), required=True)
    parser.add_argument("--write-roots-json", required=True)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    parsed = parser.parse_args(argv)
    worker_args = list(parsed.args)
    if worker_args[:1] == ["--"]:
        worker_args.pop(0)
    roots_payload = json.loads(parsed.write_roots_json)
    roots = tuple(Path(item) for item in roots_payload)
    install_worker_audit_policy((*roots, Path(tempfile.gettempdir())))
    sys.dont_write_bytecode = True
    if parsed.entrypoint == "backtest":
        from tools.agent_strategy_backtest import main as entrypoint

        return int(entrypoint(worker_args))
    from tools import validate_strategy

    sys.argv = [str(Path(validate_strategy.__file__).resolve()), *worker_args]
    return int(validate_strategy.main())


if __name__ == "__main__":
    raise SystemExit(main())
