from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

WEB_ROOT = Path(__file__).resolve().parents[1]
LIBRARY_ROOT = WEB_ROOT / "strategy_library"

_DROP_CONFIG_SECTIONS = {"ai", "factors"}
_DROP_RUN_KEYS = {"engine", "v2_runner_mode", "v2_rule_module"}
_DROP_TOP_LEVEL_KEYS = {"ai", "factors"}


@dataclass(slots=True)
class StripResult:
    path: Path
    changed: bool


def _strip_mapping(payload: dict[str, Any]) -> bool:
    changed = False

    for key in tuple(_DROP_TOP_LEVEL_KEYS):
        if key in payload:
            payload.pop(key, None)
            changed = True

    config = payload.get("config")
    if isinstance(config, dict):
        for section in tuple(_DROP_CONFIG_SECTIONS):
            if section in config:
                config.pop(section, None)
                changed = True
        run = config.get("run")
        if isinstance(run, dict):
            for key in tuple(_DROP_RUN_KEYS):
                if key in run:
                    run.pop(key, None)
                    changed = True

    run = payload.get("run")
    if isinstance(run, dict):
        for key in tuple(_DROP_RUN_KEYS):
            if key in run:
                run.pop(key, None)
                changed = True

    return changed


def _strip_json_file(path: Path, *, dry_run: bool) -> StripResult:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return StripResult(path=path, changed=False)
    if not isinstance(payload, dict):
        return StripResult(path=path, changed=False)

    changed = _strip_mapping(payload)
    if changed and not dry_run:
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return StripResult(path=path, changed=changed)


def _iter_metadata_json_files(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    files: list[Path] = []
    for path in sorted(root.rglob("*.json"), key=lambda p: str(p).casefold()):
        if path.name != "meta.json" and path.parent.name != "run_meta":
            continue
        files.append(path)
    return files


def strip_legacy_library_metadata(
    *,
    root: Path = LIBRARY_ROOT,
    dry_run: bool = True,
) -> list[StripResult]:
    return [
        result
        for path in _iter_metadata_json_files(root)
        for result in [_strip_json_file(path, dry_run=dry_run)]
        if result.changed
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="移除 Web 策略库历史缓存中的废弃 AI/V2/factor 配置快照字段。")
    parser.add_argument("--apply", action="store_true", help="实际写回 JSON；默认仅 dry-run。")
    parser.add_argument("--root", default=str(LIBRARY_ROOT), help="策略库根目录。")
    args = parser.parse_args(argv)

    root = Path(args.root)
    results = strip_legacy_library_metadata(root=root, dry_run=not args.apply)
    action = "UPDATED" if args.apply else "DRY-RUN"
    for item in results:
        print(f"[{action}] {item.path}")
    print(f"{action.lower()} count={len(results)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
