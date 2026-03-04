"""[可选基础设施] Web服务器 - 提供AI策略Agent的Web前端

警告: 本模块属于可选的Web基础设施，需要额外依赖(Flask, Jinja2等)
     如不需要Web UI，无需导入此模块

核心AI功能请参考: ai.IterationEngine, ai.StrategyGenerator等
详见: docs/ai/AI_ARCHITECTURE.md
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import sys
import threading
import secrets
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from time import perf_counter
from pathlib import Path
from functools import wraps
from contextlib import contextmanager
from typing import Optional
from urllib.parse import urlparse

import pandas as pd

from flask import (
    Flask,
    abort,
    g,
    jsonify,
    redirect,
    render_template_string,
    request,
    send_from_directory,
    session,
    url_for,
)

REPO_ROOT = Path(__file__).resolve().parents[1]

from config import get_config

from .constraint_parser import Constraint, ConstraintParser
from .iteration_engine import IterationEngine
from .dual_ai_engine import BasicAIEngine
from .logger import get_logger
from .metrics_analyzer import MetricsAnalyzer
from .backtest_executor import BacktestExecutor
from .strategy_generator import StrategyGenerator
from .client_factory import build_llm_client
from .auth_system import get_auth_system
from .path_utils import sanitize_strategy_name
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

FRONTEND_DIST_DIR = Path(__file__).resolve().parent / "frontend_dist"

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

@dataclass
class JobState:
    thread: threading.Thread
    start_time: datetime
    _logs: list = field(default_factory=list)
    _current_iter: int = 0
    _max_iters: int = 0
    _log_seq: int = 0


@dataclass
class JobRecord:
    job_id: str
    user_id: str
    kind: str
    status: str
    created_at: datetime
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    progress: dict = field(default_factory=dict)
    error: Optional[str] = None
    files: dict = field(default_factory=dict)
    log_tail: deque = field(default_factory=lambda: deque(maxlen=200))
    output_dir: Optional[Path] = None
    result_payload: Optional[dict] = None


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


def _safe_user_id(user_id: str) -> str:
    raw = str(user_id or "").strip()
    safe = re.sub(r"[^a-zA-Z0-9._-]+", "_", raw)
    return safe or "user"


_BUILTIN_MODULE_RE = re.compile(r"^strategies\.builtin\.([A-Za-z0-9_]+)$")


def _safe_strategy_name(name: str) -> str:
    return sanitize_strategy_name(name, default="ai_strategy")


def _is_under(path: Path, root: Path) -> bool:
    try:
        path_res = path.resolve()
        root_res = root.resolve()
    except Exception:
        return False
    try:
        return path_res.is_relative_to(root_res)
    except AttributeError:
        path_norm = os.path.normcase(str(path_res))
        root_norm = os.path.normcase(str(root_res))
        return os.path.commonpath([path_norm, root_norm]) == root_norm


def _resolve_existing_strategy_path(user_id: str, raw: str) -> Optional[Path]:
    s = str(raw or "").strip()
    if not s:
        return None
    module_match = _BUILTIN_MODULE_RE.match(s)
    if module_match:
        builtin_path = Path("strategies") / "builtin" / f"{module_match.group(1)}.py"
        return builtin_path.resolve() if builtin_path.exists() else None
    path = Path(s)
    if not path.is_absolute():
        path = _get_user_output_root(user_id) / path
    if path.suffix == "":
        path = path.with_suffix(".py")
    try:
        path_res = path.resolve()
    except Exception:
        return None
    user_root = _get_user_output_root(user_id).resolve()
    builtin_root = (Path("strategies") / "builtin").resolve()
    if not (_is_under(path_res, user_root) or _is_under(path_res, builtin_root)):
        return None
    return path_res if path_res.exists() else None


def _get_user_output_root(user_id: str) -> Path:
    safe_user = _safe_user_id(user_id)
    return Path("output") / "users" / safe_user


def _build_user_output_env(user_id: str) -> dict[str, str]:
    base = _get_user_output_root(user_id)
    return {
        "SIGNAL_DATA_DIR": str(base / "signal_data"),
        "STOCK_DATA_DIR": str(base / "stock_data"),
        "TRADE_DATA_DIR": str(base / "trade_data"),
        "RETURN_DATE_DIR": str(base / "return_date"),
        "RETURN_DATE_WITH_RETURNS_DIR": str(base / "return_date_with_returns"),
        "NET_VALUE_UNIQUE_DATE_DIR": str(base / "net_value_unique_date"),
        "AI_OUTPUT_DIR": str(base / "ai_runs"),
    }


@contextmanager
def _with_user_output_env(user_id: str):
    env_map = _build_user_output_env(user_id)
    old_env = {k: os.environ.get(k) for k in env_map.keys()}
    for k, v in env_map.items():
        os.environ[k] = v
    try:
        get_config(reload=True)
        yield
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_config(reload=True)


@contextmanager
def _with_ai_stats_env():
    env_map = {
        "COMPUTE_METRICS": "1",
    }
    old_env = {k: os.environ.get(k) for k in env_map.keys()}
    for k, v in env_map.items():
        os.environ[k] = v
    try:
        get_config(reload=True)
        yield
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_config(reload=True)


def _normalize_date(value: str) -> str:
    s = str(value or "").strip()
    if re.match(r"^\d{8}$", s):
        return s
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(1)}{m.group(2)}{m.group(3)}"
    m = re.match(r"^(\d{4})/(\d{2})/(\d{2})", s)
    if m:
        return f"{m.group(1)}{m.group(2)}{m.group(3)}"
    digits = re.sub(r"\D", "", s)
    return digits[:8] if len(digits) >= 8 else s


def _parse_int_with_default(value: object, *, default: int) -> int:
    try:
        return int(value)
    except Exception:
        return int(default)


def _clamp_int(value: int, *, min_value: int, max_value: int) -> int:
    return max(min_value, min(max_value, value))


def _normalize_percent_target(value: object, *, allow_percent: bool) -> float:
    try:
        v = float(value)
    except Exception:
        return 0.0
    if allow_percent and abs(v) > 1:
        return v / 100.0
    return v


def _goal_to_constraints(goal: str, target_value: object) -> list[Constraint]:
    g = str(goal or "").strip().upper()
    if not g:
        return []
    metric = ""
    op = ">="
    if g in {"MAX_SHARPE", "MAX_SHARPE_RATIO"}:
        metric = "sharpe_ratio"
    elif g in {"MAX_RETURN", "MAX_TOTAL_RETURN"}:
        metric = "cum_return"
    elif g in {"MIN_DRAWDOWN", "MIN_MAX_DRAWDOWN"}:
        metric = "max_drawdown"
        op = "<="
    elif g in {"HIGH_WIN_RATE", "MAX_WIN_RATE"}:
        metric = "win_rate"
    else:
        return []
    allow_percent = metric in {"cum_return", "max_drawdown", "win_rate"}
    value = float(_normalize_percent_target(target_value, allow_percent=allow_percent))
    raw = f"{metric} {op} {value}"
    return [Constraint(metric=metric, op=op, value=value, raw=raw)]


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


def _parse_json_from_text(text: str) -> Optional[dict]:
    if not text:
        return None
    raw = text.strip()
    if raw.startswith("{") and raw.endswith("}"):
        try:
            return json.loads(raw)
        except Exception:
            pass
    match = re.search(r"\{.*\}", raw, re.S)
    if match:
        try:
            return json.loads(match.group(0))
        except Exception:
            return None
    return None


def _compute_overview_from_summary(df: pd.DataFrame) -> dict:
    if df is None or df.empty:
        return {
            "stock_cnt": 0,
            "trade_cnt": 0,
            "win_rate": 0.0,
            "avg_trade_return": 0.0,
            "pos_trade_cnt": 0,
            "neg_trade_cnt": 0,
            "zero_trade_cnt": 0,
        }

    col_map = {
        "trade_cnt": ["交易笔数", "trade_count", "trade_cnt"],
        "win_rate": ["胜率", "win_rate"],
        "avg_trade_return": ["单笔平均收益率", "avg_return", "avg_trade_return"],
        "pos_trade_cnt": ["收益率为正的交易笔数", "pos_trade_cnt"],
        "neg_trade_cnt": ["收益率为负的交易笔数", "neg_trade_cnt"],
        "zero_trade_cnt": ["收益率为0的交易笔数", "zero_trade_cnt"],
    }

    def _pick_col(keys: list[str]) -> Optional[str]:
        for k in keys:
            if k in df.columns:
                return k
        return None

    trade_col = _pick_col(col_map["trade_cnt"])
    pos_col = _pick_col(col_map["pos_trade_cnt"])
    neg_col = _pick_col(col_map["neg_trade_cnt"])
    zero_col = _pick_col(col_map["zero_trade_cnt"])
    win_col = _pick_col(col_map["win_rate"])
    avg_col = _pick_col(col_map["avg_trade_return"])

    trade_cnt = int(pd.to_numeric(df[trade_col], errors="coerce").fillna(0).sum()) if trade_col else 0
    pos_cnt = int(pd.to_numeric(df[pos_col], errors="coerce").fillna(0).sum()) if pos_col else 0
    neg_cnt = int(pd.to_numeric(df[neg_col], errors="coerce").fillna(0).sum()) if neg_col else 0
    zero_cnt = int(pd.to_numeric(df[zero_col], errors="coerce").fillna(0).sum()) if zero_col else 0

    if trade_cnt > 0 and pos_cnt >= 0:
        win_rate = pos_cnt / trade_cnt
    elif win_col:
        win_rate = float(pd.to_numeric(df[win_col], errors="coerce").fillna(0).mean())
    else:
        win_rate = 0.0

    if avg_col:
        avg_trade_return = float(pd.to_numeric(df[avg_col], errors="coerce").fillna(0).mean())
    else:
        avg_trade_return = 0.0

    return {
        "stock_cnt": int(len(df)),
        "trade_cnt": trade_cnt,
        "win_rate": win_rate,
        "avg_trade_return": avg_trade_return,
        "pos_trade_cnt": pos_cnt,
        "neg_trade_cnt": neg_cnt,
        "zero_trade_cnt": zero_cnt,
    }

# ==================== 前端HTML/CSS/JS ====================

# 登录页面模板
LOGIN_TEMPLATE = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>登录 - AI Strategy Agent</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
        }

        .login-container {
            background: white;
            border-radius: 10px;
            box-shadow: 0 10px 40px rgba(0, 0, 0, 0.2);
            width: 100%;
            max-width: 400px;
            padding: 40px;
        }

        .login-header {
            text-align: center;
            margin-bottom: 30px;
        }

        .login-title {
            font-size: 28px;
            color: #333;
            margin-bottom: 10px;
        }

        .login-subtitle {
            font-size: 14px;
            color: #999;
        }

        .form-group {
            margin-bottom: 20px;
        }

        label {
            display: block;
            margin-bottom: 8px;
            color: #555;
            font-weight: 600;
            font-size: 14px;
        }

        input[type="text"],
        input[type="password"] {
            width: 100%;
            padding: 12px;
            border: 1px solid #ddd;
            border-radius: 5px;
            font-size: 14px;
            font-family: inherit;
            transition: border-color 0.3s;
        }

        input[type="text"]:focus,
        input[type="password"]:focus {
            outline: none;
            border-color: #667eea;
            box-shadow: 0 0 0 3px rgba(102, 126, 234, 0.1);
        }

        .button-group {
            margin-top: 30px;
        }

        button {
            width: 100%;
            padding: 12px;
            border: none;
            border-radius: 5px;
            font-size: 14px;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.3s;
        }

        .btn-primary {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
        }

        .btn-primary:hover:not(:disabled) {
            transform: translateY(-2px);
            box-shadow: 0 5px 20px rgba(102, 126, 234, 0.4);
        }

        .error {
            color: #cc0000;
            background: #fff0f0;
            padding: 12px;
            border-radius: 5px;
            margin-bottom: 20px;
            border: 1px solid #cc0000;
        }

        .demo-accounts {
            margin-top: 25px;
            padding: 15px;
            background: #f0f8ff;
            border-radius: 5px;
            border: 1px solid #4da6ff;
            font-size: 13px;
            color: #003d66;
        }

        .demo-accounts strong {
            display: block;
            margin-bottom: 8px;
        }

        .demo-account-item {
            margin: 5px 0;
            line-height: 1.6;
        }

        .account-role {
            display: inline-block;
            padding: 2px 8px;
            border-radius: 3px;
            font-size: 11px;
            font-weight: 600;
            margin-left: 5px;
        }

        .account-role.user {
            background: #667eea;
            color: white;
        }

        .account-role.vip {
            background: #ffd700;
            color: #333;
        }

        .account-role.admin {
            background: #ff6b6b;
            color: white;
        }
    </style>
</head>
<body>
    <div class="login-container">
        <div class="login-header">
            <h1 class="login-title">AI Strategy Agent</h1>
            <p class="login-subtitle">智能策略生成系统</p>
        </div>

        <form method="POST">
            {% if error %}
            <div class="error">{{ error }}</div>
            {% endif %}

            <div class="form-group">
                <label for="user_id">用户名</label>
                <input type="text" id="user_id" name="user_id" required autofocus>
            </div>

            <div class="form-group">
                <label for="password">密码</label>
                <input type="password" id="password" name="password" required>
            </div>

            <div class="button-group">
                <button type="submit" class="btn-primary">登录</button>
            </div>
        </form>

        <div class="demo-accounts">
            <strong>演示账户:</strong>
            <div class="demo-account-item">
                demo_user / demo123
                <span class="account-role user">用户</span>
            </div>
            <div class="demo-account-item">
                demo_vip / vip123
                <span class="account-role vip">VIP</span>
            </div>
            <div class="demo-account-item">
                admin / admin123
                <span class="account-role admin">管理员</span>
            </div>
        </div>
    </div>
</body>
</html>
"""

# 仪表板页面模板
DASHBOARD_TEMPLATE = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>仪表板 - AI Strategy Agent</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            background: #f5f7fa;
        }

        .navbar {
            background: white;
            box-shadow: 0 2px 10px rgba(0, 0, 0, 0.1);
            padding: 0 40px;
            height: 70px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        .navbar-brand {
            font-size: 20px;
            font-weight: 600;
            color: #333;
        }

        .navbar-menu {
            display: flex;
            gap: 20px;
            align-items: center;
        }

        .user-info {
            display: flex;
            gap: 15px;
            align-items: center;
        }

        .badge {
            display: inline-block;
            padding: 5px 12px;
            border-radius: 20px;
            font-size: 12px;
            font-weight: 600;
        }

        .badge-user {
            background: #667eea;
            color: white;
        }

        .badge-vip {
            background: #ffd700;
            color: #333;
        }

        .badge-admin {
            background: #ff6b6b;
            color: white;
        }

        .logout-btn {
            padding: 8px 16px;
            background: #f0f0f0;
            border: none;
            border-radius: 5px;
            cursor: pointer;
            font-size: 14px;
            transition: background 0.3s;
        }

        .logout-btn:hover {
            background: #e0e0e0;
        }

        .container {
            max-width: 1200px;
            margin: 40px auto;
            padding: 0 20px;
        }

        .dashboard-title {
            font-size: 28px;
            color: #333;
            margin-bottom: 30px;
        }

        .info-box {
            background: #e7f3ff;
            border-left: 4px solid #4da6ff;
            padding: 15px;
            border-radius: 5px;
            margin-bottom: 30px;
            font-size: 14px;
            color: #003d66;
        }

        .features-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }

        .feature-card {
            background: white;
            border-radius: 10px;
            padding: 25px;
            box-shadow: 0 5px 20px rgba(0, 0, 0, 0.1);
            transition: all 0.3s;
            position: relative;
        }

        .feature-card:hover:not(.feature-locked) {
            transform: translateY(-5px);
            box-shadow: 0 10px 30px rgba(0, 0, 0, 0.15);
        }

        .feature-card.feature-locked {
            opacity: 0.6;
            cursor: not-allowed;
        }

        .feature-locked-badge {
            position: absolute;
            top: 15px;
            right: 15px;
            background: #ff6b6b;
            color: white;
            padding: 4px 12px;
            border-radius: 20px;
            font-size: 12px;
            font-weight: 600;
        }

        .feature-title {
            font-size: 18px;
            font-weight: 600;
            color: #333;
            margin-bottom: 10px;
        }

        .feature-desc {
            font-size: 14px;
            color: #666;
            margin-bottom: 15px;
        }

        .feature-remaining {
            font-size: 13px;
            color: #999;
            margin-bottom: 15px;
            padding: 10px;
            background: #f8f9fa;
            border-radius: 5px;
        }

        .feature-remaining strong {
            color: #667eea;
        }

        .feature-button {
            display: inline-block;
            width: 100%;
            padding: 12px;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            border: none;
            border-radius: 5px;
            cursor: pointer;
            font-weight: 600;
            transition: all 0.3s;
            text-decoration: none;
            text-align: center;
        }

        .feature-button:hover:not(:disabled) {
            transform: translateY(-2px);
            box-shadow: 0 5px 20px rgba(102, 126, 234, 0.4);
        }

        .feature-button:disabled {
            opacity: 0.6;
            cursor: not-allowed;
        }

        .stats-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
            gap: 20px;
        }

        .stat-card {
            background: white;
            border-radius: 10px;
            padding: 20px;
            box-shadow: 0 5px 20px rgba(0, 0, 0, 0.1);
        }

        .stat-label {
            font-size: 12px;
            color: #999;
            text-transform: uppercase;
            margin-bottom: 8px;
        }

        .stat-value {
            font-size: 24px;
            font-weight: 600;
            color: #667eea;
        }
    </style>
</head>
<body>
    <div class="navbar">
        <div class="navbar-brand">AI Strategy Agent</div>
        <div class="navbar-menu">
            <div class="user-info">
                <span>{{ username }}</span>
                {% if role == 'vip' %}
                <span class="badge badge-vip">VIP</span>
                {% elif role == 'admin' %}
                <span class="badge badge-admin">管理员</span>
                {% else %}
                <span class="badge badge-user">用户</span>
                {% endif %}
                <form method="POST" action="/logout" style="display: inline;">
                    <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
                    <button type="submit" class="logout-btn">退出登录</button>
                </form>
            </div>
        </div>
    </div>

    <div class="container">
        <h1 class="dashboard-title">功能中心</h1>

        <div class="info-box">
            欢迎使用AI策略生成系统。根据您的账户等级，可以使用不同的功能。
        </div>

        <div class="features-grid">
            <!-- 基础生成 -->
            <div class="feature-card">
                <div class="feature-title">AI策略生成</div>
                <div class="feature-desc">一键生成策略并自动回测</div>
                <div class="feature-remaining">
                    剩余次数: <strong>{{ remaining_basic }}/5</strong>
                </div>
                <a href="/generate" class="feature-button">开始生成</a>
            </div>

            <!-- VIP优化 -->
            <div class="feature-card {% if role not in ['vip', 'admin'] %}feature-locked{% endif %}">
                {% if role not in ['vip', 'admin'] %}
                <div class="feature-locked-badge">需要升级</div>
                {% endif %}
                <div class="feature-title">VIP策略优化</div>
                <div class="feature-desc">设定目标，自动迭代优化策略</div>
                {% if role in ['vip', 'admin'] %}
                <div class="feature-remaining">
                    剩余次数: <strong>{{ remaining_optimize }}/10</strong>
                </div>
                <a href="/optimize" class="feature-button">开始优化</a>
                {% else %}
                <div class="feature-remaining" style="background: #fff0f0; color: #cc0000;">
                    此功能仅限VIP用户使用
                </div>
                <button class="feature-button" disabled>升级VIP</button>
                {% endif %}
            </div>

            <!-- 约束优化 -->
            <div class="feature-card {% if role not in ['vip', 'admin'] %}feature-locked{% endif %}">
                {% if role not in ['vip', 'admin'] %}
                <div class="feature-locked-badge">需要升级</div>
                {% endif %}
                <div class="feature-title">约束优化</div>
                <div class="feature-desc">根据收益、回撤等目标自动优化</div>
                {% if role in ['vip', 'admin'] %}
                <div class="feature-remaining">
                    剩余次数: <strong>{{ remaining_constraint }}/20</strong>
                </div>
                <a href="/optimize?mode=constraint" class="feature-button">优化策略</a>
                {% else %}
                <div class="feature-remaining" style="background: #fff0f0; color: #cc0000;">
                    此功能仅限VIP用户使用
                </div>
                <button class="feature-button" disabled>升级VIP</button>
                {% endif %}
            </div>
        </div>

        {% if role in ['vip', 'admin'] %}
        <h2 style="font-size: 20px; color: #333; margin-top: 40px; margin-bottom: 20px;">VIP特性概览</h2>
        <div class="stats-grid">
            <div class="stat-card">
                <div class="stat-label">迭代优化</div>
                <div class="stat-value">10/天</div>
            </div>
            <div class="stat-card">
                <div class="stat-label">约束优化</div>
                <div class="stat-value">20/天</div>
            </div>
            <div class="stat-card">
                <div class="stat-label">高级指标</div>
                <div class="stat-value">13+个</div>
            </div>
        </div>
        {% endif %}
    </div>
</body>
</html>
"""

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>AI Strategy Agent - 策略生成系统</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
        }

        .container {
            background: white;
            border-radius: 10px;
            box-shadow: 0 10px 40px rgba(0, 0, 0, 0.2);
            max-width: 900px;
            width: 100%;
            padding: 40px;
        }

        .navbar {
            background: white;
            box-shadow: 0 2px 10px rgba(0, 0, 0, 0.1);
            padding: 0 40px;
            height: 70px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 20px;
        }

        .navbar-brand {
            font-size: 18px;
            font-weight: 600;
            color: #333;
            text-decoration: none;
        }

        .navbar-menu {
            display: flex;
            gap: 15px;
            align-items: center;
        }

        .badge {
            display: inline-block;
            padding: 4px 10px;
            border-radius: 15px;
            font-size: 11px;
            font-weight: 600;
        }

        .badge-vip {
            background: #ffd700;
            color: #333;
        }

        .badge-user {
            background: #667eea;
            color: white;
        }

        .logout-link {
            padding: 6px 12px;
            background: #f0f0f0;
            text-decoration: none;
            border-radius: 5px;
            font-size: 13px;
            color: #333;
            cursor: pointer;
            transition: background 0.3s;
        }

        .logout-link:hover {
            background: #e0e0e0;
        }

        h1 {
            color: #333;
            margin-bottom: 30px;
            text-align: center;
            font-size: 28px;
        }

        .form-section {
            margin-bottom: 30px;
        }

        .form-group {
            margin-bottom: 20px;
        }

        label {
            display: block;
            margin-bottom: 8px;
            color: #555;
            font-weight: 600;
            font-size: 14px;
        }

        input[type="text"],
        input[type="number"],
        textarea {
            width: 100%;
            padding: 12px;
            border: 1px solid #ddd;
            border-radius: 5px;
            font-size: 14px;
            font-family: inherit;
            transition: border-color 0.3s;
        }

        input[type="text"]:focus,
        input[type="number"]:focus,
        textarea:focus {
            outline: none;
            border-color: #667eea;
            box-shadow: 0 0 0 3px rgba(102, 126, 234, 0.1);
        }

        textarea {
            resize: vertical;
            min-height: 100px;
        }

        .form-row {
            display: grid;
            grid-template-columns: 1fr 1fr 1fr;
            gap: 15px;
        }

        @media (max-width: 768px) {
            .form-row {
                grid-template-columns: 1fr;
            }
        }

        .checkbox-group {
            display: flex;
            gap: 20px;
            margin-top: 10px;
        }

        .checkbox-group label {
            display: flex;
            align-items: center;
            margin-bottom: 0;
            gap: 8px;
            font-weight: normal;
        }

        input[type="checkbox"] {
            width: 18px;
            height: 18px;
            cursor: pointer;
        }

        .button-group {
            display: flex;
            gap: 10px;
            justify-content: center;
            margin-top: 30px;
        }

        button {
            padding: 12px 30px;
            border: none;
            border-radius: 5px;
            font-size: 14px;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.3s;
        }

        .btn-primary {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            flex: 1;
        }

        .btn-primary:hover:not(:disabled) {
            transform: translateY(-2px);
            box-shadow: 0 5px 20px rgba(102, 126, 234, 0.4);
        }

        .btn-primary:disabled {
            opacity: 0.6;
            cursor: not-allowed;
        }

        .btn-secondary {
            background: #f0f0f0;
            color: #333;
            flex: 1;
        }

        .btn-secondary:hover:not(:disabled) {
            background: #e0e0e0;
        }

        .status-section {
            margin-top: 30px;
            padding: 20px;
            background: #f8f9fa;
            border-radius: 5px;
            display: none;
        }

        .status-section.active {
            display: block;
        }

        .status-title {
            font-weight: 600;
            color: #333;
            margin-bottom: 15px;
        }

        .progress-bar {
            height: 8px;
            background: #e0e0e0;
            border-radius: 4px;
            overflow: hidden;
            margin-bottom: 15px;
        }

        .progress-fill {
            height: 100%;
            background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
            width: 0%;
            transition: width 0.3s;
        }

        .status-log {
            background: white;
            border: 1px solid #ddd;
            border-radius: 5px;
            padding: 15px;
            height: 300px;
            overflow-y: auto;
            font-family: "Courier New", monospace;
            font-size: 12px;
            color: #333;
            line-height: 1.6;
        }

        .log-line {
            margin-bottom: 5px;
        }

        .log-line.info {
            color: #0066cc;
        }

        .log-line.success {
            color: #00aa00;
        }

        .log-line.error {
            color: #cc0000;
        }

        .log-line.warning {
            color: #ff8800;
        }

        .results-section {
            margin-top: 30px;
            padding: 20px;
            background: #f0f8ff;
            border-radius: 5px;
            border: 1px solid #4da6ff;
            display: none;
        }

        .results-section.active {
            display: block;
        }

        .results-section.success {
            background: #f0fff0;
            border-color: #00aa00;
        }

        .results-section.error {
            background: #fff0f0;
            border-color: #cc0000;
        }

        .results-title {
            font-weight: 600;
            color: #333;
            margin-bottom: 15px;
            font-size: 16px;
        }

        .metrics-grid {
            display: grid;
            grid-template-columns: repeat(2, 1fr);
            gap: 15px;
            margin-bottom: 15px;
        }

        @media (max-width: 768px) {
            .metrics-grid {
                grid-template-columns: 1fr;
            }
        }

        .metric-item {
            background: white;
            padding: 15px;
            border-radius: 5px;
            border-left: 4px solid #667eea;
        }

        .metric-label {
            font-size: 12px;
            color: #999;
            text-transform: uppercase;
            margin-bottom: 5px;
        }

        .metric-value {
            font-size: 20px;
            font-weight: 600;
            color: #333;
        }

        .code-section {
            margin-top: 20px;
        }

        .code-section-title {
            font-weight: 600;
            color: #333;
            margin-bottom: 10px;
        }

        pre {
            background: white;
            border: 1px solid #ddd;
            border-radius: 5px;
            padding: 15px;
            overflow-x: auto;
            font-size: 12px;
            line-height: 1.4;
            max-height: 400px;
            overflow-y: auto;
        }

        .copy-button {
            padding: 8px 15px;
            background: #667eea;
            color: white;
            border: none;
            border-radius: 3px;
            cursor: pointer;
            font-size: 12px;
            margin-top: 10px;
        }

        .copy-button:hover {
            background: #764ba2;
        }

        .info-box {
            background: #e7f3ff;
            border-left: 4px solid #4da6ff;
            padding: 15px;
            border-radius: 3px;
            margin-bottom: 20px;
            font-size: 14px;
            color: #003d66;
        }

        .help-text {
            font-size: 12px;
            color: #999;
            margin-top: 5px;
        }

        .spinner {
            display: inline-block;
            width: 20px;
            height: 20px;
            border: 3px solid #f3f3f3;
            border-top: 3px solid #667eea;
            border-radius: 50%;
            animation: spin 1s linear infinite;
            margin-right: 10px;
            vertical-align: middle;
        }

        @keyframes spin {
            0% { transform: rotate(0deg); }
            100% { transform: rotate(360deg); }
        }

        .badge {
            display: inline-block;
            padding: 4px 12px;
            border-radius: 20px;
            font-size: 12px;
            font-weight: 600;
            margin-right: 10px;
        }

        .badge.success {
            background: #00aa00;
            color: white;
        }

        .badge.error {
            background: #cc0000;
            color: white;
        }

        .badge.info {
            background: #0066cc;
            color: white;
        }
    </style>
</head>
<body>
    <!-- 导航栏 -->
    <div class="navbar">
        <a href="/dashboard" class="navbar-brand">AI Strategy Agent</a>
        <div class="navbar-menu">
            <span id="user-display"></span>
            <form method="POST" action="/logout" style="display: inline;">
                <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
                <button type="submit" class="logout-link">退出</button>
            </form>
        </div>
    </div>

    <div class="container">
        <h1>AI策略生成</h1>

        <div class="info-box">
            <strong>提示:</strong> 输入自然语言约束条件，AI将自动迭代生成最优策略。
        </div>

        <form id="strategyForm">
            <!-- 请求部分 -->
            <div class="form-section">
                <h3>📝 策略需求</h3>

                <div class="form-group">
                    <label for="request">请求描述 (自然语言)</label>
                    <textarea id="request" placeholder="例如：创建双均线策略，收益率>50%，回撤<15%">收益率>50%,回撤<15%</textarea>
                    <p class="help-text">支持中文，可以输入多个约束条件，用逗号分隔</p>
                </div>

                <div class="form-group">
                    <label for="strategyName">策略名称</label>
                    <input type="text" id="strategyName" placeholder="例如：my_strategy" value="ai_strategy">
                    <p class="help-text">用于区分不同的生成任务</p>
                </div>
            </div>

            <!-- 参数部分 -->
            <div class="form-section">
                <h3>⚙️ 参数配置</h3>

                <div class="form-row">
                    <div class="form-group">
                        <label for="maxIters">最大迭代次数</label>
                        <input type="number" id="maxIters" min="1" max="20" value="5">
                        <p class="help-text">越多越能满足约束，但耗时越长</p>
                    </div>

                    <div class="form-group">
                        <label for="startTime">回测开始日期</label>
                        <input type="text" id="startTime" placeholder="YYYYMMDD" value="20240101">
                    </div>

                    <div class="form-group">
                        <label for="endTime">回测结束日期</label>
                        <input type="text" id="endTime" placeholder="YYYYMMDD" value="20251231">
                    </div>
                </div>

                <div class="form-group">
                    <label>选项</label>
                    <div class="checkbox-group">
                        <label>
                            <input type="checkbox" id="promote">
                            成功后提升到builtin
                        </label>
                        <label>
                            <input type="checkbox" id="updateConfig">
                            更新config.ini
                        </label>
                    </div>
                </div>
            </div>

            <!-- 按钮 -->
            <div class="button-group">
                <button type="submit" class="btn-primary" id="submitBtn">
                    <span class="spinner" id="spinner" style="display: none;"></span>
                    开始生成策略
                </button>
                <button type="reset" class="btn-secondary">重置表单</button>
            </div>
        </form>

        <!-- 状态部分 -->
        <div class="status-section" id="statusSection">
            <div class="status-title">
                <span class="spinner"></span>
                生成中...
            </div>
            <div class="progress-bar">
                <div class="progress-fill" id="progressFill"></div>
            </div>
            <div class="status-log" id="statusLog"></div>
        </div>

        <!-- 结果部分 -->
        <div class="results-section" id="resultsSection">
            <div class="results-title">
                <span id="resultsBadge"></span>
                生成完成
            </div>

            <div id="metricsContainer"></div>

            <div id="codeContainer"></div>
        </div>
    </div>

    <script>
        // 页面初始化 - 加载用户信息
        document.addEventListener('DOMContentLoaded', function() {
            loadUserInfo();
        });

        function loadUserInfo() {
            fetch('/api/user/info')
                .then(response => response.json())
                .then(data => {
                    const userDisplay = document.getElementById('user-display');
                    if (data.username) {
                        const badge = data.role === 'vip'
                            ? '<span class="badge badge-vip">VIP</span>'
                            : '<span class="badge badge-user">用户</span>';
                        userDisplay.innerHTML = `<span>${data.username}</span> ${badge}`;
                    }
                })
                .catch(error => console.error('Error loading user info:', error));
        }

        const form = document.getElementById('strategyForm');
        const statusSection = document.getElementById('statusSection');
        const resultsSection = document.getElementById('resultsSection');
        const statusLog = document.getElementById('statusLog');
        const submitBtn = document.getElementById('submitBtn');
        const spinner = document.getElementById('spinner');

        let pollInterval = null;
        let lastSeq = 0;

        form.addEventListener('submit', async (e) => {
            e.preventDefault();

            const request = document.getElementById('request').value;
            const strategyName = document.getElementById('strategyName').value;
            const maxIters = parseInt(document.getElementById('maxIters').value);
            const startTime = document.getElementById('startTime').value;
            const endTime = document.getElementById('endTime').value;
            const promote = document.getElementById('promote').checked;
            const updateConfig = document.getElementById('updateConfig').checked;
            const params = new URLSearchParams(window.location.search);
            const modeParam = params.get('mode');
            const isOptimize = window.location.pathname === '/optimize';
            let requestMode = 'basic';
            if (isOptimize) {
                requestMode = modeParam === 'constraint' ? 'constraint' : 'optimize';
            }

            if (!request.trim()) {
                alert('请输入策略需求');
                return;
            }

            // 重置UI
            if (pollInterval) {
                clearInterval(pollInterval);
                pollInterval = null;
            }
            statusLog.innerHTML = '';
            resultsSection.classList.remove('active', 'success', 'error');
            statusSection.classList.add('active');
            submitBtn.disabled = true;
            spinner.style.display = 'inline-block';
            lastSeq = 0;

            try {
                // 提交任务
                const response = await fetch('/api/generate', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                    },
                    body: JSON.stringify({
                        request,
                        strategyName,
                        maxIters,
                        startTime,
                        endTime,
                        promote,
                        updateConfig,
                        mode: requestMode,
                    }),
                });

                const data = await response.json();
                if (!data.success) {
                    addLog(data.error, 'error');
                    showError(data.error);
                    return;
                }

                // 轮询任务状态
                startPolling();
            } catch (error) {
                addLog('请求失败: ' + error.message, 'error');
                showError('请求失败: ' + error.message);
            }
        });

        function addLog(message, type = 'info') {
            const line = document.createElement('div');
            line.className = 'log-line ' + type;
            const time = new Date().toLocaleTimeString();
            line.textContent = `[${time}] ${message}`;
            statusLog.appendChild(line);
            statusLog.scrollTop = statusLog.scrollHeight;
        }

        function startPolling() {
            if (pollInterval) {
                clearInterval(pollInterval);
            }
            pollInterval = setInterval(async () => {
                try {
                    const response = await fetch('/api/status');
                    const data = await response.json();

                    if (data.job_status) {
                        const { status, current_iter, max_iters, log_lines } = data.job_status;

                        // 更新日志
                        (log_lines || []).forEach(line => {
                            const seq = Number(line && line.seq ? line.seq : 0);
                            if (seq && seq <= lastSeq) {
                                return;
                            }
                            if (line && line.message) {
                                addLog(line.message, line.type);
                            }
                            if (seq) {
                                lastSeq = Math.max(lastSeq, seq);
                            }
                        });

                        // 更新进度条
                        const progress = (current_iter / max_iters) * 100;
                        document.getElementById('progressFill').style.width = progress + '%';

                        // 检查是否完成
                        if (status === 'completed' || status === 'error') {
                            clearInterval(pollInterval);
                            submitBtn.disabled = false;
                            spinner.style.display = 'none';
                            statusSection.classList.remove('active');

                            if (status === 'completed') {
                                showResults(data.job_results);
                            } else {
                                showError(data.job_error || '生成失败');
                            }
                        }
                    }
                } catch (error) {
                    console.error('轮询错误:', error);
                }
            }, 1000);
        }

        function showResults(results) {
            resultsSection.classList.add('active');

            const isSuccess = results.success;
            resultsSection.classList.toggle('success', isSuccess);
            resultsSection.classList.toggle('error', !isSuccess);

            const badge = document.getElementById('resultsBadge');
            if (isSuccess) {
                badge.innerHTML = '<span class="badge success">✓ 成功</span>';
            } else {
                badge.innerHTML = '<span class="badge error">✗ 失败</span>';
            }

            // 显示指标
            const metricsContainer = document.getElementById('metricsContainer');
            if (results.best_metrics) {
                const metricsHtml = Object.entries(results.best_metrics)
                    .slice(0, 8)
                    .map(([key, value]) => {
                        let displayValue = value;
                        if (key.includes('return') || key.includes('drawdown') || key.includes('rate')) {
                            displayValue = (value * 100).toFixed(2) + '%';
                        } else if (typeof value === 'number') {
                            displayValue = value.toFixed(4);
                        }
                        return `
                            <div class="metric-item">
                                <div class="metric-label">${key}</div>
                                <div class="metric-value">${displayValue}</div>
                            </div>
                        `;
                    })
                    .join('');

                metricsContainer.innerHTML = `<div class="metrics-grid">${metricsHtml}</div>`;
            }

            // 显示代码
            const codeContainer = document.getElementById('codeContainer');
            if (results.final_strategy_code) {
                codeContainer.innerHTML = `
                    <div class="code-section">
                        <div class="code-section-title">📄 生成的策略代码</div>
                        <pre>${escapeHtml(results.final_strategy_code)}</pre>
                        <button class="copy-button" onclick="copyCode()">复制代码</button>
                    </div>
                `;
            }
        }

        function showError(error) {
            resultsSection.classList.add('active', 'error');
            document.getElementById('resultsBadge').innerHTML = '<span class="badge error">✗ 错误</span>';
            document.getElementById('metricsContainer').innerHTML = `<p>${escapeHtml(error)}</p>`;
        }

        function escapeHtml(text) {
            const map = {
                '&': '&amp;',
                '<': '&lt;',
                '>': '&gt;',
                '"': '&quot;',
                "'": '&#039;'
            };
            return text.replace(/[&<>"']/g, m => map[m]);
        }

        function copyCode() {
            const codeElement = document.querySelector('pre');
            if (codeElement) {
                navigator.clipboard.writeText(codeElement.textContent);
                alert('代码已复制到剪贴板');
            }
        }
    </script>
</body>
</html>
"""


# ==================== API 端点 ====================


@app.route("/")
def index():
    """首页 - 重定向到登录或仪表板"""
    if "user_id" not in session:
        return redirect(url_for("login"))
    if not FRONTEND_DIST_DIR.exists():
        return "frontend_dist missing", 500
    return send_from_directory(FRONTEND_DIST_DIR, "index.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    """登录页面和处理"""
    if request.method == "GET":
        if "user_id" in session:
            return redirect(url_for("dashboard"))
        return render_template_string(LOGIN_TEMPLATE, error=None)

    user_id = request.form.get("user_id", "").strip()
    password = request.form.get("password", "").strip()
    client_ip = _client_ip()
    if _login_rate_limited(client_ip):
        return render_template_string(LOGIN_TEMPLATE, error="登录尝试过多，请稍后再试")

    auth_system = get_auth_system()
    user_profile = auth_system.authenticate(user_id, password)

    if user_profile is None:
        _record_login_failure(client_ip)
        return render_template_string(LOGIN_TEMPLATE, error="用户名或密码错误")

    _clear_login_failures(client_ip)
    effective_role = user_profile.get_effective_role()

    session.clear()
    # 存储到session
    session["user_id"] = user_profile.user_id
    session["username"] = user_profile.username
    session["role"] = effective_role.value
    session["vip_until"] = user_profile.vip_until.isoformat() if user_profile.vip_until else None
    session["csrf_token"] = secrets.token_urlsafe(24)
    session.permanent = True

    return redirect(url_for("dashboard"))


@app.route("/logout", methods=["POST"])
def logout():
    """登出"""
    session.clear()
    return redirect(url_for("login"))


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
    if not FRONTEND_DIST_DIR.exists():
        abort(404)
    return send_from_directory(FRONTEND_DIST_DIR / "assets", filename)


@app.route("/index.css")
def serve_frontend_css():
    if not FRONTEND_DIST_DIR.exists():
        abort(404)
    return send_from_directory(FRONTEND_DIST_DIR, "index.css")


@app.route("/app")
@require_login
def serve_frontend():
    if not FRONTEND_DIST_DIR.exists():
        return "frontend_dist missing", 500
    return send_from_directory(FRONTEND_DIST_DIR, "index.html")


@app.route("/<path:path>")
def serve_frontend_routes(path: str):
    if path.startswith("api/") or path in {"login", "logout"}:
        abort(404)
    if "user_id" not in session:
        return redirect(url_for("login"))
    if not FRONTEND_DIST_DIR.exists():
        return "frontend_dist missing", 500
    file_path = FRONTEND_DIST_DIR / path
    if path and file_path.is_file():
        return send_from_directory(FRONTEND_DIST_DIR, path)
    return send_from_directory(FRONTEND_DIST_DIR, "index.html")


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
    limiter = get_call_limiter()

    data = request.get_json(silent=True) or {}
    request_text = str(data.get("strategy_request") or data.get("request") or "").strip()
    raw_strategy_name = str(data.get("strategy_name") or data.get("strategyName") or "ai_strategy").strip()
    strategy_name = _safe_strategy_name(raw_strategy_name)

    if not request_text:
        return jsonify({"ok": False, "error": "strategy_request_required"}), 400

    if not FeatureManager.has_feature(user_role, FeatureType.AI_BASIC_GENERATION):
        return jsonify({"ok": False, "error": "权限不足"}), 403

    allowed, error_msg = limiter.check_and_increment(user_id, FeatureType.AI_BASIC_GENERATION)
    if not allowed:
        return jsonify({"ok": False, "error": error_msg}), 429

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    user_root = _get_user_output_root(user_id)
    session_dir = user_root / "ai_runs" / f"{timestamp}_{strategy_name}"
    stage = "init"

    try:
        session_dir.mkdir(parents=True, exist_ok=True)
        stage = "generate"
        generator = _build_strategy_generator()
        code = generator.generate(request_text, constraints=[], iteration=1)

        stage = "security_check"
        _validate_strategy_code_security(code, source="generated_strategy")

        stage = "compile"
        compile(code, "<strategy>", "exec")

        stage = "save"
        strategy_path = session_dir / f"{strategy_name}.py"
        strategy_path.write_text(code, encoding="utf-8")
        (session_dir / "request.txt").write_text(request_text, encoding="utf-8")

        USER_LAST_STRATEGY[user_id] = {
            "strategy_request": request_text,
            "strategy_path": str(strategy_path),
            "generated_at": datetime.now().isoformat(),
        }

        return jsonify(
            {
                "ok": True,
                "review_ok": True,
                "review": {"ok": True, "confidence": 0, "summary": "", "reasons": []},
                "output_file": str(strategy_path),
            }
        )
    except Exception as e:
        WEB_LOGGER.exception("generate failed: user_id=%s stage=%s", user_id, stage)
        try:
            session_dir.mkdir(parents=True, exist_ok=True)
            (session_dir / "error.txt").write_text(f"stage: {stage}\nerror: {e}\n", encoding="utf-8")
        except Exception:
            pass
        return jsonify({"ok": False, "error": "generate_failed", "detail": {"stage": stage}}), 500


@app.route("/api/backtest", methods=["POST"])
def api_backtest():
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401

    user_id = session["user_id"]
    user_role = _session_effective_role()
    limiter = get_call_limiter()

    if not FeatureManager.has_feature(user_role, FeatureType.BACKTEST):
        return jsonify({"ok": False, "error": "权限不足"}), 403

    allowed, error_msg = limiter.check_and_increment(user_id, FeatureType.BACKTEST)
    if not allowed:
        return jsonify({"ok": False, "error": error_msg}), 429

    data = request.get_json(silent=True) or {}
    job_id = uuid.uuid4().hex[:12]
    job_dir = _get_user_output_root(user_id) / "jobs" / job_id

    job = JobRecord(
        job_id=job_id,
        user_id=user_id,
        kind="backtest",
        status="queued",
        created_at=datetime.now(),
        output_dir=job_dir,
    )

    with JOB_LOCK:
        _prune_jobs_locked()
        JOB_STORE[job_id] = job
        USER_LAST_JOB[user_id] = job_id

    thread = threading.Thread(
        target=_run_backtest_job,
        args=(job_id, user_id, data),
        daemon=True,
    )
    thread.start()

    return jsonify({"ok": True, "job_id": job_id})


@app.route("/api/jobs/<job_id>", methods=["GET"])
def api_job_status(job_id: str):
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401

    user_id = session["user_id"]
    with JOB_LOCK:
        _prune_jobs_locked()
        job = JOB_STORE.get(job_id)

    if job is None or job.user_id != user_id:
        return jsonify({"ok": False, "error": "job_not_found"}), 404

    payload = {
        "ok": True,
        "job_id": job.job_id,
        "status": job.status,
        "error": job.error,
        "created_at": job.created_at.isoformat(),
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "ended_at": job.ended_at.isoformat() if job.ended_at else None,
        "progress": job.progress or None,
        "log_tail": list(job.log_tail),
        "files": list(job.files.keys()),
    }
    return jsonify(payload)


@app.route("/api/jobs/<job_id>/results", methods=["GET"])
def api_job_results(job_id: str):
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401

    user_id = session["user_id"]
    with JOB_LOCK:
        _prune_jobs_locked()
        job = JOB_STORE.get(job_id)

    if job is None or job.user_id != user_id:
        return jsonify({"ok": False, "error": "job_not_found"}), 404

    if job.status != "done":
        return jsonify({"ok": False, "error": "job_not_done", "status": job.status}), 409

    if job.result_payload is not None:
        return jsonify(job.result_payload)

    result = _build_results_payload(job)
    job.result_payload = result
    return jsonify(result)


@app.route("/api/jobs/<job_id>/download/<path:filename>", methods=["GET"])
def api_job_download(job_id: str, filename: str):
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401

    user_id = session["user_id"]
    with JOB_LOCK:
        _prune_jobs_locked()
        job = JOB_STORE.get(job_id)

    if job is None or job.user_id != user_id:
        return jsonify({"ok": False, "error": "job_not_found"}), 404

    file_path = job.files.get(filename)
    if file_path is None or not Path(file_path).exists():
        return jsonify({"ok": False, "error": "file_not_found"}), 404

    return send_from_directory(Path(file_path).parent, Path(file_path).name, as_attachment=True)


@app.route("/api/stock/<stock_code>/kline", methods=["GET"])
def api_stock_kline(stock_code: str):
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401
    try:
        symbol_code = _sanitize_symbol_code(stock_code)
    except ValueError:
        return jsonify({"ok": False, "error": "symbol_code_invalid"}), 400

    qs = request.args or {}
    start_time = _normalize_date(qs.get("start", ""))
    end_time = _normalize_date(qs.get("end", ""))
    try:
        limit = int(qs.get("limit", 500))
    except Exception:
        limit = 500
    limit = max(0, min(5000, limit))

    user_id = session["user_id"]
    df = None

    with CONFIG_LOCK:
        with _with_user_output_env(user_id):
            cfg = get_config()
            path = Path(cfg.paths.stock_data) / f"{symbol_code}_data.csv"
            if path.exists():
                df = pd.read_csv(path)

    if df is None:
        try:
            from data import read_daily_from_mysql

            df = read_daily_from_mysql(
                symbol_code,
                start_date=start_time or None,
                end_date=end_time or None,
                columns=["trade_date", "open", "high", "low", "close", "vol"],
            )
            if "vol" in df.columns and "volume" not in df.columns:
                df = df.rename(columns={"vol": "volume"})
        except Exception:
            WEB_LOGGER.exception("kline query failed: user_id=%s symbol=%s", user_id, symbol_code)
            return jsonify({"ok": False, "error": "kline_query_failed"}), 500

    df = df.copy()
    if "trade_date" in df.columns:
        df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce")
        df = df.dropna(subset=["trade_date"])
        if start_time:
            df = df[df["trade_date"] >= pd.to_datetime(start_time)]
        if end_time:
            df = df[df["trade_date"] <= pd.to_datetime(end_time)]
        df = df.sort_values("trade_date", kind="mergesort")
        df["trade_date"] = df["trade_date"].dt.strftime("%Y-%m-%d")

    if "direction" not in df.columns:
        df["direction"] = ""

    cols = ["trade_date", "open", "high", "low", "close", "volume", "direction"]
    for c in cols:
        if c not in df.columns:
            df[c] = None

    if limit > 0:
        df = df.tail(limit)

    return jsonify(
        {
            "ok": True,
            "stock_code": symbol_code,
            "rows": df[cols].to_dict(orient="records"),
        }
    )


@app.route("/api/optimize", methods=["POST"])
def api_optimize():
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401

    user_id = session["user_id"]
    user_role = _session_effective_role()
    limiter = get_call_limiter()

    if user_role not in (UserRole.VIP, UserRole.ADMIN):
        return jsonify({"ok": False, "error": "权限不足"}), 403

    allowed, error_msg = limiter.check_and_increment(user_id, FeatureType.AI_ITERATION)
    if not allowed:
        return jsonify({"ok": False, "error": error_msg}), 429

    data = request.get_json(silent=True) or {}
    current_request = str(
        data.get("current_strategy_request")
        or data.get("strategy_request")
        or ""
    ).strip()
    if not current_request:
        return jsonify({"ok": False, "error": "strategy_request_required"}), 400

    goal = str(data.get("goal") or "").strip()
    target_value = data.get("target_value")
    metrics = data.get("current_metrics") or data.get("metrics") or {}
    if not isinstance(metrics, dict):
        metrics = {}
    if "cum_return" not in metrics and "total_return" in metrics:
        metrics["cum_return"] = metrics.get("total_return")

    target_desc = ""
    if goal:
        if goal.upper() in {"MAX_RETURN", "MAX_TOTAL_RETURN"}:
            target_desc = f"目标: 提高累计收益率(>= {(_normalize_percent_target(target_value, allow_percent=True) * 100):.2f}%)"
        elif goal.upper() in {"MIN_DRAWDOWN", "MIN_MAX_DRAWDOWN"}:
            target_desc = f"目标: 降低最大回撤(<= {(_normalize_percent_target(target_value, allow_percent=True) * 100):.2f}%)"
        elif goal.upper() in {"MAX_SHARPE", "MAX_SHARPE_RATIO"}:
            target_desc = f"目标: 提高夏普比率(>= {float(target_value or 0):.2f})"
        elif goal.upper() in {"HIGH_WIN_RATE", "MAX_WIN_RATE"}:
            target_desc = f"目标: 提高胜率(>= {(_normalize_percent_target(target_value, allow_percent=True) * 100):.2f}%)"

    metrics_lines = []
    for key in ["cum_return", "max_drawdown", "sharpe_ratio", "win_rate", "trade_cnt", "stock_cnt"]:
        if key in metrics:
            metrics_lines.append(f"{key}: {metrics.get(key)}")
    metrics_text = "; ".join(metrics_lines) if metrics_lines else "无"

    prompt_lines = [
        "你是量化策略提示词优化助手。",
        "根据当前策略描述与回测指标，生成更好的策略描述。",
        "要求：",
        "- 输出严格JSON对象，包含 new_strategy_request 和 reasoning。",
        "- new_strategy_request 用中文，简洁明确，<=200字，不含代码块/Markdown。",
        "- new_strategy_request 可包含1-3行，用于指导AI生成策略。",
        "- reasoning 用一句话说明调整原因。",
        f"{target_desc}" if target_desc else "目标: 提升策略表现",
        f"当前指标: {metrics_text}",
        "当前策略描述:",
        current_request,
    ]
    prompt = "\n".join([line for line in prompt_lines if line])

    try:
        client = _build_llm_client()
        cfg = get_config()
        response = client.chat(
            messages=[
                {"role": "system", "content": "只输出JSON，不要额外文字。"},
                {"role": "user", "content": prompt},
            ],
            temperature=max(0.1, min(0.7, cfg.ai.temperature)),
            max_tokens=min(1200, max(400, cfg.ai.max_tokens)),
        )
    except Exception:
        WEB_LOGGER.exception("optimize failed: user_id=%s", user_id)
        return jsonify({"ok": False, "error": "optimize_failed"}), 500

    parsed = _parse_json_from_text(response)
    if not parsed:
        return jsonify({"ok": False, "error": "optimize_parse_failed"}), 500

    new_request = str(parsed.get("new_strategy_request") or "").strip()
    reasoning = str(parsed.get("reasoning") or "").strip()
    if not new_request:
        return jsonify({"ok": False, "error": "optimize_empty_strategy_request"}), 500

    return jsonify({"ok": True, "new_strategy_request": new_request, "reasoning": reasoning})


@app.route("/api/vip/start", methods=["POST"])
def api_vip_start():
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401

    user_id = session["user_id"]
    user_role = _session_effective_role()
    if user_role not in (UserRole.VIP, UserRole.ADMIN):
        return jsonify({"ok": False, "error": "权限不足"}), 403

    limiter = get_call_limiter()
    if not FeatureManager.has_feature(user_role, FeatureType.AI_ITERATION):
        return jsonify({"ok": False, "error": "权限不足"}), 403
    allowed, error_msg = limiter.check_and_increment(user_id, FeatureType.AI_ITERATION)
    if not allowed:
        return jsonify({"ok": False, "error": error_msg}), 429

    data = request.get_json(silent=True) or {}
    strategy_request = str(data.get("strategy_request") or "").strip()
    goal = str(data.get("goal") or "").strip()
    if not strategy_request:
        return jsonify({"ok": False, "error": "strategy_request_required"}), 400
    if not goal:
        return jsonify({"ok": False, "error": "goal_required"}), 400

    job_id = uuid.uuid4().hex[:12]
    job_dir = _get_user_output_root(user_id) / "jobs" / job_id

    job = JobRecord(
        job_id=job_id,
        user_id=user_id,
        kind="vip_optimize",
        status="queued",
        created_at=datetime.now(),
        output_dir=job_dir,
    )

    with JOB_LOCK:
        _prune_jobs_locked()
        JOB_STORE[job_id] = job
        USER_LAST_JOB[user_id] = job_id

    thread = threading.Thread(
        target=_run_vip_job,
        args=(job_id, user_id, data),
        daemon=True,
    )
    thread.start()

    return jsonify({"ok": True, "job_id": job_id})


def _register_job_file(job: JobRecord, name: str, path: Path) -> None:
    job.files[name] = Path(path)


def _assemble_results_payload(
    job: JobRecord,
    merged_df: Optional[pd.DataFrame],
    summary_df: Optional[pd.DataFrame],
    metrics: Optional[dict],
) -> dict:
    files = {k: f"/api/jobs/{job.job_id}/download/{k}" for k in job.files.keys()}
    result: dict = {
        "ok": True,
        "job_id": job.job_id,
        "files": files,
    }

    if summary_df is not None and not summary_df.empty:
        result["backtest_summary"] = summary_df.to_dict(orient="records")
        result["overview"] = _compute_overview_from_summary(summary_df)

    if merged_df is not None and not merged_df.empty:
        df = merged_df.copy()
        if "trade_date" in df.columns:
            df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce")
            df = df.dropna(subset=["trade_date"])
            df = df.sort_values("trade_date", kind="mergesort")
            df["trade_date"] = df["trade_date"].dt.strftime("%Y-%m-%d")
        if "sum_net_value" in df.columns:
            df["sum_net_value"] = pd.to_numeric(df["sum_net_value"], errors="coerce")
        if {"trade_date", "sum_net_value"}.issubset(df.columns):
            result["net_value"] = df[["trade_date", "sum_net_value"]].to_dict(orient="records")

    if metrics:
        result["performance"] = {
            "total_return": metrics.get("cum_return"),
            "max_drawdown": metrics.get("max_drawdown"),
            "sharpe_ratio": metrics.get("sharpe_ratio"),
        }

    return result


def _build_results_payload(job: JobRecord) -> dict:
    summary_df = None
    merged_df = None
    metrics = None

    summary_path = job.files.get("backtest_summary.csv")
    if summary_path and Path(summary_path).exists():
        try:
            summary_df = pd.read_csv(summary_path)
        except Exception:
            summary_df = None

    merged_path = job.files.get("merged_net_value_with_sum.csv")
    if merged_path and Path(merged_path).exists():
        try:
            merged_df = pd.read_csv(merged_path)
        except Exception:
            merged_df = None

    metrics_path = job.files.get("metrics.json")
    if metrics_path and Path(metrics_path).exists():
        try:
            metrics = json.loads(Path(metrics_path).read_text(encoding="utf-8"))
        except Exception:
            metrics = None

    return _assemble_results_payload(job, merged_df, summary_df, metrics)


def _finalize_job_outputs(
    job: JobRecord,
    *,
    merged_df: pd.DataFrame,
    summary_df: Optional[pd.DataFrame],
    metrics: dict,
    strategy_path: Optional[Path],
    request_text: Optional[str],
) -> None:
    job_dir = Path(job.output_dir) if job.output_dir else None
    if job_dir is None:
        return
    job_dir.mkdir(parents=True, exist_ok=True)

    if strategy_path and Path(strategy_path).exists():
        strategy_copy = job_dir / "strategy.py"
        strategy_copy.write_text(Path(strategy_path).read_text(encoding="utf-8"), encoding="utf-8")
        _register_job_file(job, "strategy.py", strategy_copy)

    if request_text:
        req_path = job_dir / "request.txt"
        req_path.write_text(request_text, encoding="utf-8")
        _register_job_file(job, "request.txt", req_path)

    metrics_path = job_dir / "metrics.json"
    metrics_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    _register_job_file(job, "metrics.json", metrics_path)

    merged_path = job_dir / "merged_net_value_with_sum.csv"
    merged_df.to_csv(merged_path, index=False)
    _register_job_file(job, "merged_net_value_with_sum.csv", merged_path)

    if summary_df is not None and not summary_df.empty:
        summary_path = job_dir / "backtest_summary.csv"
        summary_df.to_csv(summary_path, index=False)
        _register_job_file(job, "backtest_summary.csv", summary_path)

    job.result_payload = _assemble_results_payload(job, merged_df, summary_df, metrics)


def _run_backtest_job(job_id: str, user_id: str, payload: dict) -> None:
    with JOB_LOCK:
        job = JOB_STORE.get(job_id)
    if job is None:
        return

    job.status = "running"
    job.started_at = datetime.now()
    job.progress = {"status": "running", "overall_progress": 0.05, "message": "开始回测"}
    _append_job_log(job, "开始回测")

    cfg = get_config()
    start_time = _normalize_date(payload.get("start_time") or cfg.backtest.start_time)
    end_time = _normalize_date(payload.get("end_time") or cfg.backtest.end_time)
    strategy_request = str(payload.get("strategy_request") or "").strip()
    raw_strategy_path = str(payload.get("trade_function_file") or "").strip()
    strategy_path = _resolve_existing_strategy_path(user_id, raw_strategy_path)
    if raw_strategy_path and strategy_path is None:
        job.status = "error"
        job.error = "strategy_path_invalid"
        job.ended_at = datetime.now()
        job.progress = {"status": "error", "overall_progress": 1.0, "message": "策略路径无效"}
        _append_job_log(job, "策略路径无效", log_type="warning")
        return

    last_state = USER_LAST_STRATEGY.get(user_id, {})
    last_request = str(last_state.get("strategy_request") or "").strip()
    if not strategy_path and (not strategy_request or last_request == strategy_request):
        strategy_path = _resolve_existing_strategy_path(
            user_id, str(last_state.get("strategy_path") or "")
        )

    if strategy_request and (not strategy_path or last_request != strategy_request):
        try:
            generator = _build_strategy_generator()
            code = generator.generate(strategy_request, constraints=[], iteration=1)
            _validate_strategy_code_security(code, source="generated_backtest_strategy")
            compile(code, "<strategy>", "exec")
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            session_dir = _get_user_output_root(user_id) / "ai_runs" / f"{ts}_ai_strategy"
            session_dir.mkdir(parents=True, exist_ok=True)
            out_path = session_dir / "ai_strategy.py"
            out_path.write_text(code, encoding="utf-8")
            (session_dir / "request.txt").write_text(strategy_request, encoding="utf-8")
            strategy_path = out_path
            USER_LAST_STRATEGY[user_id] = {
                "strategy_request": strategy_request,
                "strategy_path": str(strategy_path),
                "generated_at": datetime.now().isoformat(),
            }
        except Exception:
            WEB_LOGGER.exception("backtest generate failed: job_id=%s user_id=%s", job_id, user_id)
            job.status = "error"
            job.error = "generate_failed"
            job.ended_at = datetime.now()
            job.progress = {"status": "error", "overall_progress": 1.0, "message": "生成失败"}
            _append_job_log(job, "生成失败", log_type="error")
            return

    if not strategy_path:
        job.status = "error"
        job.error = "strategy_not_found"
        job.ended_at = datetime.now()
        job.progress = {"status": "error", "overall_progress": 1.0, "message": "未找到策略"}
        _append_job_log(job, "未找到策略文件", log_type="error")
        return

    try:
        _validate_strategy_path_security(Path(strategy_path))
    except Exception:
        WEB_LOGGER.exception(
            "backtest strategy security check failed: job_id=%s user_id=%s path=%s",
            job_id,
            user_id,
            strategy_path,
        )
        job.status = "error"
        job.error = "strategy_security_violation"
        job.ended_at = datetime.now()
        job.progress = {"status": "error", "overall_progress": 1.0, "message": "策略安全校验失败"}
        _append_job_log(job, "策略安全校验失败", log_type="error")
        return

    try:
        job.progress = {"status": "running", "overall_progress": 0.2, "message": "执行回测"}
        _append_job_log(job, "执行回测")
        with CONFIG_LOCK:
            with _with_user_output_env(user_id):
                with _with_ai_stats_env():
                    executor = BacktestExecutor()
                    merged_df = executor.run(Path(strategy_path), start_time, end_time)
                    metrics = MetricsAnalyzer().compute(merged_df)
                    summary_df = executor.get_summary_df()

        job.progress = {"status": "running", "overall_progress": 0.9, "message": "写入结果"}
        _append_job_log(job, "写入结果")
        _finalize_job_outputs(
            job,
            merged_df=merged_df,
            summary_df=summary_df,
            metrics=metrics,
            strategy_path=Path(strategy_path),
            request_text=strategy_request or None,
        )

        job.status = "done"
        job.ended_at = datetime.now()
        job.progress = {"status": "done", "overall_progress": 1.0, "message": "完成"}
        _append_job_log(job, "完成")
    except Exception:
        WEB_LOGGER.exception("backtest run failed: job_id=%s user_id=%s", job_id, user_id)
        job.status = "error"
        job.error = "backtest_failed"
        job.ended_at = datetime.now()
        job.progress = {"status": "error", "overall_progress": 1.0, "message": "回测失败"}
        _append_job_log(job, "回测失败", log_type="error")


def _run_vip_job(job_id: str, user_id: str, payload: dict) -> None:
    with JOB_LOCK:
        job = JOB_STORE.get(job_id)
    if job is None:
        return

    job.status = "running"
    job.started_at = datetime.now()
    job.progress = {"status": "running", "overall_progress": 0.05, "message": "VIP优化中"}
    _append_job_log(job, "VIP优化中")

    cfg = get_config()
    start_time = _normalize_date(payload.get("start_time") or cfg.backtest.start_time)
    end_time = _normalize_date(payload.get("end_time") or cfg.backtest.end_time)
    cfg_max_iters = _parse_int_with_default(getattr(cfg.ai, "max_iters", 5), default=5)
    max_iters_raw = payload.get("max_iters", cfg_max_iters)
    max_iters = _parse_int_with_default(max_iters_raw, default=cfg_max_iters)
    max_iters = _clamp_int(max_iters, min_value=1, max_value=WEB_VIP_MAX_ITERS_LIMIT)

    cfg_candidate_default = _parse_int_with_default(getattr(cfg.ai, "candidates_per_iter", 1), default=1)
    candidate_raw = payload.get("candidate_count") or payload.get("candidates_per_iter") or cfg_candidate_default
    candidate_count = _parse_int_with_default(candidate_raw, default=cfg_candidate_default)
    candidate_count = _clamp_int(candidate_count, min_value=1, max_value=WEB_VIP_CANDIDATE_COUNT_LIMIT)

    cfg_workers_default = _parse_int_with_default(getattr(cfg.ai, "candidate_gen_workers", 0), default=0)
    workers_raw = payload.get("candidate_gen_workers", cfg_workers_default)
    candidate_gen_workers = _parse_int_with_default(workers_raw, default=cfg_workers_default)
    if candidate_gen_workers < 0:
        candidate_gen_workers = 0
    candidate_gen_workers = min(candidate_gen_workers, WEB_VIP_GEN_WORKERS_LIMIT, candidate_count)
    goal = payload.get("goal")
    target_value = payload.get("target_value")
    constraints = _goal_to_constraints(goal, target_value)
    strategy_request = str(payload.get("strategy_request") or "").strip()

    if not constraints:
        job.status = "error"
        job.error = "invalid_goal"
        job.ended_at = datetime.now()
        job.progress = {"status": "error", "overall_progress": 1.0, "message": "目标无效"}
        _append_job_log(job, "目标无效", log_type="warning")
        return

    try:
        with CONFIG_LOCK:
            with _with_user_output_env(user_id):
                engine = IterationEngine(
                    _build_llm_client(),
                    Path("strategies/templates/template.py"),
                    _get_user_output_root(user_id) / "ai_runs",
                    temperature=cfg.ai.temperature,
                    max_tokens=cfg.ai.max_tokens,
                )
                result = engine.run(
                    request=strategy_request,
                    constraints=constraints,
                    max_iters=max_iters,
                    start_time=start_time,
                    end_time=end_time,
                    name_hint="vip_strategy",
                    candidate_count=candidate_count,
                    candidate_gen_workers=(candidate_gen_workers if candidate_gen_workers > 0 else None),
                )

        vip_iters = []
        for item in result.iterations:
            metrics = item.get("metrics") or {}
            vip_iters.append(
                {
                    "metrics": {
                        "total_return": metrics.get("cum_return"),
                        "max_drawdown": metrics.get("max_drawdown"),
                        "sharpe_ratio": metrics.get("sharpe_ratio"),
                    }
                }
            )

        job.progress = {
            "status": "running",
            "overall_progress": 0.7,
            "message": "VIP优化完成，生成结果中",
            "details": {"vip": {"iterations": vip_iters}},
        }

        best_path = result.final_strategy_path
        if best_path is None and result.best_iteration > 0 and result.run_dir:
            guess = Path(result.run_dir) / "iterations" / f"iter_{result.best_iteration:03d}" / f"vip_strategy_iter_{result.best_iteration:03d}.py"
            if guess.exists():
                best_path = guess

        if best_path is None:
            raise RuntimeError("VIP优化未生成策略")

        try:
            _validate_strategy_path_security(Path(best_path))
        except Exception:
            WEB_LOGGER.exception(
                "vip strategy security check failed: job_id=%s user_id=%s path=%s",
                job_id,
                user_id,
                best_path,
            )
            job.status = "error"
            job.error = "strategy_security_violation"
            job.ended_at = datetime.now()
            job.progress = {"status": "error", "overall_progress": 1.0, "message": "策略安全校验失败"}
            _append_job_log(job, "策略安全校验失败", log_type="error")
            return

        with CONFIG_LOCK:
            with _with_user_output_env(user_id):
                with _with_ai_stats_env():
                    executor = BacktestExecutor()
                    merged_df = executor.run(Path(best_path), start_time, end_time)
                    metrics = MetricsAnalyzer().compute(merged_df)
                    summary_df = executor.get_summary_df()

        _finalize_job_outputs(
            job,
            merged_df=merged_df,
            summary_df=summary_df,
            metrics=metrics,
            strategy_path=Path(best_path),
            request_text=strategy_request,
        )

        job.status = "done"
        job.ended_at = datetime.now()
        job.progress = {
            "status": "done",
            "overall_progress": 1.0,
            "message": "VIP完成",
            "details": {"vip": {"iterations": vip_iters}},
        }
        _append_job_log(job, "VIP完成")
    except Exception:
        WEB_LOGGER.exception("vip run failed: job_id=%s user_id=%s", job_id, user_id)
        job.status = "error"
        job.error = "vip_failed"
        job.ended_at = datetime.now()
        job.progress = {"status": "error", "overall_progress": 1.0, "message": "VIP失败"}
        _append_job_log(job, "VIP失败", log_type="error")


@app.route("/api/status", methods=["GET"])
def get_status():
    """获取任务状态 - 需要登录"""
    if "user_id" not in session:
        return jsonify({"job_status": None}), 401

    user_id = session["user_id"]
    with JOB_LOCK:
        _prune_jobs_locked()
        job_id = USER_LAST_JOB.get(user_id)
        job = JOB_STORE.get(job_id) if job_id else None

    if job is None:
        return jsonify({"job_status": None})

    return jsonify(_build_legacy_status_payload(job))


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

    current_job._logs = []
    current_job._current_iter = 0
    current_job._max_iters = 1 if mode == "basic" else max_iters
    current_job._log_seq = 0

    def log(message, log_type="info"):
        current_job._log_seq += 1
        current_job._logs.append(
            {"seq": current_job._log_seq, "message": message, "type": log_type}
        )
        job_id = getattr(current_job, "job_id", "")
        prefix = f"job_id={job_id} " if job_id else ""
        _log_web(prefix + message, log_type=log_type)

    try:
        if mode == "basic":
            _run_generation_basic(
                log,
                request_text,
                name,
                start_time,
                end_time,
            )
        else:
            _run_generation_optimize(
                log,
                request_text,
                name,
                max_iters,
                start_time,
                end_time,
            )
    except Exception as e:
        log(f"错误: {str(e)}", "error")
        job_error = str(e)


def _run_generation_basic(
    log,
    request_text,
    name,
    start_time,
    end_time,
):
    """基础生成任务（无约束）"""
    global current_job, job_results, job_error

    log(f"开始生成策略: {name}", "info")
    log(f"需求: {request_text}", "info")
    log("模式: 基础生成（无约束）", "info")

    current_job._current_iter = 1

    engine = BasicAIEngine()
    result = engine.generate_and_backtest(
        request=request_text,
        strategy_name=name,
        start_time=start_time,
        end_time=end_time,
    )

    if result.get("success"):
        metrics = result.get("metrics") or {}
        log("生成完成", "success")
        log(f"收益率: {metrics.get('cum_return', 0):.2%}", "info")
        log(f"回撤: {metrics.get('max_drawdown', 0):.2%}", "info")
        log(f"夏普: {metrics.get('sharpe_ratio', 0):.2f}", "info")

        job_results = {
            "success": True,
            "best_metrics": metrics,
            "best_iteration": 1,
            "final_strategy_code": result.get("code", ""),
        }
        return

    err = result.get("error", "生成失败")
    log(f"错误: {err}", "error")
    job_error = err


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

    log(f"开始生成策略: {name}", "info")
    log(f"需求: {request_text}", "info")
    log("模式: 约束优化", "info")

    cfg = get_config()
    candidate_count = max(1, int(getattr(cfg.ai, "candidates_per_iter", 1)))
    candidate_gen_workers = max(0, int(getattr(cfg.ai, "candidate_gen_workers", 0)))

    # 解析约束
    log("解析约束条件...", "info")
    parser = ConstraintParser()
    constraints = parser.parse(request_text)
    for c in constraints:
        log(f"  - {c.metric} {c.op} {c.value}", "info")

    # 初始化组件
    log("初始化AI客户端...", "info")
    client = _build_llm_client()

    # 创建引擎
    template_path = Path("strategies") / "templates" / "template.py"
    output_dir = Path(cfg.ai.output_dir)

    class _WebIterationLogger:
        def __init__(self, log_fn):
            self._log = log_fn

        def log_iteration_start(self, iteration_num: int, max_iters_val: int):
            current_job._current_iter = iteration_num
            self._log(f"迭代 {iteration_num}/{max_iters_val}", "info")

        def log_code_generated(self, iteration_num: int, code_lines: int):
            pass

        def log_syntax_validated(self, iteration_num: int):
            pass

        def log_backtest_start(self, iteration_num: int):
            pass

        def log_backtest_complete(self, iteration_num: int, metrics: dict):
            pass

        def log_constraints_check(self, iteration_num: int, met: bool, failures: list):
            pass

    engine = IterationEngine(
        client,
        template_path,
        output_dir,
        temperature=cfg.ai.temperature,
        max_tokens=cfg.ai.max_tokens,
    )
    engine.iter_logger = _WebIterationLogger(log)

    # 运行迭代
    log("开始迭代优化...", "info")
    result = engine.run(
        request_text,
        constraints,
        max_iters,
        start_time,
        end_time,
        name_hint=name,
        candidate_count=candidate_count,
        candidate_gen_workers=(candidate_gen_workers if candidate_gen_workers > 0 else None),
    )

    if result.success:
        log(f"成功! 策略已保存: {result.final_strategy_path}", "success")
        if result.best_metrics:
            log(f"收益率: {result.best_metrics.get('cum_return', 0):.2%}", "info")
            log(f"回撤: {result.best_metrics.get('max_drawdown', 0):.2%}", "info")
            log(f"夏普: {result.best_metrics.get('sharpe_ratio', 0):.2f}", "info")

        # 读取生成的代码
        final_code = ""
        if result.final_strategy_path:
            final_code = result.final_strategy_path.read_text(encoding="utf-8")

        job_results = {
            "success": True,
            "best_metrics": result.best_metrics,
            "best_iteration": result.best_iteration,
            "final_strategy_code": final_code,
        }
    else:
        log(
            f"未满足约束。最佳迭代: {result.best_iteration}, 指标: {result.best_metrics}",
            "warning",
        )
        job_results = {
            "success": False,
            "best_metrics": result.best_metrics,
            "best_iteration": result.best_iteration,
            "message": "达到最大迭代次数，未满足所有约束",
        }
