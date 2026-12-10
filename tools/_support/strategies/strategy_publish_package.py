"""Build a frozen strategy upload using the server's installation contracts."""

from __future__ import annotations

import configparser
import hashlib
import io
import json
import re
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from core.strategy_catalog import bind_profile_module
from strategies.installation_validation import StrategyInstallationValidationError, validate_strategy_package
from web.library_metadata_contract import read_strategy_description_manifest, resolve_library_strategy_file

MAX_SOURCE_BYTES = 200_000
MAX_PACKAGE_BYTES = 50 * 1024 * 1024
DESCRIPTION_FILE = "strategy_description.json"


class PackageError(ValueError):
    """The local package cannot be installed by the server."""


@dataclass(frozen=True)
class StrategyUpload:
    name: str
    content: bytes
    source_sha256: str
    files: tuple[str, ...]
    warnings: tuple[str, ...]

    def summary(self) -> dict[str, object]:
        return {
            "name": self.name,
            "sha256": hashlib.sha256(self.content).hexdigest(),
            "source_sha256": self.source_sha256,
            "size_bytes": len(self.content),
            "files": list(self.files),
            "warnings": list(self.warnings),
        }


def validate_strategy_name(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name):
        raise PackageError("策略名称必须为 1-80 位字母、数字、下划线或连字符；可用 --name 指定。")
    return name


def _read_file(root: Path, relative: str, *, limit: int = MAX_PACKAGE_BYTES) -> bytes:
    path = root / relative
    try:
        path.resolve().relative_to(root)
        if any(part.is_symlink() for part in (path, *path.parents) if part != root and part.is_relative_to(root)):
            raise PackageError(f"策略包不能包含符号链接: {relative}")
        with path.open("rb") as handle:
            content = handle.read(limit + 1)
    except (OSError, ValueError) as exc:
        if isinstance(exc, PackageError):
            raise
        raise PackageError(f"无法读取包内文件: {relative}") from exc
    if len(content) > limit:
        raise PackageError(f"包内文件超过 {limit} 字节: {relative}")
    return content


def _source_relative(root: Path, config: bytes) -> str:
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    try:
        parser.read_string(config.decode("utf-8-sig"))
    except (UnicodeError, configparser.Error) as exc:
        raise PackageError("config.ini 必须是有效的 UTF-8 INI 文件。") from exc
    module = parser.get("strategy", "module", fallback="").strip()
    if (
        "\\" in module
        or ":" in module
        or module.startswith("/")
        or any(part == ".." or part.endswith((" ", ".")) for part in module.split("/") if part != ".")
    ):
        raise PackageError("策略模块必须使用可移植的包内相对路径，例如 strategy.py 或 src/strategy.py。")
    source = resolve_library_strategy_file(root, module)
    if source is None or source.suffix != ".py":
        raise PackageError("[strategy] module 必须指向目录内的 Python 文件，例如 strategy.py。")
    # Keep the declared spelling so the same relative path works on Linux.
    return PurePosixPath(module).as_posix()


def _zip_files(files: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name in sorted(files, key=str.casefold):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, files[name], compresslevel=9)
    return output.getvalue()


def build_strategy_upload(directory: Path, *, name: str | None = None) -> StrategyUpload:
    root = directory.expanduser().resolve()
    if not root.is_dir():
        raise PackageError("--strategy-dir 必须是包含策略源码、config.ini 和描述文件的目录。")
    strategy_name = validate_strategy_name(name if name is not None else root.name)
    config = _read_file(root, "config.ini")
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    try:
        parser.read_string(config.decode("utf-8-sig"))
    except (UnicodeError, configparser.Error) as exc:
        raise PackageError("config.ini 必须是有效的 UTF-8 INI 文件。") from exc
    module = parser.get("strategy", "module", fallback="").strip()
    description_bytes = _read_file(root, DESCRIPTION_FILE)
    if module.startswith("strategy_library.") and not module.endswith(".py"):
        if root.parent.name != "published" or root.parent.parent.name != "strategy_library":
            raise PackageError("共享模块必须由统一策略库内的发布目录引用")
        canonical = resolve_library_strategy_file(root, module, library=root.parent.parent)
        if canonical is None:
            raise PackageError("发布配置未绑定统一策略库内的 Python 源码")
        source = _read_file(canonical.parent, canonical.name, limit=MAX_SOURCE_BYTES)
        try:
            description = json.loads(description_bytes)
            if description["source"]["file"] != module.replace(".", "/") + ".py":
                raise ValueError("source.file 不匹配")
            description["source"]["file"] = "strategy.py"
        except (KeyError, TypeError, ValueError) as exc:
            raise PackageError("发布描述不能绑定到指定策略源码") from exc
        description_bytes = json.dumps(description, ensure_ascii=False, indent=2).encode("utf-8")
        relative = "strategy.py"
        config = bind_profile_module(config, relative)
    else:
        relative = _source_relative(root, config)
        source = _read_file(root, relative, limit=MAX_SOURCE_BYTES)
    files = {"config.ini": config, relative: source, DESCRIPTION_FILE: description_bytes}
    if sum(map(len, files.values())) > MAX_PACKAGE_BYTES:
        raise PackageError("策略包解压内容不能超过 50 MiB。")
    # Validate the captured bytes and upload those exact bytes, even if an
    # editor saves the original files while validation is running.
    with tempfile.TemporaryDirectory(prefix="jshs-publish-") as temporary:
        snapshot = Path(temporary)
        for relative_path in sorted(files, key=str.casefold):
            target = snapshot / relative_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(files[relative_path])
        source_path = snapshot / relative
        try:
            report = validate_strategy_package(snapshot, source_path)
        except StrategyInstallationValidationError as exc:
            raise PackageError(str(exc)) from exc
        description = read_strategy_description_manifest(snapshot, source_path)
        if description.get("status") != "verified":
            diagnostics = "；".join(str(item) for item in description.get("diagnostics", ()))
            raise PackageError(f"策略描述未通过源码绑定校验: {diagnostics}")
    warnings = tuple(
        str(issue.get("message") or issue.get("code") or "")
        for issue in report.get("issues", ())
        if isinstance(issue, dict) and issue.get("severity") == "warning"
    )
    return StrategyUpload(
        name=strategy_name,
        content=_zip_files(files),
        source_sha256=hashlib.sha256(files[relative]).hexdigest(),
        files=tuple(sorted(files, key=str.casefold)),
        warnings=warnings,
    )
