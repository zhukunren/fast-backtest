"""Authenticated, browser-owner-bound strategy analysis endpoints."""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import stat
from pathlib import Path

from flask import Blueprint, g, jsonify, request, send_file

from backtest.artifacts import ArtifactGenerationError
from web.assistant import service, store
from web.assistant.context import assistant_root
from web.cache.generation import WEB_CACHE_ARTIFACT_SPECS, resolve_current_web_cache
from web.domains.codex.execution.sdk_process import account_operation
from web.domains.codex.sessions.run_state import CodexRequestError
from web.http.security import authorize_sensitive_request

COOKIE = "strategy_assistant_session"
DOWNLOAD_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".svg",
    ".pdf",
    ".csv",
    ".json",
    ".txt",
    ".md",
    ".html",
    ".xlsx",
    ".parquet",
    ".py",
}
DIAGNOSTIC_FILES = frozenset(WEB_CACHE_ARTIFACT_SPECS) - {"meta.json"}


def diagnostic_files(root: Path, payload: dict) -> dict[str, Path]:
    """Expose host-produced summaries and public cache payloads, never worker/config files."""
    files = {}
    for request_id in sorted(store.recorded_diagnostic_ids(payload), key=str.casefold):
        if not re.fullmatch(r"[0-9a-f]{32}", request_id):
            continue
        run = root / "runs" / request_id
        summary = run / "summary.json"
        if not summary.is_file():
            continue
        files[f"runs/{request_id}/summary.json"] = summary
        try:
            snapshot = resolve_current_web_cache(run / "library" / payload["scope"]["strategy"])
            for filename in sorted(DIAGNOSTIC_FILES, key=str.casefold):
                try:
                    files[f"runs/{request_id}/{filename}"] = snapshot.artifact_path(filename)
                except (ArtifactGenerationError, KeyError):
                    continue
        except ArtifactGenerationError:
            # Failed diagnostics still have a downloadable execution summary.
            continue
    return files


def open_analysis_file(base: Path, relative: Path):
    """Open ordinary files without following agent-created directory links."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    directory_fd = None
    descriptor = None
    try:
        if os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"):
            directory_flags = flags | os.O_DIRECTORY
            directory_fd = os.open(base, directory_flags)
            for part in relative.parts[:-1]:
                child = os.open(part, directory_flags, dir_fd=directory_fd)
                os.close(directory_fd)
                directory_fd = child
            descriptor = os.open(relative.name, flags, dir_fd=directory_fd)
        else:
            path = base / relative
            if any(parent.is_symlink() for parent in (path, *path.parents) if parent.is_relative_to(base)):
                raise OSError("linked analysis file")
            descriptor = os.open(path, flags)
            if not path.resolve().is_relative_to(base) or not os.path.samestat(os.fstat(descriptor), path.stat()):
                raise OSError("analysis file changed while opening")
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise OSError("analysis file is not regular")
        stream = os.fdopen(descriptor, "rb")
        descriptor = None
        return stream
    except OSError:
        raise CodexRequestError("分析文件不存在", 404) from None
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if directory_fd is not None:
            os.close(directory_fd)


def analysis_file_list(root: Path, payload: dict) -> list[dict]:
    base = root / "analysis"
    items = []
    for path in sorted(base.rglob("*"), key=lambda item: item.as_posix().casefold()):
        relative = path.relative_to(base)
        if relative.parts[0] in {"requests", "tmp", "runs"} or path.name == "request_backtest.py":
            continue
        if (
            path.suffix.lower() in DOWNLOAD_SUFFIXES
            and path.is_file()
            and not path.is_symlink()
            and path.resolve().is_relative_to(base)
        ):
            items.append({"path": relative.as_posix(), "size": path.stat().st_size})
        if len(items) >= 100:
            break
    for filename, path in diagnostic_files(root, payload).items():
        if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root):
            items.append({"path": filename, "size": path.stat().st_size})
    return items


def analysis_download_path(root: Path, payload: dict, filename: str) -> tuple[Path, Path]:
    base = root / "analysis"
    relative = Path(filename)
    if relative.parts and relative.parts[0] == "runs":
        target = diagnostic_files(root, payload).get(filename)
        if target is None:
            raise CodexRequestError("分析文件不存在", 404)
        base = root
        relative = target.relative_to(base)
    path = base / relative
    if (
        not relative.parts
        or relative.is_absolute()
        or ".." in relative.parts
        or relative.parts[0] in {"requests", "tmp"}
        or path.name == "request_backtest.py"
        or path.is_symlink()
        or not path.resolve().is_relative_to(base)
        or path.suffix.lower() not in DOWNLOAD_SUFFIXES
        or not path.is_file()
    ):
        raise CodexRequestError("分析文件不存在", 404)
    return base, relative


def create_strategy_assistant_blueprint(root, valid_name) -> Blueprint:
    blueprint = Blueprint("strategy_assistant", __name__, url_prefix="/api/strategies/<name>/assistant")

    @blueprint.before_request
    def authorize():
        error = authorize_sensitive_request(allow_access_token=False)
        if error is not None:
            return error
        request.max_content_length = 65536
        if request.content_length is not None and request.content_length > 65536:
            return jsonify({"error": "请求内容过大"}), 413
        cookie = request.cookies.get(COOKIE, "")
        if not re.fullmatch(r"[0-9a-f]{64}", cookie):
            cookie = secrets.token_hex(32)
            g.assistant_cookie = cookie
        principal = request.headers.get("X-Web-Admin-Token", "")
        g.assistant_owner = hashlib.sha256((cookie + "\0" + principal).encode()).hexdigest()

    @blueprint.after_request
    def private(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        if getattr(g, "assistant_cookie", None):
            response.set_cookie(
                COOKIE,
                g.assistant_cookie,
                httponly=True,
                secure=request.is_secure or os.environ.get("WEB_SERVE_MODE", "").strip().lower() == "production",
                samesite="Strict",
                max_age=31536000,
            )
        return response

    @blueprint.errorhandler(CodexRequestError)
    def invalid(error):
        return jsonify({"error": str(error)}), error.status_code

    @blueprint.errorhandler(ArtifactGenerationError)
    def unavailable(_error):
        return jsonify({"error": "此回测版本不可用，请刷新策略后重试"}), 404

    @blueprint.errorhandler(ValueError)
    def malformed(error):
        return jsonify({"error": str(error)[:1000]}), 400

    @blueprint.errorhandler(RuntimeError)
    def runtime_error(_error):
        return jsonify({"error": "Codex 分析服务暂不可用，请联系管理员检查连接与运行环境"}), 503

    def directory(name):
        base = root().resolve()
        target = (base / name).resolve()
        from core.strategy_catalog import has_publication

        if not valid_name(name) or target != base / name or not has_publication(target):
            raise CodexRequestError("策略不存在", 404)
        return target

    def conversation(name, cid):
        directory(name)
        return store.get(cid, g.assistant_owner, name)

    @blueprint.get("/status")
    def status(name):
        directory(name)
        account = account_operation("status")
        return jsonify({"authenticated": bool(account.get("authenticated")), "models": account.get("models", [])})

    @blueprint.get("/conversations")
    def conversations(name):
        directory(name)
        return jsonify({"conversations": store.list_conversations(g.assistant_owner, name)})

    @blueprint.post("/conversations")
    def create(name):
        return jsonify(
            {"conversation": service.create(directory(name), g.assistant_owner, request.get_json(silent=True))}
        ), 201

    @blueprint.get("/conversations/<cid>")
    def detail(name, cid):
        return jsonify({"conversation": store.public(conversation(name, cid))})

    @blueprint.post("/conversations/<cid>/messages")
    def message(name, cid):
        directory(name)
        return jsonify({"conversation": service.send(cid, g.assistant_owner, name, request.get_json(silent=True))}), 202

    @blueprint.post("/conversations/<cid>/cancel")
    def cancel(name, cid):
        directory(name)
        return jsonify({"conversation": store.cancel(cid, g.assistant_owner, name)})

    @blueprint.get("/conversations/<cid>/files")
    def files(name, cid):
        payload = conversation(name, cid)
        root = assistant_root() / cid
        return jsonify({"files": analysis_file_list(root, payload)})

    @blueprint.get("/conversations/<cid>/files/<path:filename>")
    def download(name, cid, filename):
        payload = conversation(name, cid)
        if payload.get("active_job"):
            raise CodexRequestError("分析运行中，请结束后下载文件", 409)
        root = assistant_root() / cid
        base, relative = analysis_download_path(root, payload, filename)
        descriptor = open_analysis_file(base, relative)
        try:
            response = send_file(
                descriptor, mimetype="application/octet-stream", as_attachment=True, download_name=relative.name
            )
        except Exception:
            descriptor.close()
            raise
        response.call_on_close(descriptor.close)
        response.headers["Content-Security-Policy"] = "sandbox; default-src 'none'"
        return response

    return blueprint
