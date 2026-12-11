from __future__ import annotations

from pathlib import Path

from flask import Flask

from tests.support.factor_candidate_server import build_candidate_app
from tests.support.factor_web_fixture import build_factor_artifacts, publish_factor
from web.domains.factors.catalog import FactorLibrary
from web.domains.factors.generation import FactorGenerationStore
from web.domains.factors.routes import create_factor_blueprint
from web.shared.research_tasks import ResearchTaskCoordinator
from web.shared.routes import create_task_blueprint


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
    assert catalog.get_json()["capabilities"]["evaluation"] is True
    assert client.get("/api/factors/factor_a").get_json()["schema_version"] == "factor-detail-v1"
    assert client.get("/api/factors/factor_a/ic").get_json()["schema_version"] == "factor-daily-ic-v1"
    comparison = client.get("/api/factors/compare?names=factor_a,factor_b")
    assert comparison.status_code == 200
    assert comparison.get_json()["comparable"] is True
    assert client.get("/api/factors/compare?names=factor_a").status_code == 400


def test_factor_run_returns_typed_task_id_and_task_routes_are_scoped(tmp_path: Path, monkeypatch) -> None:
    app, _coordinator = _app(tmp_path)
    client = app.test_client()
    submitted = client.post("/api/factor-runs", json={"target_names": ["factor_a"], "run_contract_hash": "a" * 64})
    assert submitted.status_code == 202
    task = submitted.get_json()
    assert task["kind"] == "factor_evaluation"
    task_id = task["task_id"]
    monkeypatch.setenv("WEB_ACCESS_TOKEN", "site-reader")
    headers = {"X-Web-Access-Token": "site-reader"}
    assert client.get(f"/api/tasks/{task_id}").status_code == 401
    assert client.post(f"/api/tasks/{task_id}/cancel", json={}).status_code == 401
    assert (
        client.post(
            f"/api/tasks/{task_id}/cancel", headers={**headers, "Origin": "https://example.invalid"}, json={}
        ).status_code
        == 403
    )
    assert client.get(f"/api/tasks/{task_id}", headers=headers).get_json()["task_id"] == task_id
    busy = client.post("/api/factor-runs", json={"target_names": ["factor_b"], "run_contract_hash": "b" * 64})
    assert busy.status_code == 409
    cancelled = client.post(f"/api/tasks/{task_id}/cancel", headers=headers, json={"reason": "test"})
    assert cancelled.status_code == 200
    assert cancelled.get_json()["status"] == "cancelled"


def test_candidate_server_keeps_existing_strategy_catalog_readable(tmp_path: Path) -> None:
    app = build_candidate_app(tmp_path)
    client = app.test_client()
    catalog = client.get("/api/strategies")
    retired_status = client.get("/api/backtest/status")
    assert catalog.status_code == 200
    assert catalog.get_json()["items"]
    assert retired_status.status_code == 404


def test_factor_resources_pin_generation_after_current_changes(tmp_path: Path) -> None:
    app, _coordinator = _app(tmp_path)
    client = app.test_client()
    detail = client.get("/api/factors/factor_a").get_json()
    old_generation = detail["item"]["generation"]
    root = tmp_path / "factor-library"
    factor_dir = root / "factor_a"
    source = build_factor_artifacts(root, factor_dir, mean_rank_ic=-0.3)
    FactorGenerationStore(factor_dir).publish("generation-new", source)
    current = client.get("/api/factors/factor_a/ic").get_json()
    pinned = client.get(f"/api/factors/factor_a/ic?generation={old_generation}").get_json()
    assert current["records"][0]["rank_ic"] == -0.3
    assert pinned["records"][0]["rank_ic"] == 0.12
    assert client.get("/api/factors/factor_a/ic?generation=").get_json() == current
    assert client.get("/api/factors/factor_a/ic?generation=missing").status_code == 409


def test_detail_uses_catalog_item_generation_during_activation(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "factor-library"
    factor_dir = publish_factor(root, name="factor_a", generation_id="old")
    library = FactorLibrary(root)
    old_item = library.item("factor_a")
    source = build_factor_artifacts(root, factor_dir, mean_rank_ic=-0.3)
    FactorGenerationStore(factor_dir).publish("new", source)
    monkeypatch.setattr(library, "item", lambda _name: old_item)
    detail = library.detail("factor_a")
    assert detail["item"]["generation"] == detail["contract_identity"]["generation"] == "old"
    assert detail["factor_metrics"]["metrics"][0]["mean_rank_ic"] == 0.12
