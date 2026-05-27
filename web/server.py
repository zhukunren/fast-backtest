"""
Flask Web 服务 — 策略库回测展示系统。

Usage:
    python -m web
    python web/server.py
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path
from time import perf_counter

from flask import Flask, Response, jsonify, render_template, request, send_from_directory, url_for
from flask_cors import CORS

_project_root = Path(__file__).resolve().parent.parent
_web_root = Path(__file__).resolve().parent
_frontend_root = _web_root / "frontend"
_frontend_dist_root = _frontend_root / "dist"
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from web.library import (
    LIBRARY_ROOT,
    build_library_catalog_csv,
    build_library_export_payload,
    build_strategy_markdown_report,
    clear_library_cache,
    compute_derived_metrics,
    compute_enhanced_compare,
    compute_library_holding_trade_review,
    compute_library_market_state_analysis,
    compute_library_research_analysis,
    get_library_daily_holdings,
    get_library_catalog,
    get_library_detail,
    get_library_health,
    get_library_net_value,
    get_library_position_changes,
    get_library_trades,
    get_progress,
    is_running,
    start_library_backtest,
)
from web.api_models import api_error_payload, api_success_payload
from web.codex_bridge import (
    CodexBridgeError,
    bridge_status,
    cleanup_sessions,
    build_launch_plan,
    create_session,
    get_session,
    issue_attach_token,
    list_sessions,
    mark_session_exited,
    mark_session_kill_requested,
    mark_session_running,
    read_transcript_tail,
    reconcile_sessions,
)
from web.log_service import get_log_dir, list_log_files, log_event, read_log_tail
from web.run_event_service import list_run_event_files, read_run_events_for_web

app = Flask(
    __name__,
    template_folder=str(Path(__file__).resolve().parent / "templates"),
)


def _configure_cors() -> None:
    raw_origins = str(os.environ.get("WEB_CORS_ORIGINS") or "").strip()
    if not raw_origins:
        return
    origins = [item.strip() for item in raw_origins.split(",") if item.strip()]
    if origins:
        CORS(app, resources={r"/api/*": {"origins": origins}})


_configure_cors()

_SAFE_NAME = re.compile(r"^[a-zA-Z0-9_\-]+$")


def _valid_name(name: object) -> bool:
    return isinstance(name, str) and bool(_SAFE_NAME.fullmatch(name))


def _library_name_set() -> set[str]:
    catalog = get_library_catalog()
    items = catalog.get("items") if isinstance(catalog, dict) else []
    if not isinstance(items, list):
        return set()
    return {
        str(item.get("name") or "")
        for item in items
        if isinstance(item, dict) and str(item.get("name") or "")
    }


@app.before_request
def _track_request_start() -> None:
    request.environ["web.request_start"] = perf_counter()


@app.after_request
def _log_api_error_response(response):
    if request.path.startswith("/api/") and response.status_code >= 400:
        start = request.environ.get("web.request_start")
        duration_ms = None
        if isinstance(start, (int, float)):
            duration_ms = round((perf_counter() - float(start)) * 1000, 2)
        log_event(
            "ERROR" if response.status_code >= 500 else "WARNING",
            "api",
            "API request returned an error",
            method=request.method,
            path=request.path,
            status_code=response.status_code,
            duration_ms=duration_ms,
        )
    return response


@app.teardown_request
def _log_unhandled_request_exception(exc: BaseException | None) -> None:
    if exc is None:
        return
    log_event(
        "ERROR",
        "api_exception" if request.path.startswith("/api/") else "web_exception",
        "Unhandled request exception",
        method=request.method,
        path=request.path,
        error=str(exc),
        exception_type=type(exc).__name__,
    )


def _normalize_backtest_date(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y%m%d")
        except ValueError:
            continue
    raise ValueError(f"invalid date: {text}")


def _codex_user_id() -> str:
    return str(request.headers.get("X-Web-User") or request.args.get("user") or "local").strip() or "local"


def _strategy_dir(name: str) -> Path:
    return LIBRARY_ROOT / name


def _require_library_strategy(name: str):
    if not _valid_name(name):
        return None, (jsonify({"error": "invalid name"}), 400)
    strategy_dir = _strategy_dir(name)
    if not strategy_dir.is_dir():
        return None, (jsonify({"error": "not found"}), 404)
    return strategy_dir, None


def _best_effort_dict(factory) -> dict:
    try:
        value = factory()
    except Exception:
        return {}
    return value if isinstance(value, dict) else {}


def _strategy_context_markdown(name: str, strategy_dir: Path, session_workspace: str) -> str:
    detail = _best_effort_dict(lambda: get_library_detail(name))
    analysis = _best_effort_dict(lambda: compute_library_research_analysis(name))
    metrics = _best_effort_dict(lambda: compute_derived_metrics(name))
    title = str(detail.get("title") or name)
    status = str(detail.get("status_label") or detail.get("status") or "")
    score = ""
    if isinstance(analysis, dict):
        raw_score = analysis.get("score")
        if isinstance(raw_score, dict) and raw_score.get("value") is not None:
            score = str(raw_score.get("value"))
    lines = [
        f"# Codex Strategy Workspace: {name}",
        "",
        "This file is generated by the Web Codex bridge as context only.",
        "The terminal is a real Codex CLI session; use normal Codex commands and repo tools freely.",
        "",
        "## Current Strategy",
        "",
        f"- Name: {name}",
        f"- Title: {title}",
        f"- Status: {status or '-'}",
        f"- Strategy directory: {strategy_dir}",
        f"- Strategy source: {strategy_dir / 'strategy.py'}",
        f"- Strategy config: {strategy_dir / 'config.ini'}",
        f"- Session workspace: {session_workspace}",
        "",
        "## Latest Metrics",
        "",
        f"- Cumulative return: {metrics.get('cum_return', '-') if isinstance(metrics, dict) else '-'}",
        f"- Max drawdown: {metrics.get('max_drawdown', '-') if isinstance(metrics, dict) else '-'}",
        f"- Sharpe: {metrics.get('sharpe', '-') if isinstance(metrics, dict) else '-'}",
        f"- Win rate: {metrics.get('win_rate', '-') if isinstance(metrics, dict) else '-'}",
        f"- Research score: {score or '-'}",
        "",
        "## Web APIs",
        "",
        f"- Detail: GET /api/library/{name}/detail",
        f"- Net value: GET /api/library/{name}/net_value",
        f"- Metrics: GET /api/library/{name}/metrics",
        f"- Analysis: GET /api/v2/library/{name}/analysis",
        f"- Market states: GET /api/v2/library/{name}/market_states",
        f"- Holding and trade review: GET /api/v2/library/{name}/review",
        f"- Run backtest: POST /api/backtest/run with {{\"names\":[\"{name}\"]}}",
        "",
        "## Strategy Library Rules",
        "",
        "- Create or edit candidate strategies inside this session workspace first.",
        "- A library import only copies config.ini and strategy.py from a workspace subdirectory.",
        "- Import does not copy cache files; run a Web backtest after import to create official results.",
        "- The backend will reject paths outside this session workspace.",
        "- Official promotion into validated or builtin tiers still requires the repo guardrail tools.",
        "",
        "## Useful Commands",
        "",
        "```powershell",
        "python -m integrations.agent_runtime.cli health",
        "python -m integrations.agent_runtime.cli preflight",
        "python -m pytest web/tests/test_codex_terminal_bridge.py -q",
        "```",
        "",
    ]
    return "\n".join(lines)


def _write_strategy_context(name: str, strategy_dir: Path, workspace_path: str) -> str:
    workspace = Path(workspace_path).resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    context_path = workspace / ".codex_context.md"
    context_path.write_text(
        _strategy_context_markdown(name, strategy_dir, str(workspace)),
        encoding="utf-8",
    )
    return str(context_path)


def _path_is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _force_legacy_frontend() -> bool:
    legacy_query = str(request.args.get("legacy") or "").strip().lower()
    if legacy_query in {"1", "true", "yes", "on"}:
        return True
    legacy_env = str(os.environ.get("WEB_FORCE_LEGACY_FRONTEND") or "").strip().lower()
    return legacy_env in {"1", "true", "yes", "on"}


def _frontend_dev_server_url() -> str:
    return str(os.environ.get("WEB_VUE_DEV_SERVER") or "").strip().rstrip("/")


def _frontend_manifest_path() -> Path:
    candidates = (
        _frontend_dist_root / ".vite" / "manifest.json",
        _frontend_dist_root / "manifest.json",
    )
    for path in candidates:
        if path.is_file():
            return path
    return candidates[0]


def _resolve_vue_entry() -> dict[str, object] | None:
    dev_server = _frontend_dev_server_url()
    if dev_server:
        return {
            "mode": "dev",
            "css_urls": [],
            "js_url": f"{dev_server}/src/main.ts",
        }

    manifest_path = _frontend_manifest_path()
    if not manifest_path.is_file():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(manifest, dict) or not manifest:
        return None

    entry = manifest.get("src/main.ts")
    if not isinstance(entry, dict):
        for value in manifest.values():
            if isinstance(value, dict) and value.get("isEntry"):
                entry = value
                break
    if not isinstance(entry, dict):
        return None

    js_file = entry.get("file")
    if not isinstance(js_file, str) or not js_file.strip():
        return None

    css_urls = []
    for css_name in entry.get("css", []) or []:
        if isinstance(css_name, str) and css_name.strip():
            css_urls.append(url_for("frontend_asset", filename=css_name))

    return {
        "mode": "prod",
        "css_urls": css_urls,
        "js_url": url_for("frontend_asset", filename=js_file),
    }


def _render_frontend_entry():
    if _force_legacy_frontend():
        return render_template("legacy.html")

    bundle = _resolve_vue_entry()
    if bundle is None:
        return render_template("legacy.html")
    return render_template("index.html", frontend_bundle=bundle)


# ---- 首页 ----

@app.route("/")
def index():
    return _render_frontend_entry()


@app.route("/strategy/<name>")
@app.route("/strategy/<name>/")
def strategy_detail(name: str):
    if not _valid_name(name):
        return "invalid name", 400
    return _render_frontend_entry()


@app.route("/strategy/<name>/modern")
@app.route("/strategy/<name>/modern/")
def strategy_detail_modern(name: str):
    if not _valid_name(name):
        return "invalid name", 400
    if not _strategy_dir(name).is_dir():
        return "not found", 404
    return _render_frontend_entry()


@app.route("/strategy/<name>/codex")
@app.route("/strategy/<name>/codex/")
def strategy_codex_workspace(name: str):
    if not _valid_name(name):
        return "invalid name", 400
    if not _strategy_dir(name).is_dir():
        return "not found", 404
    return _render_frontend_entry()


@app.route("/compare")
@app.route("/compare/")
def compare_page():
    return _render_frontend_entry()


@app.route("/codex")
@app.route("/codex/")
@app.route("/terminal")
@app.route("/terminal/")
def codex_terminal_page():
    return _render_frontend_entry()


@app.route("/__frontend/<path:filename>")
def frontend_asset(filename: str):
    if not _frontend_dist_root.is_dir():
        return "frontend build not found", 404
    return send_from_directory(_frontend_dist_root, filename)


# ---- 策略库列表 ----

@app.route("/api/library")
def api_library():
    return jsonify(get_library_catalog())


@app.route("/api/library/health")
def api_library_health():
    return jsonify(get_library_health())


@app.route("/api/library/export")
def api_library_export():
    export_format = str(request.args.get("format") or "json").strip().lower()
    if export_format == "csv":
        return Response(
            build_library_catalog_csv(),
            mimetype="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": "attachment; filename=strategy_library_catalog.csv",
            },
        )
    if export_format == "json":
        return jsonify(build_library_export_payload())
    return jsonify({"error": "unsupported format"}), 400


# ---- 单策略数据 ----

@app.route("/api/library/<name>/detail")
def api_library_detail(name: str):
    if not _valid_name(name):
        return jsonify({"error": "invalid name"}), 400
    data = get_library_detail(name)
    if data is None:
        return jsonify({"error": "not found"}), 404
    return jsonify(data)


@app.route("/api/library/<name>/net_value")
def api_library_net_value(name: str):
    if not _valid_name(name):
        return jsonify({"error": "invalid name"}), 400
    data = get_library_net_value(name)
    if data is None:
        return jsonify({"error": "no data"}), 404
    return jsonify(data)


@app.route("/api/library/<name>/trades")
def api_library_trades(name: str):
    if not _valid_name(name):
        return jsonify({"error": "invalid name"}), 400
    data = get_library_trades(name)
    if data is None:
        return jsonify({"error": "no data"}), 404
    return jsonify(data)


@app.route("/api/library/<name>/holdings")
def api_library_holdings(name: str):
    if not _valid_name(name):
        return jsonify({"error": "invalid name"}), 400
    data = get_library_daily_holdings(name)
    if data is None:
        return jsonify({"error": "no data"}), 404
    return jsonify(data)


@app.route("/api/library/<name>/position_changes")
def api_library_position_changes(name: str):
    """返回策略的仓位变化事件记录。"""
    if not _valid_name(name):
        return jsonify({"error": "invalid name"}), 400
    data = get_library_position_changes(name)
    if data is None:
        return jsonify({"error": "no data"}), 404
    return jsonify(data)


@app.route("/api/library/<name>/metrics")
def api_library_metrics(name: str):
    if not _valid_name(name):
        return jsonify({"error": "invalid name"}), 400
    data = compute_derived_metrics(name)
    if data is None:
        return jsonify({"error": "no data"}), 404
    return jsonify(data)


@app.route("/api/library/<name>/analysis")
def api_library_analysis(name: str):
    if not _valid_name(name):
        return jsonify({"error": "invalid name"}), 400
    data = compute_library_research_analysis(name)
    if data is None:
        return jsonify({"error": "no data"}), 404
    return jsonify(data)


@app.route("/api/v2/library/<name>/analysis")
def api_v2_library_analysis(name: str):
    if not _valid_name(name):
        return jsonify(api_error_payload("invalid_name", "invalid strategy name", detail={"name": name})), 400
    data = compute_library_research_analysis(name)
    if data is None:
        return jsonify(api_error_payload("no_data", "strategy analysis is unavailable", detail={"name": name})), 404
    return jsonify(api_success_payload(data))


@app.route("/api/v2/library/<name>/market_states")
def api_v2_library_market_states(name: str):
    if not _valid_name(name):
        return jsonify(api_error_payload("invalid_name", "invalid strategy name", detail={"name": name})), 400
    data = compute_library_market_state_analysis(name)
    if data is None:
        return jsonify(api_error_payload("no_data", "market-state analysis is unavailable", detail={"name": name})), 404
    return jsonify(api_success_payload(data))


@app.route("/api/v2/library/<name>/review")
def api_v2_library_holding_trade_review(name: str):
    if not _valid_name(name):
        return jsonify(api_error_payload("invalid_name", "invalid strategy name", detail={"name": name})), 400
    data = compute_library_holding_trade_review(name)
    if data is None:
        return jsonify(api_error_payload("no_data", "holding/trade review is unavailable", detail={"name": name})), 404
    return jsonify(api_success_payload(data))


@app.route("/api/library/<name>/report")
def api_library_report(name: str):
    if not _valid_name(name):
        return jsonify({"error": "invalid name"}), 400
    content = build_strategy_markdown_report(name)
    if content is None:
        return jsonify({"error": "not found"}), 404
    if str(request.args.get("format") or "").strip().lower() == "json":
        return jsonify({"content": content})
    return Response(
        content,
        mimetype="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f"inline; filename={name}_strategy_report.md",
        },
    )


@app.route("/api/library/<name>/cache", methods=["DELETE"])
def api_library_clear_cache(name: str):
    if not _valid_name(name):
        return jsonify({"error": "invalid name"}), 400
    ok = clear_library_cache(name)
    return jsonify({"cleared": ok})


@app.route("/api/library/<name>/config")
def api_library_config_ini(name: str):
    """返回策略目录下的 config.ini 原文。"""
    if not _valid_name(name):
        return jsonify({"error": "invalid name"}), 400
    cfg_path = LIBRARY_ROOT / name / "config.ini"
    if not cfg_path.is_file():
        return jsonify({"error": "not found"}), 404
    try:
        text = cfg_path.read_text(encoding="utf-8")
        return jsonify({"content": text})
    except Exception:
        return jsonify({"error": "read error"}), 500


@app.route("/api/library/<name>/codex-session", methods=["POST"])
def api_library_codex_session(name: str):
    strategy_dir, error_response = _require_library_strategy(name)
    if error_response is not None:
        return error_response
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "payload must be an object"}), 400
    payload = {
        "prompt": "",
        "no_alt_screen": True,
    }
    for field in ("model", "profile", "profile_v2", "sandbox", "approval"):
        if field in data:
            payload[field] = data[field]
    try:
        session, terminal_token = create_session(payload, user_id=_codex_user_id())
        context_path = _write_strategy_context(name, strategy_dir, session.workspace_path)
    except CodexBridgeError as exc:
        log_event(
            "WARNING",
            "codex_terminal",
            "Strategy-bound Codex session rejected",
            strategy=name,
            error=exc.code,
            detail=exc.detail,
        )
        return jsonify(exc.to_payload()), exc.status_code
    log_event(
        "INFO",
        "codex_terminal",
        "Strategy-bound Codex session created",
        strategy=name,
        session_id=session.session_id,
        workspace=session.workspace_path,
    )
    return jsonify({
        "ok": True,
        "strategy": name,
        "context_path": context_path,
        "session": session.to_dict(include_token=True, terminal_token=terminal_token),
    }), 201


@app.route("/api/codex-terminal/sessions/<session_id>/library-import", methods=["POST"])
def api_codex_terminal_library_import(session_id: str):
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "payload must be an object"}), 400
    target_name = str(data.get("name") or "").strip()
    source_dir_text = str(data.get("source_dir") or "").strip()
    overwrite = bool(data.get("overwrite", False))
    if not _valid_name(target_name):
        return jsonify({"error": "invalid name"}), 400
    if not source_dir_text:
        return jsonify({"error": "source_dir required"}), 400
    try:
        session = get_session(session_id, user_id=_codex_user_id())
    except CodexBridgeError as exc:
        return jsonify(exc.to_payload()), exc.status_code

    workspace = Path(session.workspace_path).resolve()
    source_dir = (workspace / source_dir_text).resolve()
    if not _path_is_within(source_dir, workspace):
        return jsonify({"error": "source_dir outside workspace"}), 400
    if not source_dir.is_dir():
        return jsonify({"error": "source_dir not found"}), 404

    source_config = source_dir / "config.ini"
    source_strategy = source_dir / "strategy.py"
    if not source_config.is_file() or not source_strategy.is_file():
        return jsonify({"error": "source must contain config.ini and strategy.py"}), 400

    target_dir = _strategy_dir(target_name)
    if target_dir.exists() and not overwrite:
        return jsonify({"error": "strategy already exists", "name": target_name}), 409

    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_config, target_dir / "config.ini")
    shutil.copy2(source_strategy, target_dir / "strategy.py")
    readme = source_dir / "README.md"
    if readme.is_file():
        shutil.copy2(readme, target_dir / "README.md")
    clear_library_cache(target_name)
    log_event(
        "INFO",
        "codex_terminal",
        "Strategy imported from Codex workspace",
        session_id=session.session_id,
        source_dir=str(source_dir),
        target_name=target_name,
        overwrite=overwrite,
    )
    return jsonify({
        "ok": True,
        "name": target_name,
        "strategy_dir": str(target_dir),
        "copied": ["config.ini", "strategy.py"] + (["README.md"] if readme.is_file() else []),
        "cache_cleared": True,
    }), 201


# ---- 日志服务 ----

@app.route("/api/logs")
def api_logs():
    try:
        limit = int(request.args.get("limit", "50"))
    except ValueError:
        return jsonify({"error": "invalid limit"}), 400
    limit = min(max(limit, 1), 200)
    files = list_log_files(limit=limit)
    latest = files[-1]["name"] if files else ""
    return jsonify({
        "log_dir": str(get_log_dir()),
        "files": files,
        "latest": latest,
    })


@app.route("/api/logs/tail")
def api_logs_tail():
    try:
        lines = int(request.args.get("lines", "200"))
    except ValueError:
        return jsonify({"error": "invalid lines"}), 400
    filename = str(request.args.get("file") or "").strip() or None
    try:
        payload = read_log_tail(filename, lines=lines)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except FileNotFoundError:
        return jsonify({"error": "log file not found"}), 404
    return jsonify(payload)


@app.route("/api/logs/client", methods=["POST"])
def api_logs_client():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "payload must be an object"}), 400
    message = str(data.get("message") or "client event").strip()
    level = str(data.get("level") or "INFO").strip().upper()
    fields = data.get("fields")
    if not isinstance(fields, dict):
        fields = {}
    log_event(
        level,
        "client",
        message,
        event=str(data.get("event") or "").strip(),
        page=str(data.get("page") or "").strip(),
        fields=fields,
    )
    return jsonify({"ok": True})


# ---- Codex terminal bridge ----

@app.route("/api/codex-terminal/status")
def api_codex_terminal_status():
    return jsonify(bridge_status(user_id=_codex_user_id()))


@app.route("/api/codex-terminal/sessions")
def api_codex_terminal_sessions():
    return jsonify({"sessions": list_sessions(user_id=_codex_user_id())})


@app.route("/api/codex-terminal/launch-plan", methods=["POST"])
def api_codex_terminal_launch_plan():
    data = request.get_json(silent=True) or {}
    try:
        plan = build_launch_plan(data, user_id=_codex_user_id())
    except CodexBridgeError as exc:
        return jsonify(exc.to_payload()), exc.status_code
    return jsonify({"ok": True, "launch_plan": plan.to_dict()})


@app.route("/api/codex-terminal/sessions", methods=["POST"])
def api_codex_terminal_create_session():
    data = request.get_json(silent=True) or {}
    try:
        session, terminal_token = create_session(data, user_id=_codex_user_id())
    except CodexBridgeError as exc:
        log_event(
            "WARNING",
            "codex_terminal",
            "Codex terminal session rejected",
            error=exc.code,
            detail=exc.detail,
        )
        return jsonify(exc.to_payload()), exc.status_code
    log_event(
        "INFO",
        "codex_terminal",
        "Codex terminal session created",
        session_id=session.session_id,
        cwd=session.launch_plan.cwd,
        sandbox=session.launch_plan.sandbox,
        approval=session.launch_plan.approval,
    )
    return jsonify({"ok": True, "session": session.to_dict(include_token=True, terminal_token=terminal_token)}), 201


@app.route("/api/codex-terminal/sessions/<session_id>/running", methods=["POST"])
def api_codex_terminal_mark_running(session_id: str):
    data = request.get_json(silent=True) or {}
    try:
        session = mark_session_running(session_id, pid=data.get("pid"))
    except CodexBridgeError as exc:
        return jsonify(exc.to_payload()), exc.status_code
    return jsonify({"ok": True, "session": session.to_dict()})


@app.route("/api/codex-terminal/sessions/<session_id>/exit", methods=["POST"])
def api_codex_terminal_mark_exit(session_id: str):
    data = request.get_json(silent=True) or {}
    try:
        session = mark_session_exited(session_id, exit_code=data.get("exit_code"), signal=data.get("signal"))
    except CodexBridgeError as exc:
        return jsonify(exc.to_payload()), exc.status_code
    return jsonify({"ok": True, "session": session.to_dict()})


@app.route("/api/codex-terminal/sessions/<session_id>/kill", methods=["POST"])
def api_codex_terminal_mark_kill(session_id: str):
    try:
        session = mark_session_kill_requested(session_id)
    except CodexBridgeError as exc:
        return jsonify(exc.to_payload()), exc.status_code
    return jsonify({"ok": True, "session": session.to_dict()})


@app.route("/api/codex-terminal/sessions/<session_id>/attach-token", methods=["POST"])
def api_codex_terminal_attach_token(session_id: str):
    try:
        session, terminal_token = issue_attach_token(session_id, user_id=_codex_user_id())
    except CodexBridgeError as exc:
        return jsonify(exc.to_payload()), exc.status_code
    return jsonify({"ok": True, "session": session.to_dict(include_token=True, terminal_token=terminal_token)})


@app.route("/api/codex-terminal/sessions/<session_id>/transcript")
def api_codex_terminal_transcript(session_id: str):
    try:
        lines = int(request.args.get("lines", "200"))
    except ValueError:
        return jsonify({"error": "invalid lines"}), 400
    try:
        payload = read_transcript_tail(session_id, user_id=_codex_user_id(), lines=lines)
    except CodexBridgeError as exc:
        return jsonify(exc.to_payload()), exc.status_code
    return jsonify(payload)


@app.route("/api/codex-terminal/reconcile", methods=["POST"])
def api_codex_terminal_reconcile():
    try:
        payload = reconcile_sessions(user_id=_codex_user_id())
    except CodexBridgeError as exc:
        return jsonify(exc.to_payload()), exc.status_code
    return jsonify({"ok": True, **payload})


@app.route("/api/codex-terminal/cleanup", methods=["POST"])
def api_codex_terminal_cleanup():
    data = request.get_json(silent=True) or {}
    apply_cleanup = bool(data.get("apply", False)) if isinstance(data, dict) else False
    try:
        payload = cleanup_sessions(user_id=_codex_user_id(), apply=apply_cleanup)
    except CodexBridgeError as exc:
        return jsonify(exc.to_payload()), exc.status_code
    return jsonify({"ok": True, **payload})


@app.route("/api/run_events")
def api_run_events():
    try:
        limit = int(request.args.get("limit", "50"))
    except ValueError:
        return jsonify({"error": "invalid limit"}), 400
    limit = min(max(limit, 1), 200)
    files = list_run_event_files(limit=limit)
    latest = files[-1]["run_id"] if files else ""
    return jsonify({"files": files, "latest": latest})


@app.route("/api/run_events/<run_id>")
def api_run_events_detail(run_id: str):
    try:
        lines = int(request.args.get("lines", "200"))
    except ValueError:
        return jsonify({"error": "invalid lines"}), 400
    try:
        payload = read_run_events_for_web(run_id, lines=lines)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except FileNotFoundError:
        return jsonify({"error": "run events not found"}), 404
    return jsonify(payload)


# ---- 回测执行 ----

@app.route("/api/backtest/run", methods=["POST"])
def api_backtest_run():
    if is_running():
        log_event(
            "WARNING",
            "backtest_api",
            "Backtest run rejected because another task is running",
        )
        return jsonify({"error": "backtest_running", "progress": get_progress()}), 409

    data = request.get_json(silent=True) or {}
    names = data.get("names")
    available_names: set[str] | None = None

    def _ensure_known_strategy(name: str):
        nonlocal available_names
        if available_names is None:
            available_names = _library_name_set()
        if name not in available_names:
            return jsonify({"error": f"unknown strategy: {name}"}), 404
        return None

    if names is not None:
        if not isinstance(names, list):
            return jsonify({"error": "names must be a list"}), 400
        for n in names:
            if not _valid_name(n):
                return jsonify({"error": f"invalid name: {n}"}), 400
            unknown_response = _ensure_known_strategy(n)
            if unknown_response is not None:
                return unknown_response

    raw_date_overrides = data.get("date_overrides")
    date_overrides: dict[str, dict[str, str]] | None = None
    if raw_date_overrides is not None:
        if not isinstance(raw_date_overrides, dict):
            return jsonify({"error": "date_overrides must be an object"}), 400
        date_overrides = {}
        for name, payload in raw_date_overrides.items():
            if not _valid_name(name):
                return jsonify({"error": f"invalid name: {name}"}), 400
            unknown_response = _ensure_known_strategy(name)
            if unknown_response is not None:
                return unknown_response
            if not isinstance(payload, dict):
                return jsonify({"error": f"date_overrides[{name}] must be an object"}), 400
            start_time = ""
            end_time = ""
            try:
                start_time = _normalize_backtest_date(payload.get("start_time"))
                end_time = _normalize_backtest_date(payload.get("end_time"))
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
            if start_time and end_time and start_time > end_time:
                return jsonify({"error": f"invalid date range for {name}"}), 400
            if start_time or end_time:
                date_overrides[name] = {}
                if start_time:
                    date_overrides[name]["start_time"] = start_time
                if end_time:
                    date_overrides[name]["end_time"] = end_time

    ok = start_library_backtest(names, date_overrides=date_overrides)
    if not ok:
        log_event(
            "WARNING",
            "backtest_api",
            "Backtest run rejected",
            names=names if names is not None else "all",
            date_override_count=len(date_overrides or {}),
        )
        return jsonify({"error": "no strategies or already running"}), 400
    log_event(
        "INFO",
        "backtest_api",
        "Backtest run accepted",
        names=names if names is not None else "all",
        strategy_count=len(names) if names is not None else None,
        date_override_count=len(date_overrides or {}),
    )
    return jsonify({"status": "started", "progress": get_progress()})


@app.route("/api/backtest/status")
def api_backtest_status():
    return jsonify(get_progress())


# ---- Multi-strategy comparison ----

@app.route("/api/compare")
def api_compare():
    raw = request.args.get("names", "")
    names = [n.strip() for n in raw.split(",") if n.strip()]
    if len(names) < 2:
        return jsonify({"error": "need >=2 names"}), 400
    for n in names:
        if not _valid_name(n):
            return jsonify({"error": f"invalid name: {n}"}), 400

    curves: dict[str, list] = {}
    dates_ref = None
    for name in names:
        nv = get_library_net_value(name)
        if nv is None or "net_value" not in nv:
            continue
        curves[name] = nv["net_value"]
        if dates_ref is None:
            dates_ref = nv.get("dates")

    if not curves:
        return jsonify({"error": "no data"}), 404
    return jsonify({"dates": dates_ref, "curves": curves})


@app.route("/api/v2/compare")
def api_v2_compare():
    raw = request.args.get("names", "")
    names = [n.strip() for n in raw.split(",") if n.strip()]
    if len(names) < 2:
        return jsonify(api_error_payload("need_names", "need at least two strategy names")), 400
    for name in names:
        if not _valid_name(name):
            return jsonify(api_error_payload("invalid_name", "invalid strategy name", detail={"name": name})), 400
    data = compute_enhanced_compare(names)
    if data is None:
        return jsonify(api_error_payload("no_data", "no comparable strategy data")), 404
    return jsonify(api_success_payload(data, meta={"schema": "web.compare.v2"}))


def main():
    port = int(os.environ.get("WEB_PORT", "5000"))
    host = os.environ.get("WEB_HOST", "127.0.0.1")
    debug = os.environ.get("WEB_DEBUG", "0").strip().lower() in ("1", "true")
    print(f"Strategy Library: http://{host}:{port}")
    log_event(
        "INFO",
        "server",
        "Strategy Library server starting",
        host=host,
        port=port,
        debug=debug,
    )
    app.run(host=host, port=port, debug=debug)


if __name__ == "__main__":
    main()
