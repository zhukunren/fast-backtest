"""Authenticated upload and task polling for an existing JSHS Web service."""

from __future__ import annotations

import ipaddress
import math
import re
import time
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

import requests

from tools._support.strategies.strategy_publish_package import StrategyUpload


class PublishError(RuntimeError):
    """A remote request or its response failed."""


class WaitTimeout(PublishError):
    def __init__(self, progress: dict[str, Any]):
        super().__init__("等待超时；服务器任务继续运行，可使用 --task-id 继续查询。")
        self.progress = progress


def _reject_nonfinite(value: str):
    raise ValueError(f"nonfinite JSON number: {value}")


def positive_seconds(value: str | float) -> float:
    seconds = float(value)
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("时间参数必须是有限正数。")
    return seconds


def normalize_server_url(value: str, *, allow_http: bool = False) -> str:
    try:
        parsed = urlsplit(str(value).strip())
        host, port = parsed.hostname, parsed.port
    except ValueError as exc:
        raise PublishError("服务器地址无效。") from exc
    if (
        parsed.scheme not in {"http", "https"}
        or not host
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or any(ch.isspace() for ch in value)
        or "\\" in value
        or port == 0
    ):
        raise PublishError("服务器地址必须是 HTTP(S) 基础地址，不能包含账号、密码、查询参数或片段。")
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = host.casefold() == "localhost"
    if parsed.scheme == "http" and not loopback and not allow_http:
        raise PublishError("远程服务器默认要求 HTTPS；受信任内网或 VPN 的 HTTP 部署可显式使用 --allow-http。")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", ""))


def validate_task_id(task_id: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", task_id):
        raise PublishError("任务编号无效。")
    return task_id


def task_failed(progress: dict[str, Any]) -> bool:
    return progress.get("status") in {"failed", "cancelled"} or bool(progress.get("failed"))


class StrategyPublishClient:
    def __init__(
        self,
        server: str,
        token: str,
        *,
        timeout: float = 60,
        allow_http: bool = False,
        session: requests.Session | None = None,
    ):
        self.server = normalize_server_url(server, allow_http=allow_http)
        if not token or token != token.strip() or "\r" in token or "\n" in token:
            raise PublishError("请在令牌环境变量中提供非空且不含首尾空白或换行的 WEB_ADMIN_TOKEN。")
        self._token = token
        self.timeout = positive_seconds(timeout)
        self.session = session if session is not None else requests.Session()

    def close(self) -> None:
        self.session.close()

    def _request(self, method: str, path: str, *, timeout: float | None = None, **kwargs) -> dict[str, Any]:
        effective = self.timeout if timeout is None else min(self.timeout, positive_seconds(timeout))
        try:
            response = self.session.request(
                method,
                self.server + path,
                headers={"X-Web-Admin-Token": self._token},
                timeout=(min(10.0, effective), effective),
                allow_redirects=False,
                **kwargs,
            )
        except requests.RequestException as exc:
            message = "请求超时" if isinstance(exc, requests.Timeout) else "网络请求失败"
            next_step = "上传或回测提交结果可能尚未确认。" if method == "POST" else "可使用同一任务编号继续查询。"
            raise PublishError(f"{message}；未自动重试。{next_step}") from exc
        try:
            if 300 <= response.status_code < 400:
                raise PublishError("服务器返回重定向；请直接配置最终服务地址后重试。")
            try:
                payload = response.json(parse_constant=_reject_nonfinite)
            except ValueError as exc:
                raise PublishError(f"服务器返回非 JSON 响应（HTTP {response.status_code}）。") from exc
            if not 200 <= response.status_code < 300:
                detail = (
                    payload.get("error", payload.get("message", "request_failed"))
                    if isinstance(payload, dict)
                    else "request_failed"
                )
                detail = str(detail).replace(self._token, "<redacted>")[:500]
                raise PublishError(f"HTTP {response.status_code}: {detail}")
            if not isinstance(payload, dict):
                raise PublishError("服务器 JSON 响应必须是对象。")
            return payload
        finally:
            response.close()

    def upload(self, package: StrategyUpload, *, overwrite: bool = False) -> dict[str, Any]:
        payload = self._request(
            "POST",
            "/api/admin/strategies/upload",
            data={"strategy_name": package.name, "overwrite": "1" if overwrite else "0"},
            files={"file": (package.name + ".zip", package.content, "application/zip")},
        )
        strategy = payload.get("strategy")
        if payload.get("ok") is not True or not isinstance(strategy, dict) or strategy.get("name") != package.name:
            raise PublishError("上传响应缺少成功标识或策略名称不匹配。")
        return strategy

    @staticmethod
    def _progress(payload: Any, *, task_id: str | None = None) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise PublishError("服务器响应缺少任务进度。")
        returned_id = payload.get("task_id")
        if not isinstance(returned_id, str):
            raise PublishError("服务器响应缺少任务编号。")
        validate_task_id(returned_id)
        if task_id is not None and returned_id != task_id:
            raise PublishError("服务器返回了其他任务的状态。")
        if type(payload.get("running")) is not bool or not isinstance(payload.get("status"), str):
            raise PublishError("服务器任务响应缺少 running/status 字段。")
        if not payload["running"] and payload["status"] not in {"completed", "failed", "cancelled"}:
            raise PublishError("服务器返回未知终态。")
        if payload["running"] and payload["status"] in {"completed", "failed", "cancelled"}:
            raise PublishError("服务器任务终态与 running 字段冲突。")
        return payload

    def submit_backtest(self, name: str) -> dict[str, Any]:
        payload = self._request("POST", "/api/strategy-runs", json={"names": [name]})
        return self._progress(payload.get("progress"))

    def task_status(self, task_id: str, *, timeout: float | None = None) -> dict[str, Any]:
        task_id = validate_task_id(task_id)
        payload = self._request("GET", "/api/strategy-runs/" + quote(task_id, safe=""), timeout=timeout)
        return self._progress(payload, task_id=task_id)

    def wait(self, progress: dict[str, Any], *, timeout: float = 1800, poll_interval: float = 2) -> dict[str, Any]:
        deadline = time.monotonic() + positive_seconds(timeout)
        poll_interval = positive_seconds(poll_interval)
        while progress["running"]:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise WaitTimeout(progress)
            time.sleep(min(poll_interval, remaining))
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise WaitTimeout(progress)
            progress = self.task_status(progress["task_id"], timeout=remaining)
        return progress
