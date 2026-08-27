from __future__ import annotations

from pathlib import Path

from flask import Flask

from tests_support.factor_candidate_server import build_candidate_app
from tests_support.factor_web_fixture import publish_factor
from web.domains.factors.catalog import FactorLibrary
from web.domains.factors.routes import create_factor_blueprint
from web.shared.routes import create_task_blueprint
from web.shared.task_coordinator import ResearchTaskCoordinator


def _app(tmp_path: Path) -> tuple[Flask, ResearchTaskCoordinator]:
    root = tmp_path / "factor-library"
    publish_factor(root, name="factor_a", generation_id="generation-a")
    publish_factor(root, name="factor_b", generation_id="generation-b")
    coordinator = ResearchTaskCoordinator(tmp_path / "tasks.sqlite3")
    app = Flask(__name__)
    app.register_blueprint(create_factor_blueprint(FactorLibrary(root), coordinator))
    app.register_blueprint(create_task_blueprint(coordinator))
    return app, coordinator


def test_candidate_factor_routes_keep_factor_payloads_separate(tmp_path: Path) -> None:
    app, _coordinator = _app(tmp_path)
    client = app.test_client()
    catalog = client.get("/api/factors")
    assert catalog.status_code == 200
    assert catalog.get_json()["schema_version"] == "factor-catalog-v1"
    assert client.get("/api/factors/factor_a").get_json()["schema_version"] == "factor-detail-v1"
    assert client.get("/api/factors/factor_a/ic").get_json()["schema_version"] == "factor-daily-ic-v1"
    comparison = client.get("/api/factors/compare?names=factor_a,factor_b")
    assert comparison.status_code == 200
    assert comparison.get_json()["comparable"] is True
    assert client.get("/api/factors/compare?names=factor_a").status_code == 400


def test_factor_run_returns_typed_task_id_and_task_routes_are_scoped(tmp_path: Path) -> None:
    app, _coordinator = _app(tmp_path)
    client = app.test_client()
    submitted = client.post(
        "/api/factor-runs",
        json={"target_names": ["factor_a"], "run_contract_hash": "a" * 64},
    )
    assert submitted.status_code == 202
    task = submitted.get_json()
    assert task["kind"] == "factor_evaluation"
    task_id = task["task_id"]
    assert client.get(f"/api/tasks/{task_id}").get_json()["task_id"] == task_id
    busy = client.post(
        "/api/factor-runs",
        json={"target_names": ["factor_b"], "run_contract_hash": "b" * 64},
    )
    assert busy.status_code == 409
    cancelled = client.post(f"/api/tasks/{task_id}/cancel", json={"reason": "test"})
    assert cancelled.status_code == 200
    assert cancelled.get_json()["status"] == "cancelled"


def test_candidate_server_keeps_existing_strategy_catalog_readable(tmp_path: Path) -> None:
    app = build_candidate_app(tmp_path)
    client = app.test_client()
    catalog = client.get("/api/library")
    status = client.get("/api/backtest/status")
    assert catalog.status_code == 200
    assert catalog.get_json()["items"]
    assert status.status_code == 200
    assert status.get_json() == {"running": False, "status": "idle", "task_id": None, "results": []}
