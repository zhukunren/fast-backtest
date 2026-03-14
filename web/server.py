"""
Flask web server — Strategy Library.

Usage:
    python -m web.server
    python web/server.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from flask_cors import CORS

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from web.data_reader import (
    get_compare_net_values,
    get_strategy_detail,
    get_strategy_net_value,
    get_strategy_trades,
    list_strategies,
)

app = Flask(
    __name__,
    template_folder=str(Path(__file__).resolve().parent / "templates"),
)
CORS(app)

_output_root = _project_root / "output"


@app.route("/")
def index():
    return render_template("index.html")


# ---- Strategy list ----

@app.route("/api/strategies")
def api_strategies():
    return jsonify(list_strategies(_output_root))


# ---- Single strategy endpoints (keyed by module path) ----

@app.route("/api/strategies/<path:module>/detail")
def api_strategy_detail(module: str):
    data = get_strategy_detail(module, _output_root)
    if data is None:
        return jsonify({"error": "strategy not found"}), 404
    return jsonify(data)


@app.route("/api/strategies/<path:module>/net_value")
def api_strategy_net_value(module: str):
    data = get_strategy_net_value(module, _output_root)
    if data is None:
        return jsonify({"error": "no net value data"}), 404
    return jsonify(data)


@app.route("/api/strategies/<path:module>/trades")
def api_strategy_trades(module: str):
    data = get_strategy_trades(module, _output_root)
    if data is None:
        return jsonify({"error": "no trade data"}), 404
    return jsonify(data)


# ---- Multi-strategy comparison ----

@app.route("/api/compare")
def api_compare():
    """GET /api/compare?modules=a.b,c.d"""
    raw = request.args.get("modules", "")
    modules = [m.strip() for m in raw.split(",") if m.strip()]
    if len(modules) < 2:
        return jsonify({"error": "need at least 2 modules"}), 400
    data = get_compare_net_values(modules, _output_root)
    if data is None:
        return jsonify({"error": "no data"}), 404
    return jsonify(data)


def main():
    port = int(os.environ.get("WEB_PORT", "5000"))
    host = os.environ.get("WEB_HOST", "127.0.0.1")
    debug = os.environ.get("WEB_DEBUG", "1").strip().lower() in ("1", "true")
    print(f"Strategy Library: http://{host}:{port}")
    app.run(host=host, port=port, debug=debug)


if __name__ == "__main__":
    main()
