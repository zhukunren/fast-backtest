"""Inspect, activate, and archive Web strategy-cache generations."""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from web.cache_generation import (
    activate_web_cache_generation,
    inspect_current_web_cache,
    list_web_cache_generations,
    resolve_current_web_cache,
    resolve_web_cache_generation,
)


DEFAULT_LIBRARY_ROOT = Path(__file__).resolve().parents[1] / "strategy_library"
_SAFE_NAME = re.compile(r"[A-Za-z0-9_-]+\Z")


def _strategy_dir(library_root: Path, name: str) -> Path:
    clean_name = str(name or "").strip()
    if not _SAFE_NAME.fullmatch(clean_name):
        raise ValueError(f"invalid strategy name: {name!r}")
    root = Path(library_root).resolve()
    strategy_dir = (root / clean_name).resolve()
    strategy_dir.relative_to(root)
    if strategy_dir.parent != root:
        raise ValueError(f"strategy path escapes library root: {name!r}")
    return strategy_dir


def _strategy_names(library_root: Path, selected: list[str] | None = None) -> list[str]:
    if selected:
        names = {str(item).strip() for item in selected if str(item).strip()}
        return sorted(names, key=str.casefold)
    root = Path(library_root)
    if not root.is_dir():
        return []
    return sorted(
        [
            path.name
            for path in root.iterdir()
            if path.is_dir() and not path.name.startswith((".", "_"))
        ],
        key=str.casefold,
    )


def list_cache_generations(
    library_root: Path,
    names: list[str] | None = None,
) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for name in _strategy_names(library_root, names):
        strategy_dir = _strategy_dir(library_root, name)
        inspection = inspect_current_web_cache(strategy_dir)
        items.append({
            "name": name,
            **inspection,
            "ready_generations": list(list_web_cache_generations(strategy_dir)),
        })
    return {
        "library_root": str(Path(library_root).resolve()),
        "summary": {
            "strategy_count": len(items),
            "valid_current": sum(1 for item in items if item["ok"]),
            "invalid_current": sum(
                1 for item in items if item["has_pointer"] and not item["ok"]
            ),
            "missing_current": sum(1 for item in items if not item["has_pointer"]),
            "size_bytes": sum(int(item["size_bytes"]) for item in items if item["ok"]),
        },
        "items": items,
    }


def inspect_cache_generation(
    library_root: Path,
    name: str,
    generation_id: str | None = None,
) -> dict[str, Any]:
    strategy_dir = _strategy_dir(library_root, name)
    snapshot = (
        resolve_web_cache_generation(strategy_dir, generation_id)
        if generation_id
        else resolve_current_web_cache(strategy_dir)
    )
    return {
        "name": name,
        "generation_id": snapshot.generation_id,
        "cache_dir": str(snapshot.cache_dir),
        "summary": snapshot.manifest.get("summary", {}),
        "artifacts": snapshot.manifest.get("artifacts", []),
    }


def activate_cache_generation(
    library_root: Path,
    name: str,
    generation_id: str,
) -> dict[str, Any]:
    strategy_dir = _strategy_dir(library_root, name)
    snapshot = activate_web_cache_generation(strategy_dir, generation_id)
    verified = resolve_current_web_cache(strategy_dir)
    return {
        "name": name,
        "activated_generation_id": snapshot.generation_id,
        "current_generation_id": verified.generation_id,
        "verified": verified.generation_id == snapshot.generation_id,
    }


def archive_flat_caches(
    library_root: Path,
    names: list[str] | None = None,
    *,
    apply: bool = False,
    archive_id: str | None = None,
) -> list[dict[str, Any]]:
    archive_id = str(archive_id or datetime.now().strftime("%Y%m%d_%H%M%S")).strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", archive_id):
        raise ValueError(f"invalid archive id: {archive_id!r}")
    results: list[dict[str, Any]] = []
    for name in _strategy_names(library_root, names):
        strategy_dir = _strategy_dir(library_root, name)
        source = (strategy_dir / "cache").resolve()
        target = (strategy_dir / "cache_archive" / "schema-v1" / archive_id).resolve()
        source.relative_to(strategy_dir)
        target.relative_to(strategy_dir)
        if source.parent != strategy_dir or target.parent.name != "schema-v1":
            raise ValueError(f"unsafe cache archive path for {name}")
        exists = source.is_dir()
        moved = False
        if exists and apply:
            if target.exists():
                raise FileExistsError(f"cache archive target already exists: {target}")
            target.parent.mkdir(parents=True, exist_ok=True)
            source.replace(target)
            moved = True
        results.append({
            "name": name,
            "source": str(source),
            "target": str(target),
            "exists": exists,
            "moved": moved,
        })
    return results


def _write_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="管理 Web 策略库 schema-v2 cache generations")
    parser.add_argument(
        "--library-root",
        type=Path,
        default=DEFAULT_LIBRARY_ROOT,
        help="策略库根目录。",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="列出 current 与 READY generations。")
    list_parser.add_argument("--name", dest="names", action="append")

    inspect_parser = subparsers.add_parser("inspect", help="校验 current 或指定 generation。")
    inspect_parser.add_argument("name")
    inspect_parser.add_argument("--generation")

    activate_parser = subparsers.add_parser("activate", help="原子激活已验证 generation。")
    activate_parser.add_argument("name")
    activate_parser.add_argument("generation_id")

    archive_parser = subparsers.add_parser("archive-flat", help="归档旧平面 cache/ 目录。")
    archive_parser.add_argument("--name", dest="names", action="append")
    archive_parser.add_argument("--archive-id")
    archive_parser.add_argument("--apply", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            _write_json(list_cache_generations(args.library_root, args.names))
        elif args.command == "inspect":
            _write_json(inspect_cache_generation(args.library_root, args.name, args.generation))
        elif args.command == "activate":
            _write_json(
                activate_cache_generation(
                    args.library_root,
                    args.name,
                    args.generation_id,
                )
            )
        else:
            _write_json(
                {
                    "dry_run": not args.apply,
                    "items": archive_flat_caches(
                        args.library_root,
                        args.names,
                        apply=args.apply,
                        archive_id=args.archive_id,
                    ),
                }
            )
    except Exception as exc:
        _write_json({"ok": False, "error": str(exc)})
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
