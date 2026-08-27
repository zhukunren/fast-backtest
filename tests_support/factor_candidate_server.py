"""Local-only candidate factor API server for browser verification."""
from __future__ import annotations

import argparse
from pathlib import Path
import tempfile

from flask import Flask, jsonify

from tests_support.factor_web_fixture import publish_factor
from web.domains.factors.catalog import FactorLibrary
from web.domains.factors.routes import create_factor_blueprint
from web.library_catalog import get_library_catalog_summary
from web.shared.routes import create_task_blueprint
from web.shared.task_coordinator import ResearchTaskCoordinator


def build_candidate_app(root: Path) -> Flask:
    library_root = root / "factor-library"
    publish_factor(library_root, name="quality_factor", generation_id="quality-generation")
    publish_factor(library_root, name="momentum_factor", generation_id="momentum-generation")
    publish_factor(library_root, name="value_factor", generation_id="value-generation")
    coordinator = ResearchTaskCoordinator(root / "tasks.sqlite3")
    app = Flask(__name__)

    @app.get("/api/library")
    def strategy_catalog():
        """Keep the existing strategy catalog readable in the candidate shell."""
        return jsonify(get_library_catalog_summary())

    @app.get("/api/backtest/status")
    def backtest_status():
        """Expose an idle typed status for the read-only strategy workspace."""
        return jsonify({"running": False, "status": "idle", "task_id": None, "results": []})

    app.register_blueprint(create_factor_blueprint(FactorLibrary(library_root), coordinator))
    app.register_blueprint(create_task_blueprint(coordinator))
    return app


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the candidate factor API for local browser verification.")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="factor-candidate-") as temporary:
        app = build_candidate_app(Path(temporary))
        app.run(host="127.0.0.1", port=args.port, debug=False, use_reloader=False, threaded=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
