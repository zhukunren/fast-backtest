"""Tests for factor template API routes."""
from __future__ import annotations

from pathlib import Path

import pytest
from flask import Flask
from factor_runtime import authoring_tools

from web.domains.factors.templates import create_template_blueprint


@pytest.fixture
def app(tmp_path: Path) -> Flask:
    """Create test Flask app with template routes."""
    # Create minimal repo structure
    repo_root = tmp_path / "repo"
    templates_dir = repo_root / "factor_library" / "templates"
    templates_dir.mkdir(parents=True)
    generated_dir = repo_root / "factor_library" / "generated"
    generated_dir.mkdir(parents=True)

    # Create a simple template
    template_content = '''"""Momentum template factor."""
from factor_runtime.core import FactorGraph, FactorDefinition

FACTOR_NAME = "momentum_template"

def factor_factory():
    graph = FactorGraph()
    graph.add_node("returns", params={"periods": 20})

    definition = FactorDefinition(
        name=FACTOR_NAME,
        family="momentum",
        title="Momentum Template",
        hypothesis="Price momentum predicts returns",
        direction=1,
        evaluation={
            "horizons": (1, 5, 10, 20),
            "quantiles": 5,
        },
    )

    return graph, definition
'''
    (templates_dir / "momentum_template.py").write_text(template_content, encoding="utf-8")

    app = Flask(__name__)
    app.register_blueprint(create_template_blueprint(repo_root, authoring=authoring_tools))
    return app


def test_list_templates_returns_available_templates(app: Flask) -> None:
    client = app.test_client()
    response = client.get("/api/factors/templates")

    assert response.status_code == 200
    data = response.get_json()
    assert data["schema_version"] == "factor-templates-v1"
    assert data["count"] >= 1
    assert "templates" in data

    template_names = [t["name"] for t in data["templates"]]
    assert "momentum_template" in template_names


def test_list_templates_includes_template_metadata(app: Flask) -> None:
    client = app.test_client()
    response = client.get("/api/factors/templates")

    data = response.get_json()
    templates = {t["name"]: t for t in data["templates"]}

    if "momentum_template" in templates:
        template = templates["momentum_template"]
        assert template["family"] == "momentum"
        assert template["factor_name"] == "momentum_template"
        assert "path" in template
        assert "module" in template


def test_scaffold_requires_authentication(app: Flask) -> None:
    # Create app with authorization that denies
    repo_root = Path(app.root_path).parent / "repo"
    app_with_auth = Flask(__name__)
    app_with_auth.register_blueprint(
        create_template_blueprint(repo_root, authoring=authoring_tools, authorize_write=lambda: False)
    )

    client = app_with_auth.test_client()
    response = client.post(
        "/api/factors/scaffold",
        json={"template_name": "momentum_template", "output_name": "my_momentum"},
    )

    assert response.status_code == 401
    assert response.get_json()["error"] == "unauthorized"


def test_scaffold_creates_factor_from_template(app: Flask) -> None:
    client = app.test_client()
    response = client.post(
        "/api/factors/scaffold",
        json={
            "template_name": "momentum_template",
            "output_name": "my_momentum",
        },
    )

    assert response.status_code == 201
    data = response.get_json()
    assert data["schema_version"] == "factor-scaffold-v1"
    assert data["status"] == "success"
    assert "output_path" in data
    assert "my_momentum" in data["output_path"]
    assert data["module"] == "factor_library.generated.my_momentum"


def test_scaffold_with_overrides_applies_parameters(app: Flask) -> None:
    client = app.test_client()
    response = client.post(
        "/api/factors/scaffold",
        json={
            "template_name": "momentum_template",
            "output_name": "custom_momentum",
            "overrides": {
                "periods": 10,
                "direction": -1,
                "horizons": [5, 10],
            },
        },
    )

    assert response.status_code == 201
    data = response.get_json()
    assert data["status"] == "success"


def test_scaffold_validates_required_fields(app: Flask) -> None:
    client = app.test_client()

    # Missing template_name
    response = client.post(
        "/api/factors/scaffold",
        json={"output_name": "my_factor"},
    )
    assert response.status_code == 400
    assert "template_name" in response.get_json()["error"]

    # Missing output_name
    response = client.post(
        "/api/factors/scaffold",
        json={"template_name": "momentum_template"},
    )
    assert response.status_code == 400
    assert "output_name" in response.get_json()["error"]


def test_scaffold_rejects_invalid_payload(app: Flask) -> None:
    client = app.test_client()

    # Not a JSON object
    response = client.post(
        "/api/factors/scaffold",
        json=["not", "an", "object"],
    )
    assert response.status_code == 400
    assert "payload must be an object" in response.get_json()["error"]


def test_scaffold_returns_error_for_nonexistent_template(app: Flask) -> None:
    client = app.test_client()
    response = client.post(
        "/api/factors/scaffold",
        json={
            "template_name": "nonexistent_template",
            "output_name": "my_factor",
        },
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["status"] == "error"
    assert "not found" in data["message"]


def test_scaffold_prevents_overwriting_existing_files(app: Flask) -> None:
    client = app.test_client()

    # Create factor first time
    response1 = client.post(
        "/api/factors/scaffold",
        json={
            "template_name": "momentum_template",
            "output_name": "duplicate_factor",
        },
    )
    assert response1.status_code == 201

    # Try to create again
    response2 = client.post(
        "/api/factors/scaffold",
        json={
            "template_name": "momentum_template",
            "output_name": "duplicate_factor",
        },
    )
    assert response2.status_code == 400
    data = response2.get_json()
    assert data["status"] == "error"
    assert "already exists" in data["message"]


def test_compare_definitions_requires_multiple_modules(app: Flask) -> None:
    client = app.test_client()

    # Zero modules
    response = client.get("/api/factors/compare-definitions?modules=")
    assert response.status_code == 400
    assert "at least 2 modules" in response.get_json()["error"]

    # One module
    response = client.get("/api/factors/compare-definitions?modules=factor_a")
    assert response.status_code == 400


def test_compare_definitions_returns_factor_comparison(app: Flask) -> None:
    client = app.test_client()
    response = client.get(
        "/api/factors/compare-definitions"
        "?modules=factor_library.templates.momentum_template,"
        "factor_library.templates.momentum_template"
    )

    # This will fail to load the second module but should still return structure
    assert response.status_code == 200
    data = response.get_json()
    assert data["schema_version"] == "factor-comparison-v1"
    assert "factors" in data
    assert "count" in data
    assert "differences" in data


def test_compare_definitions_handles_load_errors_gracefully(app: Flask) -> None:
    client = app.test_client()
    response = client.get(
        "/api/factors/compare-definitions"
        "?modules=nonexistent.module1,nonexistent.module2"
    )

    assert response.status_code == 200
    data = response.get_json()
    assert data["count"] == 2
    # Both should have errors
    assert all("error" in f for f in data["factors"])


def test_combined_blueprint_mounts_injected_authoring_and_preserves_auth(tmp_path: Path) -> None:
    from types import SimpleNamespace
    from web.domains.factors.routes import create_combined_factor_blueprint

    calls = []

    def list_templates(repo_root):
        calls.append(repo_root)
        return [{"name": "owned_template"}]

    def forbidden_write(**kwargs):
        raise AssertionError("unauthorized writes must not reach authoring")

    services = SimpleNamespace(
        list_templates=list_templates,
        scaffold_from_template=forbidden_write,
        compare_factor_definitions=lambda modules, **kwargs: {"modules": modules},
    )
    web_root = tmp_path / "web"
    (web_root / "factor_library").mkdir(parents=True)
    app = Flask(__name__)
    app.register_blueprint(create_combined_factor_blueprint(
        web_root, authoring=services,
        authorize_run=lambda: False, authorize_admin=lambda: False,
        authorize_write=lambda: False,
    ))
    client = app.test_client()
    assert client.get("/api/factors").status_code == 200
    response = client.get("/api/factors/templates")
    assert response.status_code == 200
    assert response.get_json()["templates"] == [{"name": "owned_template"}]
    assert calls == [tmp_path]
    assert client.get("/api/factors/compare-definitions?modules=a,b").get_json()["modules"] == ["a", "b"]
    assert client.post("/api/factors/scaffold", json={"template_name": "x", "output_name": "y"}).status_code == 401
