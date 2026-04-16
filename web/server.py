"""
Flask Web 服务 — 策略库回测展示系统。

Usage:
    python -m web
    python web/server.py
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from flask_cors import CORS

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from web.library import (
    LIBRARY_ROOT,
    clear_library_cache,
    compute_derived_metrics,
    get_library_daily_holdings,
    get_library_catalog,
    get_library_detail,
    get_library_net_value,
    get_library_position_changes,
    get_library_trades,
    get_progress,
    is_running,
    start_library_backtest,
)

app = Flask(
    __name__,
    template_folder=str(Path(__file__).resolve().parent / "templates"),
)
CORS(app)

_SAFE_NAME = re.compile(r"^[a-zA-Z0-9_\-]+$")


def _valid_name(name: str) -> bool:
    return bool(_SAFE_NAME.match(name))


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


# ---- 首页 ----

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/strategy/<name>")
@app.route("/strategy/<name>/")
def strategy_detail(name: str):
    if not _valid_name(name):
        return "invalid name", 400
    return render_template("index.html")


@app.route("/compare")
@app.route("/compare/")
def compare_page():
    return render_template("index.html")


# ---- 策略库列表 ----

@app.route("/api/library")
def api_library():
    return jsonify(get_library_catalog())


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


# ---- 回测执行 ----

@app.route("/api/backtest/run", methods=["POST"])
def api_backtest_run():
    if is_running():
        return jsonify({"error": "backtest_running", "progress": get_progress()}), 409

    data = request.get_json(silent=True) or {}
    names = data.get("names")
    if names is not None:
        if not isinstance(names, list):
            return jsonify({"error": "names must be a list"}), 400
        for n in names:
            if not _valid_name(n):
                return jsonify({"error": f"invalid name: {n}"}), 400

    raw_date_overrides = data.get("date_overrides")
    date_overrides: dict[str, dict[str, str]] | None = None
    if raw_date_overrides is not None:
        if not isinstance(raw_date_overrides, dict):
            return jsonify({"error": "date_overrides must be an object"}), 400
        date_overrides = {}
        for name, payload in raw_date_overrides.items():
            if not _valid_name(name):
                return jsonify({"error": f"invalid name: {name}"}), 400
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
        return jsonify({"error": "no strategies or already running"}), 400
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


def main():
    port = int(os.environ.get("WEB_PORT", "5000"))
    host = os.environ.get("WEB_HOST", "127.0.0.1")
    debug = os.environ.get("WEB_DEBUG", "1").strip().lower() in ("1", "true")
    print(f"Strategy Library: http://{host}:{port}")
    app.run(host=host, port=port, debug=debug)


if __name__ == "__main__":
    main()
