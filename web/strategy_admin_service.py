"""Safe strategy installation and recoverable deletion for the Web library."""
from __future__ import annotations

import re
import shutil
import tempfile
import tokenize
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import uuid4

from strategies.code_security import validate_strategy_code_security
from strategies.static_check import check_strategy_source
from web.library_metadata import (
    LIBRARY_ROOT,
    _WEB_BACKTEST_END,
    _WEB_BACKTEST_START,
    _is_local_strategy_module,
    _parse_strategy_config,
    _resolve_library_strategy_file,
)
from web.log_service import log_event
from web.maintenance_common import MaintenanceRequestError
from web.strategy_source_policy import find_strategy_dependency_issues


_WEB_ROOT = Path(__file__).resolve().parent
_ADMIN_DATA_ROOT = _WEB_ROOT / "data" / "admin"
_DELETED_ROOT = _ADMIN_DATA_ROOT / "deleted_strategies"
_UPLOAD_TEMP_ROOT = _ADMIN_DATA_ROOT / "uploads"
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_MAX_SOURCE_BYTES = 2 * 1024 * 1024
_MAX_ZIP_TOTAL_BYTES = 50 * 1024 * 1024
_MAX_ZIP_FILES = 400


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _normalize_strategy_name(value: Any, *, fallback: str = "uploaded_strategy") -> str:
    text = str(value or "").strip() or fallback
    text = re.sub(r"[^A-Za-z0-9_-]+", "_", text.replace("\\", "_").replace("/", "_"))
    text = text.strip("_-")[:80] or fallback
    if not _SAFE_NAME.fullmatch(text):
        raise MaintenanceRequestError("策略名称只能包含字母、数字、下划线和连字符")
    return text


def _checked_strategy_path(name: str) -> Path:
    if not _SAFE_NAME.fullmatch(name):
        raise MaintenanceRequestError("策略名称无效")
    try:
        base = LIBRARY_ROOT.resolve()
        target = (LIBRARY_ROOT / name).resolve()
        target.relative_to(base)
    except (OSError, RuntimeError, ValueError) as exc:
        raise MaintenanceRequestError("策略目录越界") from exc
    return target


def _normalize_date(value: Any, *, fallback: str) -> str:
    text = str(value or "").strip()
    if not text:
        return fallback
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y%m%d")
        except ValueError:
            continue
    raise MaintenanceRequestError("日期格式必须为 YYYYMMDD 或 YYYY-MM-DD")


def _comment_text(value: Any, fallback: str) -> str:
    text = str(value or "").replace("\r", " ").replace("\n", " ").strip()
    return text or fallback


def _default_strategy_config(
    *,
    title: str,
    summary: str,
    module: str,
    start_time: str,
    end_time: str,
) -> str:
    return "\n".join([
        f"# 策略: {_comment_text(title, '上传策略')}",
        f"# 说明: {_comment_text(summary, '本地开发上传')}",
        "",
        "[strategy]",
        f"module = {module}",
        "",
        "[backtest]",
        f"start_time = {start_time}",
        f"end_time = {end_time}",
        "offset_days = 250",
        "universe_prefixes = 300,301,688",
        "exclude_bj = 1",
        "exclude_st = 1",
        "",
        "[portfolio]",
        "engine = slot_broker",
        "",
        "[transaction_cost]",
        "enable = 1",
        "",
    ])


def _read_python_source(path: Path) -> str:
    try:
        with tokenize.open(path) as handle:
            return handle.read()
    except (OSError, UnicodeError, tokenize.TokenError) as exc:
        raise MaintenanceRequestError(f"策略源码读取失败：{exc}") from exc


def _validate_python_file(path: Path, *, require_strategy_contract: bool) -> dict[str, Any]:
    source = _read_python_source(path)
    try:
        compile(source, str(path), "exec")
        validate_strategy_code_security(source, source=str(path))
    except (SyntaxError, ValueError) as exc:
        raise MaintenanceRequestError(f"策略源码校验失败：{exc}") from exc
    dependency_issues = find_strategy_dependency_issues(source)
    if dependency_issues:
        raise MaintenanceRequestError(
            "策略必须自包含，指标与信号计算不得依赖外部策略逻辑："
            + "；".join(dependency_issues[:5])
        )
    if not require_strategy_contract:
        return {"ok": True, "issues": []}
    report = check_strategy_source(source, path=str(path))
    if not report.get("ok"):
        errors = [
            str(issue.get("message") or issue.get("code") or "unknown error")
            for issue in report.get("issues", [])
            if isinstance(issue, dict) and issue.get("severity") == "error"
        ]
        raise MaintenanceRequestError("策略合同校验失败：" + "；".join(errors[:5]))
    return report


def _validate_strategy_payload(directory: Path) -> tuple[str, Path, dict[str, Any]]:
    cfg_path = directory / "config.ini"
    if not cfg_path.is_file():
        raise MaintenanceRequestError("上传内容缺少 config.ini")
    strat_cfg = _parse_strategy_config(cfg_path)
    module = str(strat_cfg.get("strategy.module") or "").strip()
    if not module:
        raise MaintenanceRequestError("config.ini 缺少 [strategy] module")
    if not _is_local_strategy_module(module):
        raise MaintenanceRequestError("上传策略只能引用包内本地 Python 文件")
    source_path = _resolve_library_strategy_file(directory, module)
    if source_path is None:
        raise MaintenanceRequestError("config.ini 指向的策略源码不存在")
    python_files = sorted(
        (path for path in directory.rglob("*.py") if path.is_file()),
        key=lambda path: str(path.relative_to(directory)).casefold(),
    )
    auxiliary_files = [path for path in python_files if path.resolve() != source_path.resolve()]
    if auxiliary_files:
        names = "、".join(str(path.relative_to(directory)) for path in auxiliary_files[:5])
        raise MaintenanceRequestError(f"每个策略只能包含一个自包含的 Python 模块：{names}")
    for path in python_files:
        _validate_python_file(path, require_strategy_contract=False)
    report = _validate_python_file(source_path, require_strategy_contract=True)
    return module, source_path, report


def _file_summary(directory: Path) -> dict[str, int]:
    files = sorted(
        (path for path in directory.rglob("*") if path.is_file()),
        key=lambda path: str(path.relative_to(directory)).casefold(),
    )
    return {
        "file_count": len(files),
        "size_bytes": sum(path.stat().st_size for path in files),
    }


def _archive_strategy(target: Path, *, reason: str) -> tuple[str, Path]:
    _DELETED_ROOT.mkdir(parents=True, exist_ok=True)
    archive_id = f"{datetime.now():%Y%m%d_%H%M%S}_{uuid4().hex[:10]}_{target.name}"
    archive_path = _DELETED_ROOT / archive_id
    target.rename(archive_path)
    log_event(
        "WARNING",
        "admin_strategy",
        "Strategy archived",
        name=target.name,
        archive_id=archive_id,
        reason=reason,
    )
    return archive_id, archive_path


def _install_materialized_strategy(
    *,
    name: str,
    materialized_dir: Path,
    overwrite: bool,
) -> dict[str, Any]:
    target = _checked_strategy_path(name)
    if target.exists() and not overwrite:
        raise MaintenanceRequestError("策略已存在，启用覆盖后再上传", status_code=409)
    module, source_path, report = _validate_strategy_payload(materialized_dir)
    source_relative = str(source_path.relative_to(materialized_dir)).replace("\\", "/")
    archive_id = ""
    archive_path: Path | None = None
    if target.exists():
        archive_id, archive_path = _archive_strategy(target, reason="overwrite")
    try:
        materialized_dir.rename(target)
    except Exception:
        if archive_path is not None and archive_path.exists() and not target.exists():
            archive_path.rename(target)
        raise
    summary = _file_summary(target)
    warnings = [
        str(issue.get("message") or issue.get("code") or "")
        for issue in report.get("issues", [])
        if isinstance(issue, dict) and issue.get("severity") == "warning"
    ]
    log_event(
        "INFO",
        "admin_strategy",
        "Strategy installed",
        name=name,
        module=module,
        overwrite=bool(archive_id),
        file_count=summary["file_count"],
        size_bytes=summary["size_bytes"],
        warning_count=len(warnings),
    )
    return {
        "name": name,
        "module": module,
        "source_file": source_relative,
        "file_count": summary["file_count"],
        "size_bytes": summary["size_bytes"],
        "overwritten": bool(archive_id),
        "archive_id": archive_id,
        "warnings": warnings,
    }


def _write_single_python_upload(upload: Any, target_dir: Path, form: Any) -> None:
    data = upload.read(_MAX_SOURCE_BYTES + 1)
    if len(data) > _MAX_SOURCE_BYTES:
        raise MaintenanceRequestError("单个策略源码不能超过 2MB")
    try:
        source = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise MaintenanceRequestError("策略源码必须使用 UTF-8 编码") from exc
    start_time = _normalize_date(form.get("start_time"), fallback=_WEB_BACKTEST_START)
    end_time = _normalize_date(form.get("end_time"), fallback=_WEB_BACKTEST_END)
    if start_time > end_time:
        raise MaintenanceRequestError("回测起始日期不能晚于截止日期")
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / "strategy.py").write_text(source, encoding="utf-8")
    (target_dir / "config.ini").write_text(_default_strategy_config(
        title=str(form.get("title") or form.get("strategy_name") or ""),
        summary=str(form.get("summary") or ""),
        module="strategy.py",
        start_time=start_time,
        end_time=end_time,
    ), encoding="utf-8")


def _safe_zip_parts(filename: str) -> tuple[str, ...] | None:
    normalized = str(filename or "").replace("\\", "/")
    if not normalized or normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise MaintenanceRequestError("zip 包含非法路径")
    parts = tuple(part for part in PurePosixPath(normalized).parts if part not in {"", "."})
    if not parts:
        return None
    if any(part == ".." or ":" in part or part.endswith((" ", ".")) for part in parts):
        raise MaintenanceRequestError("zip 包含非法路径")
    if parts[0] == "__MACOSX":
        return None
    return parts


def _extract_zip_upload(upload: Any, target_dir: Path) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    try:
        archive = zipfile.ZipFile(upload.stream)
    except zipfile.BadZipFile as exc:
        raise MaintenanceRequestError("zip 包无法读取") from exc
    destinations: set[str] = set()
    with archive:
        infos = [info for info in archive.infolist() if not info.is_dir()]
        if len(infos) > _MAX_ZIP_FILES:
            raise MaintenanceRequestError("zip 文件数量过多")
        if sum(int(info.file_size or 0) for info in infos) > _MAX_ZIP_TOTAL_BYTES:
            raise MaintenanceRequestError("zip 解压内容不能超过 50MB")
        for info in infos:
            if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                raise MaintenanceRequestError("zip 不能包含符号链接")
            parts = _safe_zip_parts(info.filename)
            if parts is None:
                continue
            destination = target_dir.joinpath(*parts)
            destination_key = str(destination.relative_to(target_dir)).casefold()
            if destination_key in destinations:
                raise MaintenanceRequestError("zip 包含重复文件路径")
            destinations.add(destination_key)
            try:
                destination.resolve().relative_to(target_dir.resolve())
            except (OSError, RuntimeError, ValueError) as exc:
                raise MaintenanceRequestError("zip 解压路径越界") from exc
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, destination.open("wb") as output:
                shutil.copyfileobj(source, output)


def _select_zip_payload_root(extract_dir: Path) -> Path:
    children = sorted(extract_dir.iterdir(), key=lambda path: path.name.casefold())
    files = [path for path in children if path.is_file()]
    directories = [path for path in children if path.is_dir()]
    if not (extract_dir / "config.ini").is_file() and len(directories) == 1 and not files:
        return directories[0]
    return extract_dir


def _materialize_zip_payload(source_root: Path, target_dir: Path, form: Any) -> None:
    shutil.copytree(source_root, target_dir)
    cfg_path = target_dir / "config.ini"
    if cfg_path.is_file():
        return
    python_files = sorted(
        (path for path in target_dir.glob("*.py") if path.name != "__init__.py"),
        key=lambda path: path.name.casefold(),
    )
    if len(python_files) != 1:
        raise MaintenanceRequestError("zip 缺少 config.ini，且根目录不是单个策略 .py 文件")
    start_time = _normalize_date(form.get("start_time"), fallback=_WEB_BACKTEST_START)
    end_time = _normalize_date(form.get("end_time"), fallback=_WEB_BACKTEST_END)
    if start_time > end_time:
        raise MaintenanceRequestError("回测起始日期不能晚于截止日期")
    cfg_path.write_text(_default_strategy_config(
        title=str(form.get("title") or form.get("strategy_name") or python_files[0].stem),
        summary=str(form.get("summary") or ""),
        module=python_files[0].name,
        start_time=start_time,
        end_time=end_time,
    ), encoding="utf-8")


def install_uploaded_strategy(upload: Any, form: Any) -> dict[str, Any]:
    if upload is None or not getattr(upload, "filename", ""):
        raise MaintenanceRequestError("请选择策略文件")
    filename = Path(str(upload.filename)).name
    suffix = Path(filename).suffix.lower()
    name = _normalize_strategy_name(form.get("strategy_name"), fallback=Path(filename).stem)
    overwrite = _as_bool(form.get("overwrite"))
    LIBRARY_ROOT.mkdir(parents=True, exist_ok=True)
    _UPLOAD_TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="strategy-", dir=str(_UPLOAD_TEMP_ROOT)) as tmp_name:
        temp_root = Path(tmp_name)
        materialized = temp_root / "materialized"
        if suffix == ".py":
            _write_single_python_upload(upload, materialized, form)
        elif suffix == ".zip":
            extract_dir = temp_root / "extract"
            _extract_zip_upload(upload, extract_dir)
            _materialize_zip_payload(_select_zip_payload_root(extract_dir), materialized, form)
        else:
            raise MaintenanceRequestError("仅支持上传 .py 或 .zip")
        return _install_materialized_strategy(
            name=name,
            materialized_dir=materialized,
            overwrite=overwrite,
        )


def delete_strategy(name: str) -> dict[str, Any]:
    strategy_name = _normalize_strategy_name(name)
    target = _checked_strategy_path(strategy_name)
    if not target.is_dir():
        raise MaintenanceRequestError("策略不存在", status_code=404)
    archive_id, _ = _archive_strategy(target, reason="delete")
    return {
        "name": strategy_name,
        "deleted": True,
        "recoverable": True,
        "archive_id": archive_id,
    }


__all__ = ["delete_strategy", "install_uploaded_strategy"]
