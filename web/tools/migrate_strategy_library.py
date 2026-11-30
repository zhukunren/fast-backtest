"""Relocate local strategy packages and historical outputs after upgrading a deployment."""

from __future__ import annotations

import argparse
import configparser
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from core.strategy_catalog import bind_profile_module, matching_source, resolve_profile_source


def _binding(owner: Path, target: Path, library: Path) -> tuple[bytes, Path | None, bytes] | None:
    """Preflight a local-only installation that may already have a shared source."""
    path = owner / "config.ini"
    if not path.is_file():
        return None
    config = path.read_bytes()
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read_string(config.decode("utf-8-sig"))
    module = parser.get("strategy", "module")
    if module.startswith("strategy_library.") and not module.endswith(".py"):
        shared = resolve_profile_source(target, module, library=library)
        if shared is None:
            raise ValueError(f"缺少共享源码: {module}")
    else:
        local = resolve_profile_source(owner, module)
        if local is None:
            raise ValueError(f"无法绑定原策略源码: {path}")
        shared = matching_source(library, owner.name, local.read_bytes())
        if shared is None:
            return None
    relative = shared.relative_to(library.parent)
    description = json.loads((owner / "strategy_description.json").read_bytes())
    original = description["source"]["file"]
    digest = hashlib.sha256(shared.read_bytes()).hexdigest()
    if description["source"]["sha256"] != digest:
        raise ValueError(f"原策略描述与共享源码的哈希不符: {owner}")
    if original == relative.as_posix():
        return None
    duplicate = owner / original
    if (
        Path(original).is_absolute()
        or duplicate.resolve() != duplicate
        or not duplicate.is_relative_to(owner)
        or duplicate.suffix != ".py"
    ):
        raise ValueError(f"原策略描述的文件路径无效: {owner}")
    if duplicate.exists() and hashlib.sha256(duplicate.read_bytes()).hexdigest() != digest:
        raise ValueError(f"原策略文件与共享源码不同: {duplicate}")
    if not module.startswith("strategy_library.") and resolve_profile_source(owner, module) != duplicate:
        raise ValueError(f"原策略描述绑定了不同文件: {owner}")
    description["source"]["file"] = relative.as_posix()
    return (
        bind_profile_module(config, ".".join(relative.with_suffix("").parts)),
        duplicate if duplicate.is_file() else None,
        (json.dumps(description, ensure_ascii=False, indent=2) + "\n").encode(),
    )


def _write_atomic(path: Path, data: bytes) -> None:
    with NamedTemporaryFile(dir=path.parent, prefix=".migration-", delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(data)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def migrate_library(root: Path, *, apply: bool = False) -> int:
    root = root.resolve()
    legacy = root / "web" / "strategy_library"
    published = root / "strategy_library" / "published"
    if not legacy.exists():
        return 0
    if legacy.resolve() != legacy or published.resolve() != published:
        raise ValueError("策略库根目录不能为链接")
    moves = []
    bindings = {}
    old_owners = sorted(legacy.iterdir(), key=lambda path: path.name.casefold())
    for owner in old_owners:
        if not owner.is_dir() or any(p.resolve() != p for p in (owner, *owner.rglob("*"))):
            raise ValueError(f"旧库包含异常路径，请先核对: {owner}")
        target = published / owner.name
        if target.resolve() != target:
            raise ValueError(f"迁移目标不能为链接: {target}")
        if not target.exists():
            # A directory with historical outputs only stays unpublished.
            binding = _binding(owner, target, published.parent)
            if binding is not None:
                bindings[owner] = binding
            moves.append((owner, target))
            continue
        if not target.is_dir():
            raise ValueError(f"无效的迁移目标: {target}")
        for child in sorted(owner.iterdir(), key=lambda path: path.name.casefold()):
            destination = target / child.name
            if (
                child.name in {"config.ini", "strategy.py", "strategy_description.json"}
                or destination.exists()
                or destination.is_symlink()
            ):
                raise ValueError(f"需要手工核对同名文件或目录，未覆盖: {child}")
            moves.append((child, destination))
    if apply:
        published.mkdir(parents=True, exist_ok=True)
        for old, new in moves:
            if new.exists() or new.is_symlink():
                raise FileExistsError(new)
            if old.resolve() != old or new.resolve() != new:
                raise ValueError(f"预检后目录发生变化: {old}")
            if old in bindings:
                if _binding(old, new, published.parent) != bindings[old]:
                    raise ValueError(f"预检后策略发生变化: {old}")
                config, duplicate, description = bindings[old]
                # Keep the old description until the redundant source is gone: on
                # retry it still identifies the file, including nested package paths.
                _write_atomic(old / "config.ini", config)
                if duplicate is not None:
                    duplicate.unlink()
                _write_atomic(old / "strategy_description.json", description)
            old.rename(new)
        for owner in old_owners:
            if owner.exists():
                owner.rmdir()
        legacy.rmdir()
    return len(moves)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="在 Web 服务停止后执行已预检的迁移。")
    args = parser.parse_args()
    count = migrate_library(Path(__file__).resolve().parents[2], apply=args.apply)
    print(f"{'已移动' if args.apply else '待移动'} {count} 个策略包或产物目录/文件")


if __name__ == "__main__":
    main()
