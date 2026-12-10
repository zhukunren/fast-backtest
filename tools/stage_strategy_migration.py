"""Stage portable published strategies and their original bindings for offline verification."""

from __future__ import annotations

import argparse
import configparser
import hashlib
import io
import json
import sys
import tempfile
import zipfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.research_identity import stable_hash
from core.strategy_catalog import bind_profile_module, publication_directories
from tools._support.strategies.strategy_publish_package import (
    DESCRIPTION_FILE,
    PackageError,
    _read_file,
    build_strategy_upload,
)

_GENERATED_PREFIX = "strategy_library.generated."
_PORTABLE_FILES = ("config.ini", "strategy.py", DESCRIPTION_FILE)


def _module_from_config(config: bytes) -> str:
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    try:
        parser.read_string(config.decode("utf-8-sig"))
    except (UnicodeError, configparser.Error) as exc:
        raise PackageError("发布配置须为有效的 UTF-8 INI 文件") from exc
    return parser.get("strategy", "module", fallback="").strip()


def _stage_profile(profile: Path, module: str, config: bytes, stage: Path) -> dict[str, Any]:
    description_bytes = _read_file(profile, DESCRIPTION_FILE)
    upload = build_strategy_upload(profile)
    with zipfile.ZipFile(io.BytesIO(upload.content)) as archive:
        portable_files = {name: archive.read(name) for name in _PORTABLE_FILES}
    try:
        description = json.loads(description_bytes)
        original_source = description["source"]["file"]
        source_hash = description["source"]["sha256"]
        description["source"]["file"] = "strategy.py"
        current_description = json.loads(portable_files[DESCRIPTION_FILE])
    except (KeyError, TypeError, ValueError) as exc:
        raise PackageError("发布描述在生成便携包时发生变化") from exc
    if (
        portable_files["config.ini"] != bind_profile_module(config, "strategy.py")
        or current_description != description
        or original_source != module.replace(".", "/") + ".py"
        or source_hash != upload.source_sha256
    ):
        raise PackageError("发布配置、描述或源码身份在生成便携包时发生变化")

    portable_dir = Path("strategy_library/published") / upload.name
    rollback_dir = Path("rollback") / upload.name
    rollback_files = {"config.ini": config, DESCRIPTION_FILE: description_bytes}
    for directory, files in ((portable_dir, portable_files), (rollback_dir, rollback_files)):
        target = stage / directory
        target.mkdir(parents=True)
        for filename in sorted(files, key=str.casefold):
            (target / filename).write_bytes(files[filename])
    return {
        "profile": upload.name,
        "original_module": module,
        "original_source": original_source,
        "source_sha256": upload.source_sha256,
        "portable_profile": portable_dir.as_posix(),
        "portable_archive_sha256": hashlib.sha256(upload.content).hexdigest(),
        "warnings": list(upload.warnings),
        "rollback_bindings": rollback_dir.as_posix(),
        "rollback_source": (portable_dir / "strategy.py").as_posix(),
        "file_sha256": {
            (directory / name).as_posix(): hashlib.sha256(files[name]).hexdigest()
            for directory, files in ((portable_dir, portable_files), (rollback_dir, rollback_files))
            for name in sorted(files, key=str.casefold)
        },
    }


def _publish_batch(stage: Path, destination: Path) -> None:
    try:
        if not destination.exists():
            stage.rename(destination)
            return
    except OSError:
        if not destination.is_dir():
            raise

    if not destination.is_dir() or destination.resolve() != destination:
        raise FileExistsError(f"迁移批次路径已被占用: {destination}")
    expected = {path.relative_to(stage) for path in stage.rglob("*") if path.is_file()}
    existing = {path.relative_to(destination) for path in destination.rglob("*") if path.is_file()}
    if expected != existing or any(
        (destination / name).resolve() != destination / name
        or (destination / name).read_bytes() != (stage / name).read_bytes()
        for name in sorted(expected, key=lambda path: path.as_posix().casefold())
    ):
        raise FileExistsError(f"已存在的迁移批次内容不同: {destination}")


def stage_published_strategies(
    library: Path, output_root: Path, *, profile_names: Iterable[str] = ()
) -> tuple[Path, dict[str, Any]]:
    """Materialize only source-bound profiles that pass the existing installation checks."""
    library = library.resolve()
    catalog_root = library / "published"
    directories = publication_directories(catalog_root)
    if not directories:
        raise ValueError(f"未找到发布配置: {catalog_root}")
    selected = set(profile_names)
    unknown = selected - {profile.name for profile in directories}
    if unknown:
        raise ValueError(f"找不到发布配置: {', '.join(sorted(unknown, key=str.casefold))}")
    output_root = output_root.resolve()
    if output_root.is_relative_to(library):
        raise ValueError("迁移批次须输出到策略库之外")
    output_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".strategy-migration-", dir=output_root) as temporary:
        stage = Path(temporary) / "batch"
        stage.mkdir()
        ready, rejected = [], []
        for profile in directories:
            if selected and profile.name not in selected:
                continue
            try:
                config = _read_file(profile, "config.ini")
                module = _module_from_config(config)
                if module.startswith(_GENERATED_PREFIX):
                    ready.append(_stage_profile(profile, module, config, stage))
                elif selected:
                    raise PackageError("此发布配置未绑定 generated 策略模块")
            except PackageError as exc:
                rejected.append({"profile": profile.name, "reason": str(exc)})
        manifest = {"schema_version": 1, "scope": "portable_profile_overlay", "ready": ready, "rejected": rejected}
        batch_id = stable_hash(manifest)
        manifest["batch_id"] = batch_id
        (stage / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        destination = output_root / f"strategy-batch-{batch_id[:16]}"
        _publish_batch(stage, destination)
        return destination, manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, default=ROOT / "strategy_library")
    parser.add_argument("--outdir", type=Path, default=ROOT / "output/tools/strategy_migration")
    parser.add_argument("--profile", action="append", default=[], help="发布配置名称，可重复指定以选择一批策略。")
    args = parser.parse_args(argv)
    try:
        output, manifest = stage_published_strategies(args.library, args.outdir, profile_names=args.profile)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"可预备 {len(manifest['ready'])} 项，受阻 {len(manifest['rejected'])} 项。")
    print(f"迁移清单位于 {output / 'manifest.json'}")
    return 1 if manifest["rejected"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
