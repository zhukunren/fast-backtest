"""Administrative actions for the local Web strategy library."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tokenize
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import uuid4

from web.library_metadata import (
    LIBRARY_ROOT,
    _WEB_BACKTEST_END,
    _WEB_BACKTEST_START,
    _is_local_strategy_module,
    _parse_strategy_config,
    _resolve_library_strategy_file,
)
from web.log_service import log_event
from web.progress_state import ProgressState

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_SAFE_CODE = re.compile(r"^[A-Za-z0-9_.-]{1,24}$")
_MAX_SOURCE_BYTES = 2 * 1024 * 1024
_MAX_ZIP_TOTAL_BYTES = 50 * 1024 * 1024
_MAX_ZIP_FILES = 400
_MARKET_PROGRESS = ProgressState(
    current_key="current",
    include_error=True,
    include_task_metadata=True,
)


class AdminRequestError(ValueError):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class _MarketTask:
    kind: str
    label: str
    command: list[str]


def _as_bool(value: Any, *, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _normalize_strategy_name(value: Any, *, fallback: str = "uploaded_strategy") -> str:
    text = str(value or "").strip()
    if not text:
        text = fallback
    text = text.replace("\\", "_").replace("/", "_")
    text = re.sub(r"[^A-Za-z0-9_-]+", "_", text).strip("_-")
    if not text:
        text = fallback
    text = text[:80]
    if not _SAFE_NAME.fullmatch(text):
        raise AdminRequestError("策略名称只能包含字母、数字、下划线和连字符")
    return text


def _checked_strategy_path(name: str) -> Path:
    if not _SAFE_NAME.fullmatch(name):
        raise AdminRequestError("策略名称无效")
    try:
        base = LIBRARY_ROOT.resolve()
        target = (LIBRARY_ROOT / name).resolve()
        target.relative_to(base)
    except (OSError, RuntimeError, ValueError) as exc:
        raise AdminRequestError("策略目录越界") from exc
    return target


def _normalize_date(value: Any, *, fallback: str = "") -> str:
    text = str(value or "").strip()
    if not text:
        return fallback
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return text.replace("-", "")
    if re.fullmatch(r"\d{8}", text):
        return text
    raise AdminRequestError("日期格式必须为 YYYYMMDD 或 YYYY-MM-DD")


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
        f"# 说明: {_comment_text(summary, '管理页上传')}",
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


def _compile_strategy_source(path: Path) -> None:
    try:
        with tokenize.open(path) as handle:
            source = handle.read()
        compile(source, str(path), "exec")
    except SyntaxError as exc:
        detail = f"{exc.msg} at line {exc.lineno}" if exc.lineno else exc.msg
        raise AdminRequestError(f"策略源码语法错误：{detail}") from exc
    except (OSError, UnicodeError, tokenize.TokenError) as exc:
        raise AdminRequestError(f"策略源码读取失败：{exc}") from exc


def _validate_strategy_payload(directory: Path) -> tuple[str, Path]:
    cfg_path = directory / "config.ini"
    if not cfg_path.is_file():
        raise AdminRequestError("上传内容缺少 config.ini")
    strat_cfg = _parse_strategy_config(cfg_path)
    module = str(strat_cfg.get("strategy.module") or "").strip()
    if not module:
        raise AdminRequestError("config.ini 缺少 [strategy] module")
    if not _is_local_strategy_module(module):
        raise AdminRequestError("管理页上传只接受目录内的本地策略源码")
    source_path = _resolve_library_strategy_file(directory, module)
    if source_path is None:
        raise AdminRequestError("config.ini 指向的策略源码不存在")
    _compile_strategy_source(source_path)
    return module, source_path


def _file_summary(directory: Path) -> dict[str, int]:
    files = [path for path in directory.rglob("*") if path.is_file()]
    size = 0
    for path in files:
        try:
            size += path.stat().st_size
        except OSError:
            pass
    return {"file_count": len(files), "size_bytes": size}


def _install_materialized_strategy(
    *,
    name: str,
    materialized_dir: Path,
    overwrite: bool,
) -> dict[str, Any]:
    target = _checked_strategy_path(name)
    if target.exists() and not overwrite:
        raise AdminRequestError("策略已存在，启用覆盖后再上传", status_code=409)

    backup: Path | None = None
    if target.exists():
        backup = LIBRARY_ROOT / f".admin-backup-{target.name}-{uuid4().hex}"
        target.rename(backup)

    try:
        materialized_dir.rename(target)
    except Exception:
        if backup is not None and backup.exists() and not target.exists():
            backup.rename(target)
        raise

    if backup is not None:
        if backup.is_dir():
            shutil.rmtree(backup, ignore_errors=True)
        else:
            backup.unlink(missing_ok=True)

    module, source_path = _validate_strategy_payload(target)
    summary = _file_summary(target)
    log_event(
        "INFO",
        "admin_strategy",
        "Strategy uploaded",
        name=name,
        module=module,
        file_count=summary["file_count"],
        size_bytes=summary["size_bytes"],
        overwrite=overwrite,
    )
    return {
        "name": name,
        "module": module,
        "source_file": str(source_path.relative_to(target)).replace("\\", "/"),
        "file_count": summary["file_count"],
        "size_bytes": summary["size_bytes"],
        "overwritten": backup is not None,
    }


def _write_single_python_upload(upload: Any, target_dir: Path, form: Any) -> None:
    data = upload.read(_MAX_SOURCE_BYTES + 1)
    if len(data) > _MAX_SOURCE_BYTES:
        raise AdminRequestError("单个策略源码不能超过 2MB")
    try:
        source = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AdminRequestError("策略源码必须使用 UTF-8 编码") from exc
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / "strategy.py").write_text(source, encoding="utf-8")
    start_time = _normalize_date(form.get("start_time"), fallback=_WEB_BACKTEST_START)
    end_time = _normalize_date(form.get("end_time"), fallback=_WEB_BACKTEST_END)
    if start_time and end_time and start_time > end_time:
        raise AdminRequestError("回测起始日期不能晚于截止日期")
    title = str(form.get("title") or form.get("strategy_name") or "").strip()
    (target_dir / "config.ini").write_text(
        _default_strategy_config(
            title=title,
            summary="管理页上传",
            module="strategy.py",
            start_time=start_time,
            end_time=end_time,
        ),
        encoding="utf-8",
    )


def _safe_zip_parts(filename: str) -> tuple[str, ...] | None:
    normalized = str(filename or "").replace("\\", "/")
    if not normalized or normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise AdminRequestError("zip 包含非法路径")
    parts = tuple(part for part in PurePosixPath(normalized).parts if part not in {"", "."})
    if not parts:
        return None
    if any(part == ".." for part in parts):
        raise AdminRequestError("zip 包含上级目录路径")
    if parts[0] == "__MACOSX":
        return None
    return parts


def _extract_zip_upload(upload: Any, target_dir: Path) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    try:
        archive = zipfile.ZipFile(upload.stream)
    except zipfile.BadZipFile as exc:
        raise AdminRequestError("zip 包无法读取") from exc
    with archive:
        infos = [info for info in archive.infolist() if not info.is_dir()]
        if len(infos) > _MAX_ZIP_FILES:
            raise AdminRequestError("zip 文件数量过多")
        total_size = 0
        for info in infos:
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise AdminRequestError("zip 不能包含符号链接")
            total_size += int(info.file_size or 0)
            if total_size > _MAX_ZIP_TOTAL_BYTES:
                raise AdminRequestError("zip 解压内容不能超过 50MB")
            parts = _safe_zip_parts(info.filename)
            if parts is None:
                continue
            destination = target_dir.joinpath(*parts)
            try:
                destination.resolve().relative_to(target_dir.resolve())
            except (OSError, RuntimeError, ValueError) as exc:
                raise AdminRequestError("zip 解压路径越界") from exc
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as src, destination.open("wb") as dst:
                shutil.copyfileobj(src, dst)


def _select_zip_payload_root(extract_dir: Path) -> Path:
    children = [path for path in extract_dir.iterdir() if path.name != "__MACOSX"]
    files = [path for path in children if path.is_file()]
    dirs = [path for path in children if path.is_dir()]
    if not (extract_dir / "config.ini").is_file() and len(dirs) == 1 and not files:
        return dirs[0]
    return extract_dir


def _materialize_zip_payload(source_root: Path, target_dir: Path, form: Any) -> None:
    shutil.copytree(source_root, target_dir)
    cfg_path = target_dir / "config.ini"
    if cfg_path.is_file():
        return
    py_files = [
        path for path in target_dir.glob("*.py")
        if path.is_file() and path.name != "__init__.py"
    ]
    if len(py_files) != 1:
        raise AdminRequestError("zip 缺少 config.ini，且根目录不是单个策略 .py 文件")
    start_time = _normalize_date(form.get("start_time"), fallback=_WEB_BACKTEST_START)
    end_time = _normalize_date(form.get("end_time"), fallback=_WEB_BACKTEST_END)
    if start_time and end_time and start_time > end_time:
        raise AdminRequestError("回测起始日期不能晚于截止日期")
    cfg_path.write_text(
        _default_strategy_config(
            title=str(form.get("title") or form.get("strategy_name") or py_files[0].stem),
            summary="管理页上传",
            module=py_files[0].name,
            start_time=start_time,
            end_time=end_time,
        ),
        encoding="utf-8",
    )


def install_uploaded_strategy(upload: Any, form: Any) -> dict[str, Any]:
    if upload is None or not getattr(upload, "filename", ""):
        raise AdminRequestError("请选择策略文件")
    filename = Path(str(upload.filename)).name
    suffix = Path(filename).suffix.lower()
    strategy_name = _normalize_strategy_name(
        form.get("strategy_name"),
        fallback=Path(filename).stem,
    )
    overwrite = _as_bool(form.get("overwrite"))
    LIBRARY_ROOT.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=".admin-upload-", dir=str(LIBRARY_ROOT)) as tmp_name:
        tmp_root = Path(tmp_name)
        materialized = tmp_root / "materialized"
        if suffix == ".py":
            _write_single_python_upload(upload, materialized, form)
        elif suffix == ".zip":
            extract_dir = tmp_root / "extract"
            _extract_zip_upload(upload, extract_dir)
            source_root = _select_zip_payload_root(extract_dir)
            _materialize_zip_payload(source_root, materialized, form)
        else:
            raise AdminRequestError("仅支持上传 .py 或 .zip")

        _validate_strategy_payload(materialized)
        return _install_materialized_strategy(
            name=strategy_name,
            materialized_dir=materialized,
            overwrite=overwrite,
        )


def delete_strategy(name: str) -> dict[str, Any]:
    strategy_name = _normalize_strategy_name(name)
    target = _checked_strategy_path(strategy_name)
    if not target.is_dir():
        raise AdminRequestError("策略不存在", status_code=404)
    shutil.rmtree(target)
    log_event(
        "WARNING",
        "admin_strategy",
        "Strategy deleted",
        name=strategy_name,
    )
    return {"name": strategy_name, "deleted": True}


def _parse_codes(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        raw_values = value
    else:
        raw_values = re.split(r"[\s,;，；]+", str(value))
    codes: list[str] = []
    seen: set[str] = set()
    for raw in raw_values:
        code = str(raw or "").strip().upper()
        if not code:
            continue
        if not _SAFE_CODE.fullmatch(code):
            raise AdminRequestError(f"标的代码无效：{code}")
        if code not in seen:
            seen.add(code)
            codes.append(code)
    return codes


def _normalize_symbol_type(value: Any) -> str:
    text = str(value or "stock").strip().lower()
    if text not in {"stock", "index", "etf"}:
        raise AdminRequestError("标的类型必须是 stock、index 或 etf")
    return text


def _capture_tail(value: str, *, max_chars: int = 6000) -> str:
    text = str(value or "")
    if len(text) <= max_chars:
        return text
    return text[-max_chars:]


def _run_command(task: _MarketTask) -> dict[str, Any]:
    started = time.time()
    completed = subprocess.run(
        task.command,
        cwd=str(_PROJECT_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    duration = round(time.time() - started, 1)
    return {
        "task": task.kind,
        "label": task.label,
        "status": "completed" if completed.returncode == 0 else "failed",
        "return_code": completed.returncode,
        "duration_sec": duration,
        "stdout_tail": _capture_tail(completed.stdout),
        "stderr_tail": _capture_tail(completed.stderr),
    }


def _build_market_update_tasks(payload: dict[str, Any]) -> list[_MarketTask]:
    start_date = _normalize_date(payload.get("start_date"))
    end_date = _normalize_date(payload.get("end_date"))
    if not start_date or not end_date:
        raise AdminRequestError("行情更新需要起始日期和截止日期")
    if start_date > end_date:
        raise AdminRequestError("行情更新起始日期不能晚于截止日期")

    try:
        max_workers = int(payload.get("max_workers") or 2)
    except (TypeError, ValueError) as exc:
        raise AdminRequestError("并发数必须是整数") from exc
    max_workers = min(32, max(1, max_workers))
    dry_run = _as_bool(payload.get("dry_run"))
    rebuild_panel = _as_bool(payload.get("rebuild_panel"), default=True)
    codes = _parse_codes(payload.get("codes"))

    selected_types: list[str] = []
    if codes:
        selected_types = [_normalize_symbol_type(payload.get("symbol_type"))]
    else:
        for symbol_type, key in (
            ("stock", "update_stock"),
            ("index", "update_index"),
            ("etf", "update_etf"),
        ):
            if _as_bool(payload.get(key), default=(symbol_type in {"stock", "index"})):
                selected_types.append(symbol_type)
    if not selected_types:
        raise AdminRequestError("至少选择一种行情类型")

    update_script = _PROJECT_ROOT / "tools" / "updata_data.py"
    panel_script = _PROJECT_ROOT / "tools" / "update_panel_cache.py"
    if not update_script.is_file():
        raise AdminRequestError("行情更新脚本不存在", status_code=500)

    tasks: list[_MarketTask] = []
    labels = {"stock": "股票行情", "index": "指数行情", "etf": "ETF行情"}
    for symbol_type in selected_types:
        command = [
            sys.executable,
            str(update_script),
            "--start-date",
            start_date,
            "--end-date",
            end_date,
            "--max-workers",
            str(max_workers),
        ]
        if dry_run:
            command.append("--dry-run")
        if codes:
            command.extend(["--symbol-type", symbol_type, "--codes", *codes])
        else:
            command.append(f"--{symbol_type}")
        tasks.append(_MarketTask(kind=f"update_{symbol_type}", label=labels[symbol_type], command=command))

    if rebuild_panel and not dry_run:
        if not panel_script.is_file():
            raise AdminRequestError("Panel 缓存脚本不存在", status_code=500)
        tasks.append(_MarketTask(kind="rebuild_panel", label="重建行情缓存", command=[sys.executable, str(panel_script)]))
    return tasks


def start_market_update(payload: dict[str, Any]) -> bool:
    tasks = _build_market_update_tasks(payload)
    if not _MARKET_PROGRESS.start(total=len(tasks)):
        return False

    log_event(
        "INFO",
        "admin_market_update",
        "Market update started",
        task_count=len(tasks),
        tasks=[task.kind for task in tasks],
    )

    def _worker() -> None:
        has_failure = False
        try:
            for task in tasks:
                _MARKET_PROGRESS.set_current(task.label)
                if task.kind == "rebuild_panel" and has_failure:
                    _MARKET_PROGRESS.append_result({
                        "task": task.kind,
                        "label": task.label,
                        "status": "skipped",
                        "return_code": None,
                        "duration_sec": 0.0,
                        "stdout_tail": "",
                        "stderr_tail": "前序行情更新失败，已跳过缓存重建。",
                    }, deep=True)
                    continue
                try:
                    result = _run_command(task)
                except Exception as exc:
                    result = {
                        "task": task.kind,
                        "label": task.label,
                        "status": "failed",
                        "return_code": None,
                        "duration_sec": 0.0,
                        "stdout_tail": "",
                        "stderr_tail": str(exc),
                    }
                if result.get("status") == "failed":
                    has_failure = True
                _MARKET_PROGRESS.append_result(result, deep=True)
        finally:
            progress = _MARKET_PROGRESS.finish(deep=True)
            failed_count = sum(1 for item in progress.get("results", []) if item.get("status") == "failed")
            log_event(
                "ERROR" if failed_count else "INFO",
                "admin_market_update",
                "Market update finished",
                task_count=len(tasks),
                failed=failed_count,
                elapsed_sec=progress.get("elapsed_sec"),
            )

    thread = threading.Thread(target=_worker, daemon=True)
    try:
        thread.start()
    except Exception:
        _MARKET_PROGRESS.reset(deep=True)
        raise
    return True


def get_market_update_progress() -> dict[str, Any]:
    return _MARKET_PROGRESS.snapshot(deep=True)


def is_market_update_running() -> bool:
    return _MARKET_PROGRESS.is_running()


__all__ = [
    "AdminRequestError",
    "delete_strategy",
    "get_market_update_progress",
    "install_uploaded_strategy",
    "is_market_update_running",
    "start_market_update",
]
