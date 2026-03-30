"""[可选基础设施] Web服务器 - 提供AI策略Agent的Web前端

警告: 本模块属于可选的Web基础设施，需要额外依赖(Flask, Jinja2等)
     如不需要Web UI，无需导入此模块

核心AI功能请参考: ai.IterationEngine, ai.StrategyGenerator等
详见: docs/ai/AI_ARCHITECTURE.md
"""

from __future__ import annotations

import ipaddress
import os
import re
import sys
import threading
import secrets
from collections import deque
from datetime import datetime, timedelta
from time import perf_counter
from pathlib import Path
from functools import wraps
from typing import Optional
from urllib.parse import urlparse

from flask import (
    Flask,
    abort,
    g,
    jsonify,
    redirect,
    request,
    session,
    url_for,
)

REPO_ROOT = Path(__file__).resolve().parents[1]

from config import get_config
from core.runtime_layout import get_ai_frontend_dist_root

from .logger import get_logger
from .strategy_generator import StrategyGenerator
from .client_factory import build_llm_client
from .auth_system import get_auth_system
from .strategy_security import (
    validate_strategy_code_security as _core_validate_strategy_code_security,
    validate_strategy_path_security as _core_validate_strategy_path_security,
)
from .user_management import (
    UserRole,
    FeatureManager,
    FeatureType,
    get_call_limiter,
)
from .web_models import JobRecord, JobState
from .web_generation import (
    run_generation as _run_generation_impl,
    run_generation_basic as _run_generation_basic_impl,
    run_generation_optimize as _run_generation_optimize_impl,
)
from .web_jobs import (
    WebJobRuntime,
    run_backtest_job as _run_backtest_job_impl,
    run_vip_job as _run_vip_job_impl,
)
from .web_routes_jobs import (
    WebJobsRoutesRuntime,
    api_backtest_handler as _api_backtest_handler,
    api_job_download_handler as _api_job_download_handler,
    api_job_results_handler as _api_job_results_handler,
    api_job_status_handler as _api_job_status_handler,
    api_status_handler as _api_status_handler,
    api_vip_start_handler as _api_vip_start_handler,
)
from .web_routes_pages import (
    WebPagesRoutesRuntime,
    index_handler as _index_handler,
    login_handler as _login_handler,
    logout_handler as _logout_handler,
    serve_frontend_assets_handler as _serve_frontend_assets_handler,
    serve_frontend_css_handler as _serve_frontend_css_handler,
    serve_frontend_handler as _serve_frontend_handler,
    serve_frontend_routes_handler as _serve_frontend_routes_handler,
)
from .web_routes_strategy import (
    WebStrategyRoutesRuntime,
    generate_strategy_handler as _generate_strategy_handler,
    optimize_handler as _optimize_handler,
    stock_kline_handler as _stock_kline_handler,
)
from .web_templates import LOGIN_TEMPLATE
from .web_results import (
    build_results_payload as _build_results_payload,
    finalize_job_outputs as _finalize_job_outputs,
)
from .web_utils import (
    clamp_int as _clamp_int,
    goal_to_constraints as _goal_to_constraints,
    get_user_output_root as _get_user_output_root,
    is_under as _is_under,
    normalize_date as _normalize_date,
    normalize_percent_target as _normalize_percent_target,
    parse_int_with_default as _parse_int_with_default,
    parse_json_from_text as _parse_json_from_text,
    resolve_existing_strategy_path as _resolve_existing_strategy_path,
    safe_strategy_name as _safe_strategy_name,
    with_ai_stats_env as _with_ai_stats_env,
    with_user_output_env as _with_user_output_env,
)

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False

# Session配置
app.secret_key = secrets.token_hex(32)
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=24)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = str(os.environ.get("WEB_COOKIE_SECURE", "")).strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

FRONTEND_DIST_DIR = get_ai_frontend_dist_root(repo_root=REPO_ROOT)

WEB_LOGGER = get_logger("ai_web")


@app.before_request
def _access_log_start() -> None:
    g._req_start = perf_counter()


def _forbidden_request(error_code: str):
    if request.path.startswith("/api/"):
        return jsonify({"ok": False, "error": error_code}), 403
    return "forbidden", 403


def _csrf_token_from_request() -> str:
    token = request.headers.get("X-CSRF-Token", "").strip()
    if token:
        return token
    if request.form:
        return str(request.form.get("csrf_token", "")).strip()
    return ""


def _is_csrf_exempt_path(path: str) -> bool:
    return path == "/login"


@app.before_request
def _same_origin_guard():
    """
    对状态变更请求做同源校验，降低 CSRF 风险。
    """
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return None
    if _is_csrf_exempt_path(request.path):
        return None

    origin = request.headers.get("Origin", "").strip()
    referer = request.headers.get("Referer", "").strip()
    if origin and not _same_origin(origin):
        return _forbidden_request("forbidden_origin")
    if (not origin) and referer and not _same_origin(referer):
        return _forbidden_request("forbidden_origin")
    if (not origin) and (not referer):
        return _forbidden_request("forbidden_origin")

    if request.path == "/logout":
        expected = str(session.get("csrf_token", "")).strip()
        provided = _csrf_token_from_request()
        if not expected or not provided or not secrets.compare_digest(expected, provided):
            return _forbidden_request("invalid_csrf_token")
    return None


@app.after_request
def _access_log_finish(response):
    try:
        start = getattr(g, "_req_start", None)
        ms = (perf_counter() - start) * 1000.0 if start is not None else -1.0
        remote = _client_ip()
        user_id = session.get("user_id") if "user_id" in session else ""
        role = session.get("role") if "role" in session else ""
        query_keys = ",".join(sorted(request.args.keys()))
        query_part = f" query_keys={query_keys}" if query_keys else ""
        size_part = f" bytes={int(request.content_length)}" if request.content_length is not None else ""
        user_part = f" user_id={user_id} role={role}" if (user_id or role) else ""
        WEB_LOGGER.info(
            "access method=%s path=%s status=%s ms=%.2f%s%s ip=%s%s",
            request.method,
            request.path,
            response.status_code,
            ms,
            query_part,
            size_part,
            remote,
            user_part,
        )
    except Exception:
        pass
    return response

# 全局状态
current_job = None
job_results = None
job_error = None
JOB_STORE: dict[str, JobRecord] = {}
JOB_LOCK = threading.Lock()
CONFIG_LOCK = threading.Lock()
USER_LAST_STRATEGY: dict[str, dict] = {}
USER_LAST_JOB: dict[str, str] = {}

# 登录防暴力破解（按来源IP限制）
LOGIN_MAX_ATTEMPTS = max(3, int(os.environ.get("WEB_LOGIN_MAX_ATTEMPTS", "10")))
LOGIN_WINDOW_MINUTES = max(1, int(os.environ.get("WEB_LOGIN_WINDOW_MINUTES", "10")))
LOGIN_WINDOW = timedelta(minutes=LOGIN_WINDOW_MINUTES)
LOGIN_ATTEMPTS: dict[str, deque[datetime]] = {}
LOGIN_LOCK = threading.Lock()

# 作业内存保留策略
JOB_RETENTION_HOURS = max(1, int(os.environ.get("WEB_JOB_RETENTION_HOURS", "24")))
JOB_MAX_RECORDS = max(100, int(os.environ.get("WEB_JOB_MAX_RECORDS", "500")))

# 反向代理/来源IP
WEB_TRUST_PROXY = str(os.environ.get("WEB_TRUST_PROXY", "")).strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
_TRUSTED_PROXIES_RAW = str(
    os.environ.get("WEB_TRUSTED_PROXIES", "127.0.0.1/32,::1/128"),
).strip()

# VIP任务资源上限（防止单任务占用过多资源）
WEB_VIP_MAX_ITERS_LIMIT = max(1, int(os.environ.get("WEB_VIP_MAX_ITERS_LIMIT", "20")))
WEB_VIP_CANDIDATE_COUNT_LIMIT = max(1, int(os.environ.get("WEB_VIP_CANDIDATE_COUNT_LIMIT", "8")))
WEB_VIP_GEN_WORKERS_LIMIT = max(1, int(os.environ.get("WEB_VIP_GEN_WORKERS_LIMIT", "4")))

_SYMBOL_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.]{0,31}$")


# ==================== 权限装饰器 ====================


def _parse_session_role(raw_role: object) -> UserRole:
    try:
        return UserRole(str(raw_role or "user"))
    except Exception:
        return UserRole.USER


def _session_effective_role() -> UserRole:
    role = _parse_session_role(session.get("role", "user"))
    if role != UserRole.VIP:
        return role

    vip_until_raw = session.get("vip_until")
    if not vip_until_raw:
        return role
    try:
        vip_until = datetime.fromisoformat(str(vip_until_raw))
    except Exception:
        return UserRole.USER
    return role if datetime.now() < vip_until else UserRole.USER


def _parse_trusted_proxy_networks(raw: str) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for item in str(raw or "").split(","):
        token = item.strip()
        if not token:
            continue
        try:
            networks.append(ipaddress.ip_network(token, strict=False))
        except Exception:
            WEB_LOGGER.warning("invalid trusted proxy network ignored: %s", token)
    return tuple(networks)


TRUSTED_PROXY_NETWORKS = _parse_trusted_proxy_networks(_TRUSTED_PROXIES_RAW)


def _ip_in_trusted_proxy_networks(ip_raw: str) -> bool:
    if not TRUSTED_PROXY_NETWORKS:
        return False
    try:
        ip_obj = ipaddress.ip_address(str(ip_raw or "").strip())
    except Exception:
        return False
    return any(ip_obj in net for net in TRUSTED_PROXY_NETWORKS)


def _normalize_forwarded_ip(raw: str) -> str:
    token = str(raw or "").strip()
    if not token:
        return ""
    try:
        ip_obj = ipaddress.ip_address(token)
    except Exception:
        return ""
    return str(ip_obj)


def _client_ip() -> str:
    remote = _normalize_forwarded_ip(request.remote_addr or "")
    if not remote:
        remote = "unknown"
    if not WEB_TRUST_PROXY:
        return remote
    if not _ip_in_trusted_proxy_networks(remote):
        return remote

    forwarded = request.headers.get("X-Forwarded-For", "").strip()
    if not forwarded:
        return remote
    first_ip = forwarded.split(",")[0].strip()
    forwarded_ip = _normalize_forwarded_ip(first_ip)
    return forwarded_ip or remote


def _login_rate_limited(ip: str) -> bool:
    now = datetime.now()
    with LOGIN_LOCK:
        bucket = LOGIN_ATTEMPTS.setdefault(ip, deque())
        while bucket and (now - bucket[0]) > LOGIN_WINDOW:
            bucket.popleft()
        return len(bucket) >= LOGIN_MAX_ATTEMPTS


def _record_login_failure(ip: str) -> None:
    now = datetime.now()
    with LOGIN_LOCK:
        bucket = LOGIN_ATTEMPTS.setdefault(ip, deque())
        while bucket and (now - bucket[0]) > LOGIN_WINDOW:
            bucket.popleft()
        bucket.append(now)


def _clear_login_failures(ip: str) -> None:
    with LOGIN_LOCK:
        LOGIN_ATTEMPTS.pop(ip, None)


def _same_origin(url: str) -> bool:
    if not url:
        return True
    try:
        got = urlparse(url)
        expected = urlparse(request.host_url)
    except Exception:
        return False
    return got.scheme == expected.scheme and got.netloc == expected.netloc


def _sanitize_symbol_code(raw: str) -> str:
    code = str(raw or "").strip().upper()
    if not _SYMBOL_CODE_RE.fullmatch(code):
        raise ValueError("symbol_code_invalid")
    return code


def _is_builtin_strategy_path(path: Path) -> bool:
    builtin_root = (Path("strategies") / "builtin").resolve()
    return _is_under(path, builtin_root)


def _validate_strategy_code_security(code: str, *, source: str) -> None:
    _core_validate_strategy_code_security(code, source=source)


def _validate_strategy_path_security(path: Path) -> None:
    p = Path(path).resolve()
    # builtin 策略视为受信任发布内容；用户侧策略执行前必须过静态安全校验
    if _is_builtin_strategy_path(p):
        return
    _core_validate_strategy_path_security(p)


def _prune_jobs_locked() -> None:
    now = datetime.now()
    cutoff = now - timedelta(hours=JOB_RETENTION_HOURS)

    for job_id, job in list(JOB_STORE.items()):
        if job.ended_at and job.ended_at < cutoff:
            JOB_STORE.pop(job_id, None)

    if len(JOB_STORE) > JOB_MAX_RECORDS:
        ended_jobs = [
            (jid, j)
            for jid, j in JOB_STORE.items()
            if j.ended_at is not None
        ]
        ended_jobs.sort(key=lambda x: x[1].ended_at or x[1].created_at)
        overflow = len(JOB_STORE) - JOB_MAX_RECORDS
        for jid, _job in ended_jobs[:overflow]:
            JOB_STORE.pop(jid, None)

    for user_id, jid in list(USER_LAST_JOB.items()):
        if jid not in JOB_STORE:
            USER_LAST_JOB.pop(user_id, None)


def _build_legacy_status_payload(job: JobRecord) -> dict:
    status_map = {
        "queued": "running",
        "running": "running",
        "done": "completed",
        "error": "error",
    }
    mapped_status = status_map.get(job.status, "running")

    progress = job.progress if isinstance(job.progress, dict) else {}
    overall_progress = progress.get("overall_progress")
    try:
        pct = int(float(overall_progress) * 100.0)
        pct = max(0, min(100, pct))
        current_iter = pct
        max_iters = 100
    except Exception:
        current_iter = 1 if mapped_status == "completed" else 0
        max_iters = 1

    log_tail = list(job.log_tail)[-50:]
    log_lines = [
        {"seq": idx + 1, "message": str(msg), "type": "info"}
        for idx, msg in enumerate(log_tail)
    ]

    job_results = None
    if mapped_status == "completed":
        if job.result_payload is None:
            try:
                job.result_payload = _build_results_payload(job)
            except Exception:
                WEB_LOGGER.exception("build results payload failed for legacy status: job_id=%s", job.job_id)
                job.result_payload = {}

        if isinstance(job.result_payload, dict):
            result = dict(job.result_payload)
            result.setdefault("success", True)
            if "best_metrics" not in result:
                perf = result.get("performance")
                if isinstance(perf, dict):
                    result["best_metrics"] = {
                        "cum_return": perf.get("total_return"),
                        "max_drawdown": perf.get("max_drawdown"),
                        "sharpe_ratio": perf.get("sharpe_ratio"),
                    }
            if "final_strategy_code" not in result:
                strategy_path = job.files.get("strategy.py")
                if strategy_path and Path(strategy_path).exists():
                    try:
                        result["final_strategy_code"] = Path(strategy_path).read_text(encoding="utf-8")
                    except Exception:
                        pass
            job_results = result

    return {
        "job_status": {
            "status": mapped_status,
            "current_iter": current_iter,
            "max_iters": max_iters,
            "log_lines": log_lines,
        },
        "job_results": job_results,
        "job_error": job.error if mapped_status == "error" else None,
    }


def _is_session_user_active() -> bool:
    user_id = str(session.get("user_id", "")).strip()
    if not user_id:
        return False
    try:
        return get_auth_system().is_user_active(user_id)
    except Exception:
        return False


def require_login(f):
    """登录装饰器 - 检查用户是否已登录"""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        if not _is_session_user_active():
            session.clear()
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


def require_vip(f):
    """VIP权限装饰器 - 检查用户是否为VIP"""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        if not _is_session_user_active():
            session.clear()
            return redirect(url_for("login"))

        user_role = _session_effective_role()
        if user_role not in (UserRole.VIP, UserRole.ADMIN):
            return "权限不足，需要VIP会员", 403

        return f(*args, **kwargs)
    return wrapper


# ==================== Helper Utilities ====================

def _log_web(message: str, log_type: str = "info") -> None:
    if log_type == "error":
        WEB_LOGGER.error(message)
    elif log_type == "warning":
        WEB_LOGGER.warning(message)
    else:
        WEB_LOGGER.info(message)


def _append_job_log(job: JobRecord, message: str, log_type: str = "info") -> None:
    job.log_tail.append(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")
    prefix = f"job_id={job.job_id} user_id={job.user_id} "
    _log_web(prefix + message, log_type=log_type)


def _build_llm_client():
    cfg = get_config()
    return build_llm_client(cfg.ai)


def _build_qwen_client():
    # 兼容旧调用名称
    return _build_llm_client()


def _build_strategy_generator() -> StrategyGenerator:
    cfg = get_config()
    client = _build_llm_client()
    return StrategyGenerator(
        client,
        Path("strategies/templates/template.py"),
        temperature=cfg.ai.temperature,
        max_tokens=cfg.ai.max_tokens,
    )


_WEB_JOB_RUNTIME = WebJobRuntime(
    job_store=JOB_STORE,
    job_lock=JOB_LOCK,
    config_lock=CONFIG_LOCK,
    user_last_strategy=USER_LAST_STRATEGY,
    vip_max_iters_limit=WEB_VIP_MAX_ITERS_LIMIT,
    vip_candidate_count_limit=WEB_VIP_CANDIDATE_COUNT_LIMIT,
    vip_gen_workers_limit=WEB_VIP_GEN_WORKERS_LIMIT,
    append_job_log=_append_job_log,
    web_logger=WEB_LOGGER,
    build_strategy_generator=_build_strategy_generator,
    build_llm_client=_build_llm_client,
    validate_strategy_code_security=lambda code: _validate_strategy_code_security(
        code, source="generated_backtest_strategy"
    ),
    validate_strategy_path_security=_validate_strategy_path_security,
    normalize_date=_normalize_date,
    parse_int_with_default=_parse_int_with_default,
    clamp_int=_clamp_int,
    goal_to_constraints=_goal_to_constraints,
    resolve_existing_strategy_path=_resolve_existing_strategy_path,
    get_user_output_root=_get_user_output_root,
    with_user_output_env=_with_user_output_env,
    with_ai_stats_env=_with_ai_stats_env,
    finalize_job_outputs=_finalize_job_outputs,
)

_WEB_JOBS_ROUTES_RUNTIME = WebJobsRoutesRuntime(
    feature_manager=FeatureManager,
    feature_type=FeatureType,
    user_role_enum=UserRole,
    get_call_limiter=get_call_limiter,
    job_store=JOB_STORE,
    job_lock=JOB_LOCK,
    user_last_job=USER_LAST_JOB,
    prune_jobs_locked=_prune_jobs_locked,
    get_user_output_root=_get_user_output_root,
    run_backtest_job=lambda job_id, user_id, data: _run_backtest_job(job_id, user_id, data),
    run_vip_job=lambda job_id, user_id, data: _run_vip_job(job_id, user_id, data),
    build_results_payload=_build_results_payload,
    build_legacy_status_payload=_build_legacy_status_payload,
)

_WEB_STRATEGY_ROUTES_RUNTIME = WebStrategyRoutesRuntime(
    feature_manager=FeatureManager,
    feature_type=FeatureType,
    user_role_enum=UserRole,
    get_call_limiter=get_call_limiter,
    get_user_output_root=_get_user_output_root,
    safe_strategy_name=_safe_strategy_name,
    build_strategy_generator=_build_strategy_generator,
    validate_strategy_code_security=lambda code, source: _validate_strategy_code_security(
        code, source=source
    ),
    web_logger=WEB_LOGGER,
    user_last_strategy=USER_LAST_STRATEGY,
    config_lock=CONFIG_LOCK,
    with_user_output_env=_with_user_output_env,
    get_config=get_config,
    normalize_date=_normalize_date,
    sanitize_symbol_code=_sanitize_symbol_code,
    normalize_percent_target=_normalize_percent_target,
    parse_json_from_text=_parse_json_from_text,
    build_llm_client=_build_llm_client,
)

_WEB_PAGES_ROUTES_RUNTIME = WebPagesRoutesRuntime(
    frontend_dist_dir=FRONTEND_DIST_DIR,
    login_template=LOGIN_TEMPLATE,
    get_auth_system=get_auth_system,
    client_ip=_client_ip,
    login_rate_limited=_login_rate_limited,
    record_login_failure=_record_login_failure,
    clear_login_failures=_clear_login_failures,
    build_csrf_token=lambda: secrets.token_urlsafe(24),
)

# ==================== API 端点 ====================


@app.route("/")
def index():
    """首页 - 重定向到登录或仪表板"""
    return _index_handler(
        session_data=session,
        login_endpoint="login",
        runtime=_WEB_PAGES_ROUTES_RUNTIME,
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    """登录页面和处理"""
    return _login_handler(
        method=request.method,
        session_data=session,
        form_data=request.form or {},
        dashboard_endpoint="dashboard",
        runtime=_WEB_PAGES_ROUTES_RUNTIME,
    )


@app.route("/logout", methods=["POST"])
def logout():
    """登出"""
    return _logout_handler(session_data=session, login_endpoint="login")


@app.route("/dashboard")
@require_login
def dashboard():
    """用户仪表板"""
    return redirect(url_for("serve_frontend"))


@app.route("/generate")
@require_login
def generate_page():
    """策略生成页面 - 所有登录用户可用"""
    return redirect(url_for("serve_frontend"))


@app.route("/optimize")
@require_vip
def optimize_page():
    """VIP优化页面"""
    return redirect(url_for("serve_frontend"))


@app.route("/assets/<path:filename>")
def serve_frontend_assets(filename: str):
    return _serve_frontend_assets_handler(
        filename=filename,
        runtime=_WEB_PAGES_ROUTES_RUNTIME,
    )


@app.route("/index.css")
def serve_frontend_css():
    return _serve_frontend_css_handler(runtime=_WEB_PAGES_ROUTES_RUNTIME)


@app.route("/app")
@require_login
def serve_frontend():
    return _serve_frontend_handler(runtime=_WEB_PAGES_ROUTES_RUNTIME)


@app.route("/<path:path>")
def serve_frontend_routes(path: str):
    if path.startswith("api/") or path in {"login", "logout"}:
        abort(404)
    if "user_id" not in session:
        return redirect(url_for("login"))
    return _serve_frontend_routes_handler(
        path=path,
        runtime=_WEB_PAGES_ROUTES_RUNTIME,
    )


@app.route("/api/user/info", methods=["GET"])
@require_login
def api_user_info():
    """获取用户信息API"""
    user_role = _session_effective_role()
    limiter = get_call_limiter()

    # 获取各功能剩余次数
    remaining_calls = {}
    for feature_type in FeatureType:
        if FeatureManager.has_feature(user_role, feature_type):
            remaining = limiter.get_remaining_calls(session["user_id"], feature_type)
            if remaining is not None:
                remaining_calls[feature_type.value] = remaining

    return jsonify({
        "user_id": session.get("user_id"),
        "username": session.get("username"),
        "role": user_role.value,
        "vip_until": session.get("vip_until"),
        "csrf_token": session.get("csrf_token"),
        "remaining_calls": remaining_calls,
        "features": [f.type.value for f in FeatureManager.get_user_features(user_role)],
    })


@app.route("/api/health", methods=["GET"])
def api_health():
    return jsonify({"ok": True})



@app.route("/api/generate", methods=["POST"])
def generate_strategy():
    """AI策略生成API（供新前端使用）"""
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401

    user_id = session["user_id"]
    user_role = _session_effective_role()
    data = request.get_json(silent=True) or {}
    return _generate_strategy_handler(
        user_id=user_id,
        user_role=user_role,
        data=data,
        runtime=_WEB_STRATEGY_ROUTES_RUNTIME,
    )


@app.route("/api/backtest", methods=["POST"])
def api_backtest():
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401

    user_id = session["user_id"]
    user_role = _session_effective_role()
    data = request.get_json(silent=True) or {}
    return _api_backtest_handler(
        user_id=user_id,
        user_role=user_role,
        data=data,
        runtime=_WEB_JOBS_ROUTES_RUNTIME,
    )


@app.route("/api/jobs/<job_id>", methods=["GET"])
def api_job_status(job_id: str):
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401

    user_id = session["user_id"]
    return _api_job_status_handler(user_id=user_id, job_id=job_id, runtime=_WEB_JOBS_ROUTES_RUNTIME)


@app.route("/api/jobs/<job_id>/results", methods=["GET"])
def api_job_results(job_id: str):
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401

    user_id = session["user_id"]
    return _api_job_results_handler(user_id=user_id, job_id=job_id, runtime=_WEB_JOBS_ROUTES_RUNTIME)


@app.route("/api/jobs/<job_id>/download/<path:filename>", methods=["GET"])
def api_job_download(job_id: str, filename: str):
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401

    user_id = session["user_id"]
    return _api_job_download_handler(
        user_id=user_id,
        job_id=job_id,
        filename=filename,
        runtime=_WEB_JOBS_ROUTES_RUNTIME,
    )


@app.route("/api/stock/<stock_code>/kline", methods=["GET"])
def api_stock_kline(stock_code: str):
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401
    user_id = session["user_id"]
    return _stock_kline_handler(
        user_id=user_id,
        stock_code=stock_code,
        query_args=request.args or {},
        runtime=_WEB_STRATEGY_ROUTES_RUNTIME,
    )


@app.route("/api/optimize", methods=["POST"])
def api_optimize():
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401

    user_id = session["user_id"]
    user_role = _session_effective_role()

    data = request.get_json(silent=True) or {}
    return _optimize_handler(
        user_id=user_id,
        user_role=user_role,
        data=data,
        runtime=_WEB_STRATEGY_ROUTES_RUNTIME,
    )


@app.route("/api/vip/start", methods=["POST"])
def api_vip_start():
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401

    user_id = session["user_id"]
    user_role = _session_effective_role()

    data = request.get_json(silent=True) or {}
    return _api_vip_start_handler(
        user_id=user_id,
        user_role=user_role,
        data=data,
        runtime=_WEB_JOBS_ROUTES_RUNTIME,
    )


def _run_backtest_job(job_id: str, user_id: str, payload: dict) -> None:
    _run_backtest_job_impl(job_id, user_id, payload, runtime=_WEB_JOB_RUNTIME)


def _run_vip_job(job_id: str, user_id: str, payload: dict) -> None:
    _run_vip_job_impl(job_id, user_id, payload, runtime=_WEB_JOB_RUNTIME)


@app.route("/api/status", methods=["GET"])
def get_status():
    """获取任务状态 - 需要登录"""
    if "user_id" not in session:
        return jsonify({"job_status": None}), 401

    user_id = session["user_id"]
    return _api_status_handler(user_id=user_id, runtime=_WEB_JOBS_ROUTES_RUNTIME)


def _run_generation(
    request_text,
    name,
    max_iters,
    start_time,
    end_time,
    promote,
    update_config,
    mode,
):
    """后台生成任务"""
    global current_job, job_results, job_error

    state = {
        "current_job": current_job,
        "job_results": job_results,
        "job_error": job_error,
    }
    _run_generation_impl(
        state=state,
        log_web=_log_web,
        build_llm_client=_build_llm_client,
        request_text=request_text,
        name=name,
        max_iters=max_iters,
        start_time=start_time,
        end_time=end_time,
        promote=promote,
        update_config=update_config,
        mode=mode,
    )
    current_job = state.get("current_job")
    job_results = state.get("job_results")
    job_error = state.get("job_error")


def _run_generation_basic(
    log,
    request_text,
    name,
    start_time,
    end_time,
):
    """基础生成任务（无约束）"""
    global current_job, job_results, job_error

    state = {
        "current_job": current_job,
        "job_results": job_results,
        "job_error": job_error,
    }
    _run_generation_basic_impl(
        state=state,
        log=log,
        request_text=request_text,
        name=name,
        start_time=start_time,
        end_time=end_time,
    )
    current_job = state.get("current_job")
    job_results = state.get("job_results")
    job_error = state.get("job_error")


def _run_generation_optimize(
    log,
    request_text,
    name,
    max_iters,
    start_time,
    end_time,
):
    """VIP优化任务（带约束）"""
    global current_job, job_results, job_error

    state = {
        "current_job": current_job,
        "job_results": job_results,
        "job_error": job_error,
    }
    _run_generation_optimize_impl(
        state=state,
        log=log,
        build_llm_client=_build_llm_client,
        request_text=request_text,
        name=name,
        max_iters=max_iters,
        start_time=start_time,
        end_time=end_time,
    )
    current_job = state.get("current_job")
    job_results = state.get("job_results")
    job_error = state.get("job_error")
