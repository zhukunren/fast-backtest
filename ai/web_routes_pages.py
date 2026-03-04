"""
Page/login/static route handlers for the AI web server.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from flask import abort, redirect, render_template_string, send_from_directory, url_for


@dataclass
class WebPagesRoutesRuntime:
    frontend_dist_dir: Path
    login_template: str
    get_auth_system: object
    client_ip: object
    login_rate_limited: object
    record_login_failure: object
    clear_login_failures: object
    build_csrf_token: object


def index_handler(*, session_data, login_endpoint: str, runtime: WebPagesRoutesRuntime):
    if "user_id" not in session_data:
        return redirect(url_for(login_endpoint))
    if not runtime.frontend_dist_dir.exists():
        return "frontend_dist missing", 500
    return send_from_directory(runtime.frontend_dist_dir, "index.html")


def login_handler(
    *,
    method: str,
    session_data,
    form_data: Mapping[str, object],
    dashboard_endpoint: str,
    runtime: WebPagesRoutesRuntime,
):
    if method == "GET":
        if "user_id" in session_data:
            return redirect(url_for(dashboard_endpoint))
        return render_template_string(runtime.login_template, error=None)

    user_id = str(form_data.get("user_id", "")).strip()
    password = str(form_data.get("password", "")).strip()
    client_ip = runtime.client_ip()
    if runtime.login_rate_limited(client_ip):
        return render_template_string(runtime.login_template, error="登录尝试过多，请稍后再试")

    auth_system = runtime.get_auth_system()
    user_profile = auth_system.authenticate(user_id, password)
    if user_profile is None:
        runtime.record_login_failure(client_ip)
        return render_template_string(runtime.login_template, error="用户名或密码错误")

    runtime.clear_login_failures(client_ip)
    effective_role = user_profile.get_effective_role()

    session_data.clear()
    session_data["user_id"] = user_profile.user_id
    session_data["username"] = user_profile.username
    session_data["role"] = effective_role.value
    session_data["vip_until"] = user_profile.vip_until.isoformat() if user_profile.vip_until else None
    session_data["csrf_token"] = runtime.build_csrf_token()
    session_data.permanent = True

    return redirect(url_for(dashboard_endpoint))


def logout_handler(*, session_data, login_endpoint: str):
    session_data.clear()
    return redirect(url_for(login_endpoint))


def serve_frontend_assets_handler(*, filename: str, runtime: WebPagesRoutesRuntime):
    if not runtime.frontend_dist_dir.exists():
        abort(404)
    return send_from_directory(runtime.frontend_dist_dir / "assets", filename)


def serve_frontend_css_handler(*, runtime: WebPagesRoutesRuntime):
    if not runtime.frontend_dist_dir.exists():
        abort(404)
    return send_from_directory(runtime.frontend_dist_dir, "index.css")


def serve_frontend_handler(*, runtime: WebPagesRoutesRuntime):
    if not runtime.frontend_dist_dir.exists():
        return "frontend_dist missing", 500
    return send_from_directory(runtime.frontend_dist_dir, "index.html")


def serve_frontend_routes_handler(*, path: str, runtime: WebPagesRoutesRuntime):
    if not runtime.frontend_dist_dir.exists():
        return "frontend_dist missing", 500
    file_path = runtime.frontend_dist_dir / path
    if path and file_path.is_file():
        return send_from_directory(runtime.frontend_dist_dir, path)
    return send_from_directory(runtime.frontend_dist_dir, "index.html")


__all__ = [
    "WebPagesRoutesRuntime",
    "index_handler",
    "login_handler",
    "logout_handler",
    "serve_frontend_assets_handler",
    "serve_frontend_css_handler",
    "serve_frontend_handler",
    "serve_frontend_routes_handler",
]
