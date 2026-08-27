"""
Flask Web 服务 — 策略库回测展示系统。

Usage:
    python -m web
    python web/server.py
"""
from __future__ import annotations

import csv
import hashlib
import os
import re
import signal
import subprocess
import sys
from pathlib import Path
from time import perf_counter

from flask import Flask, g, jsonify, render_template, request, send_from_directory, url_for

_project_root = Path(__file__).resolve().parent.parent
_web_root = Path(__file__).resolve().parent
_frontend_root = _web_root / "frontend"
_frontend_dist_root = _frontend_root / "dist"
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from web.admin_routes import admin_api
from web.api_request_support import (
    normalize_client_log_event,
    parse_bounded_int,
    parse_compare_names,
)
from web.backtest_request import (
    BacktestRequestError,
    parse_backtest_submission,
)
from web.domains.factors.routes import create_factor_library_blueprint
from web.frontend_entry import resolve_vue_entry
from web.insights.health import get_library_health
from web.insights.holding_review import compute_library_holding_trade_review
from web.insights.metrics import compute_derived_metrics
from web.insights.strategy_analysis import (
    compute_enhanced_compare,
    compute_library_market_state_analysis,
    compute_library_strategy_analysis,
)
from web.library_catalog import (
    get_library_catalog,
    get_library_catalog_summary,
    get_library_detail,
)
from web.library_curves import (
    get_library_daily_holdings,
    get_library_net_value,
    get_library_trades,
)
from web.library_metadata import (
    BacktestWindowError,
    LIBRARY_ROOT,
    _parse_strategy_config,
)
from web.library_reports import (
    build_library_catalog_csv,
    build_library_export_payload,
    build_strategy_markdown_report,
)
from web.library_summary_views import (
    get_library_daily_holdings_summary,
    get_library_trades_summary,
)
from web.library_runtime import clear_library_cache, start_library_backtest
from web.task_states import get_backtest_progress, is_backtest_running
from web.log_service import get_log_dir, list_log_files, log_event, read_log_tail
from web.library_route_support import (
    library_config_response,
    library_export_response,
    library_json_response,
    library_report_response,
)
from web.request_security import (
    SENSITIVE_API_ENDPOINTS,
    apply_security_response_headers,
    authorize_sensitive_request,
    redact_ini_secrets,
)
from web.shared.routes import DYNAMIC_API_PREFIXES, create_task_blueprint
from web.shared.task_coordinator import ResearchTaskCoordinator
from web.request_lifecycle import (
    configure_cors,
    log_api_error_response,
    log_unhandled_request_exception,
)
from web.response_compression import compress_response
from web.server_runtime import serve_web_app
from web.run_event_service import list_run_event_files, read_run_events_for_web
from web.task_gate import reject_backtest_submission_if_busy

app = Flask(
    __name__,
    template_folder=str(Path(__file__).resolve().parent / "templates"),
)
app.config["MAX_CONTENT_LENGTH"] = 60 * 1024 * 1024
app.register_blueprint(admin_api)
_research_task_coordinator = ResearchTaskCoordinator(_web_root / "data" / "task_state.sqlite3")
app.register_blueprint(create_task_blueprint(_research_task_coordinator))
app.register_blueprint(create_factor_library_blueprint(_web_root))
app.after_request(apply_security_response_headers)


configure_cors(app, os.environ.get("WEB_CORS_ORIGINS"))


@app.after_request
def _compress_browser_response(response):
    if request.blueprint == "admin_api" or request.endpoint in SENSITIVE_API_ENDPOINTS:
        return response
    return compress_response(response, request=request)


@app.after_request
def _disable_dynamic_api_cache(response):
    # Catalog/detail payloads are marked no-store while generations can change.
    # This prevents browser revalidation from hiding a newly published result.
    if request.path.startswith(DYNAMIC_API_PREFIXES):
        response.cache_control.no_store = True
        response.cache_control.max_age = 0
        response.cache_control.must_revalidate = True
        response.headers["Pragma"] = "no-cache"
    return response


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


@app.before_request
def _authorize_sensitive_api_request():
    if request.endpoint in SENSITIVE_API_ENDPOINTS:
        return authorize_sensitive_request()
    return None


@app.after_request
def _log_api_error_response(response):
    return log_api_error_response(response, request=request, event_logger=log_event)


@app.teardown_request
def _log_unhandled_request_exception(exc: BaseException | None) -> None:
    log_unhandled_request_exception(exc, request=request, event_logger=log_event)


def _strategy_dir(name: str) -> Path:
    return LIBRARY_ROOT / name


def _frontend_dev_server_url() -> str:
    return str(os.environ.get("WEB_VUE_DEV_SERVER") or "").strip().rstrip("/")


_PYTHON_PROCESS_NAMES = frozenset(
    {
        "python",
        "python.exe",
        "python3",
        "python3.exe",
        "pythonw.exe",
        "py.exe",
    }
)


def _configured_server_port() -> int | None:
    raw_port = str(os.environ.get("WEB_PORT") or "5000").strip()
    try:
        port = int(raw_port)
    except ValueError:
        return None
    return port if 1 <= port <= 65535 else None


def _startup_command_kwargs(*, capture_output: bool) -> dict[str, object]:
    kwargs: dict[str, object] = {"check": False}
    if capture_output:
        kwargs.update(capture_output=True, text=True)
    else:
        kwargs.update(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if os.name == "nt":
        # Do not open a console window just to inspect or terminate a stale
        # server process on Windows.
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return kwargs


def _run_startup_command(
    command: list[str],
    *,
    capture_output: bool,
):
    try:
        return subprocess.run(
            command,
            **_startup_command_kwargs(capture_output=capture_output),
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _command_stdout(completed: object) -> str:
    output = getattr(completed, "stdout", "") or ""
    if isinstance(output, bytes):
        return output.decode(errors="replace")
    return str(output)


def _endpoint_port(endpoint: str) -> int | None:
    try:
        return int(endpoint.rsplit(":", 1)[-1])
    except (TypeError, ValueError):
        return None


def _parse_netstat_listening_pids(output: str, port: int) -> set[int]:
    pids: set[int] = set()
    for line in output.splitlines():
        columns = line.split()
        if len(columns) < 5:
            continue
        if columns[0].casefold() != "tcp" or columns[3].casefold() != "listening":
            continue
        if _endpoint_port(columns[1]) != port:
            continue
        try:
            pids.add(int(columns[4]))
        except ValueError:
            continue
    return pids


def _parse_ss_listening_pids(output: str, port: int) -> set[int]:
    pids: set[int] = set()
    for line in output.splitlines():
        columns = line.split()
        if not columns:
            continue
        if columns[0].casefold() in {"listen", "listening"}:
            state_index = 0
        elif len(columns) > 1 and columns[1].casefold() in {"listen", "listening"}:
            state_index = 1
        else:
            continue
        local_address_index = state_index + 3
        if len(columns) <= local_address_index:
            continue
        if _endpoint_port(columns[local_address_index]) != port:
            continue
        pids.update(int(pid) for pid in re.findall(r"\bpid=(\d+)\b", line))
    return pids


def _parse_lsof_pids(output: str) -> set[int]:
    pids: set[int] = set()
    for line in output.splitlines():
        try:
            pids.add(int(line.strip()))
        except ValueError:
            continue
    return pids


def _listening_pids_for_port(port: int) -> set[int]:
    if os.name == "nt":
        completed = _run_startup_command(
            ["netstat", "-ano", "-p", "tcp"],
            capture_output=True,
        )
        if completed is None or getattr(completed, "returncode", 1) != 0:
            return set()
        return _parse_netstat_listening_pids(_command_stdout(completed), port)

    completed = _run_startup_command(["ss", "-ltnp"], capture_output=True)
    if completed is not None and getattr(completed, "returncode", 1) == 0:
        pids = _parse_ss_listening_pids(_command_stdout(completed), port)
        if pids:
            return pids

    # Minimal Ubuntu images do not always include ss; lsof is a compatible
    # fallback for discovering the owning PID.
    completed = _run_startup_command(
        ["lsof", "-nP", "-t", f"-iTCP:{port}", "-sTCP:LISTEN"],
        capture_output=True,
    )
    if completed is None or getattr(completed, "returncode", 1) != 0:
        return set()
    return _parse_lsof_pids(_command_stdout(completed))


def _is_web_server_command_line(command_line: str) -> bool:
    command_line = " ".join(str(command_line or "").split())
    if not command_line:
        return False
    executable = command_line.split(maxsplit=1)[0].strip('"')
    executable_name = re.split(r"[/\\]", executable)[-1].casefold()
    if executable_name not in _PYTHON_PROCESS_NAMES and not re.fullmatch(
        r"python(?:\d+(?:\.\d+)*)?",
        executable_name,
    ):
        return False
    return bool(
        re.search(r"(?:^|\s)-m\s+web(?:\s|$)", command_line, flags=re.IGNORECASE)
        or re.search(r"(?:^|[/\\\s])server\.py(?:\s|$)", command_line, flags=re.IGNORECASE)
    )


def _is_windows_python_server(pid: int) -> bool:
    completed = _run_startup_command(
        ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
        capture_output=True,
    )
    if completed is None or getattr(completed, "returncode", 1) != 0:
        return False
    for row in csv.reader(_command_stdout(completed).splitlines()):
        if len(row) < 2:
            continue
        try:
            listed_pid = int(row[1].strip())
        except ValueError:
            continue
        if listed_pid == pid:
            if row[0].strip().casefold() not in _PYTHON_PROCESS_NAMES:
                return False
            command_line = _run_startup_command(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    f"(Get-CimInstance Win32_Process -Filter 'ProcessId = {pid}').CommandLine",
                ],
                capture_output=True,
            )
            if command_line is None or getattr(command_line, "returncode", 1) != 0:
                return False
            return _is_web_server_command_line(_command_stdout(command_line))
    return False


def _is_posix_python_server(pid: int) -> bool:
    completed = _run_startup_command(
        ["ps", "-p", str(pid), "-o", "comm=", "-o", "args="],
        capture_output=True,
    )
    if completed is None or getattr(completed, "returncode", 1) != 0:
        return False
    command_line = " ".join(_command_stdout(completed).split())
    if not command_line:
        return False
    return _is_web_server_command_line(command_line)


def _terminate_stale_server_process(pid: int) -> bool:
    if os.name == "nt":
        completed = _run_startup_command(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=False,
        )
        return completed is not None and getattr(completed, "returncode", 1) == 0

    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        return True
    except (PermissionError, OSError):
        return False
    return True


def _cleanup_stale_server_processes() -> tuple[int, ...]:
    """Remove old Python web listeners on the configured port before startup."""
    if os.name not in {"nt", "posix"}:
        return ()
    port = _configured_server_port()
    if port is None:
        return ()

    current_pid = os.getpid()
    cleaned: list[int] = []
    for pid in sorted(_listening_pids_for_port(port)):
        if pid == current_pid:
            continue
        is_server = (
            _is_windows_python_server(pid)
            if os.name == "nt"
            else _is_posix_python_server(pid)
        )
        if is_server and _terminate_stale_server_process(pid):
            cleaned.append(pid)
    return tuple(cleaned)


def _resolve_vue_entry() -> dict[str, object] | None:
    return resolve_vue_entry(
        frontend_dist_root=_frontend_dist_root,
        dev_server=_frontend_dev_server_url(),
        asset_url=lambda filename: url_for("frontend_asset", filename=filename),
    )


def _render_frontend_entry():
    bundle = _resolve_vue_entry()
    if bundle is None:
        g.web_frontend_mode = "prod"
        return "frontend build not found", 503
    g.web_frontend_mode = str(bundle.get("mode") or "prod")
    return render_template("index.html", frontend_bundle=bundle)


@app.route("/")
@app.route("/strategies")
@app.route("/strategies/")
@app.route("/factors")
@app.route("/factors/")
def index():
    return _render_frontend_entry()


@app.route("/strategies/compare")
@app.route("/strategies/compare/")
@app.route("/factors/compare")
@app.route("/factors/compare/")
def research_compare():
    return _render_frontend_entry()


@app.route("/strategies/<name>")
@app.route("/strategies/<name>/")
@app.route("/factors/<name>")
@app.route("/factors/<name>/")
def research_detail(name: str):
    if not _valid_name(name):
        return "invalid name", 400
    return _render_frontend_entry()


@app.route("/admin")
@app.route("/admin/")
def admin_page():
    return _render_frontend_entry()


@app.route("/__frontend/<path:filename>")
def frontend_asset(filename: str):
    if not _frontend_dist_root.is_dir():
        return "frontend build not found", 404
    is_hashed_asset = filename.startswith("assets/")
    response = send_from_directory(
        _frontend_dist_root,
        filename,
        max_age=31_536_000 if is_hashed_asset else None,
    )
    if is_hashed_asset:
        response.cache_control.public = True
        response.cache_control.max_age = 31_536_000
        response.cache_control.immutable = True

    # send_file responses use direct passthrough by default. Materializing these
    # bounded build artifacts lets the shared response compressor handle them.
    response.direct_passthrough = False
    return response


# ---- 策略库列表 ----

@app.route("/api/strategies")
@app.route("/api/library")
def api_library():
    response = jsonify(get_library_catalog_summary())
    response.set_etag(hashlib.sha256(response.get_data()).hexdigest())
    response.cache_control.private = True
    response.cache_control.max_age = 0
    response.cache_control.must_revalidate = True
    return response


@app.route("/api/strategies/health")
@app.route("/api/library/health")
def api_library_health():
    return jsonify(get_library_health())


@app.route("/api/strategies/export")
@app.route("/api/library/export")
def api_library_export():
    return library_export_response(
        request.args.get("format"),
        build_csv=build_library_catalog_csv,
        build_json=build_library_export_payload,
    )


# ---- 单策略数据 ----

@app.route("/api/strategies/<name>/detail")
@app.route("/api/library/<name>/detail")
def api_library_detail(name: str):
    return library_json_response(
        name, valid_name=_valid_name, loader=get_library_detail, missing_error="not found"
    )


@app.route("/api/strategies/<name>/net_value")
@app.route("/api/library/<name>/net_value")
def api_library_net_value(name: str):
    return library_json_response(
        name,
        valid_name=_valid_name,
        loader=get_library_net_value,
        missing_error="no data",
    )


@app.route("/api/strategies/<name>/trades/records")
@app.route("/api/library/<name>/trades/records")
def api_library_trade_records(name: str):
    return library_json_response(
        name, valid_name=_valid_name, loader=get_library_trades, missing_error="no data"
    )


@app.route("/api/strategies/<name>/trades/summary")
@app.route("/api/library/<name>/trades/summary")
def api_library_trades_summary(name: str):
    return library_json_response(
        name,
        valid_name=_valid_name,
        loader=get_library_trades_summary,
        missing_error="no data",
    )


@app.route("/api/strategies/<name>/holdings/history")
@app.route("/api/library/<name>/holdings/history")
def api_library_holdings_history(name: str):
    return library_json_response(
        name,
        valid_name=_valid_name,
        loader=get_library_daily_holdings,
        missing_error="no data",
    )


@app.route("/api/strategies/<name>/holdings/summary")
@app.route("/api/library/<name>/holdings/summary")
def api_library_holdings_summary(name: str):
    return library_json_response(
        name,
        valid_name=_valid_name,
        loader=get_library_daily_holdings_summary,
        missing_error="no data",
    )


@app.route("/api/strategies/<name>/metrics")
@app.route("/api/library/<name>/metrics")
def api_library_metrics(name: str):
    return library_json_response(
        name, valid_name=_valid_name, loader=compute_derived_metrics, missing_error="no data"
    )


@app.route("/api/strategies/<name>/analysis")
@app.route("/api/library/<name>/analysis")
def api_library_analysis(name: str):
    return library_json_response(
        name,
        valid_name=_valid_name,
        loader=compute_library_strategy_analysis,
        missing_error="no data",
    )


@app.route("/api/strategies/<name>/market_states")
@app.route("/api/library/<name>/market_states")
def api_library_market_states(name: str):
    return library_json_response(
        name,
        valid_name=_valid_name,
        loader=compute_library_market_state_analysis,
        missing_error="no data",
    )


@app.route("/api/strategies/<name>/review")
@app.route("/api/library/<name>/review")
def api_library_holding_trade_review(name: str):
    return library_json_response(
        name,
        valid_name=_valid_name,
        loader=compute_library_holding_trade_review,
        missing_error="no data",
    )


@app.route("/api/strategies/<name>/report")
@app.route("/api/library/<name>/report")
def api_library_report(name: str):
    return library_report_response(
        name,
        valid_name=_valid_name,
        loader=build_strategy_markdown_report,
        response_format=request.args.get("format"),
    )


@app.route("/api/strategies/<name>/cache", methods=["DELETE"])
@app.route("/api/library/<name>/cache", methods=["DELETE"])
def api_library_clear_cache(name: str):
    if not _valid_name(name):
        return jsonify({"error": "invalid name"}), 400
    ok = clear_library_cache(name)
    return jsonify({"cleared": ok})


@app.route("/api/strategies/<name>/config")
@app.route("/api/library/<name>/config")
def api_library_config_ini(name: str):
    """返回策略目录下的 config.ini 原文。"""
    return library_config_response(
        name,
        valid_name=_valid_name,
        library_root=LIBRARY_ROOT,
        redact=redact_ini_secrets,
    )


# ---- 日志服务 ----

@app.route("/api/logs")
def api_logs():
    try:
        limit = parse_bounded_int(request.args.get("limit", "50"), label="limit")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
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
        lines = parse_bounded_int(request.args.get("lines", "200"), label="lines")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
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
    try:
        message, level, event, page, fields = normalize_client_log_event(data)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    log_event(
        level,
        "client",
        message,
        event=event,
        page=page,
        fields=fields,
    )
    return jsonify({"ok": True})


@app.route("/api/run_events")
def api_run_events():
    try:
        limit = parse_bounded_int(request.args.get("limit", "50"), label="limit")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    files = list_run_event_files(limit=limit)
    latest = files[-1]["run_id"] if files else ""
    return jsonify({"files": files, "latest": latest})


@app.route("/api/run_events/<run_id>")
def api_run_events_detail(run_id: str):
    try:
        lines = parse_bounded_int(request.args.get("lines", "200"), label="lines")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    try:
        payload = read_run_events_for_web(run_id, lines=lines)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except FileNotFoundError:
        return jsonify({"error": "run events not found"}), 404
    return jsonify(payload)


@app.route("/api/backtest/run", methods=["POST"])
def api_backtest_run():
    busy_response = reject_backtest_submission_if_busy(backtest_running=is_backtest_running())
    if busy_response is not None:
        return busy_response

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "payload must be a JSON object"}), 400
    try:
        names, date_overrides = parse_backtest_submission(
            data,
            valid_name=_valid_name,
            known_names=_library_name_set,
            strategy_config=lambda name: _parse_strategy_config(
                _strategy_dir(name) / "config.ini"
            ),
        )
    except BacktestRequestError as exc:
        return jsonify({"error": str(exc)}), exc.status_code

    try:
        ok = start_library_backtest(names, date_overrides=date_overrides)
    except BacktestWindowError as exc:
        log_event(
            "WARNING",
            "backtest_api",
            "Backtest run rejected because the date window is invalid",
            names=names,
            error=str(exc),
        )
        return jsonify({"error": str(exc)}), exc.status_code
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
    return jsonify({"status": "started", "progress": get_backtest_progress()})


@app.route("/api/backtest/status")
def api_backtest_status():
    return jsonify(get_backtest_progress())


# ---- Multi-strategy comparison ----


def _comparison_api_response(payload: dict[str, object] | None):
    if not isinstance(payload, dict):
        return jsonify({"error": "no data"}), 404
    usable_names = payload.get("names")
    if not isinstance(usable_names, list) or len(usable_names) < 2:
        error_payload = dict(payload)
        error_payload["error"] = "at least 2 valid curves required"
        return jsonify(error_payload), 404
    return jsonify(payload)


@app.route("/api/strategies/compare/enhanced")
@app.route("/api/compare/enhanced")
def api_compare_enhanced():
    try:
        names = parse_compare_names(request.args.get("names", ""), valid_name=_valid_name)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    data = compute_enhanced_compare(names)
    return _comparison_api_response(data)


def main():
    _cleanup_stale_server_processes()
    serve_web_app(app, event_logger=log_event)


if __name__ == "__main__":
    main()
