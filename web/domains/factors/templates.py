"""Factor template and authoring tool routes."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from flask import Blueprint, jsonify, request

from core.factor_authoring import FactorAuthoring


class _TemplateRouteHandlers:
    def __init__(
        self,
        repo_root: Path,
        *,
        authoring: FactorAuthoring,
        authorize_write: Callable[[], bool] | None,
    ) -> None:
        self.repo_root = repo_root
        self.authoring = authoring
        self.authorize_write = authorize_write

    def list_templates(self):
        """GET /api/factors/templates - List all available factor templates."""
        try:
            templates = self.authoring.list_templates(self.repo_root)
            return jsonify({
                "schema_version": "factor-templates-v1",
                "templates": templates,
                "count": len(templates),
            })
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    def scaffold(self):
        """POST /api/factors/scaffold - Create factor from template."""
        if self.authorize_write is not None and not self.authorize_write():
            return jsonify({"error": "unauthorized"}), 401

        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify({"error": "payload must be an object"}), 400

        template_name = body.get("template_name")
        output_name = body.get("output_name")
        overrides = body.get("overrides")

        if not template_name or not isinstance(template_name, str):
            return jsonify({"error": "template_name is required"}), 400
        if not output_name or not isinstance(output_name, str):
            return jsonify({"error": "output_name is required"}), 400
        if overrides is not None and not isinstance(overrides, dict):
            return jsonify({"error": "overrides must be an object"}), 400

        try:
            result = self.authoring.scaffold_from_template(
                template_name=template_name,
                output_name=output_name,
                repo_root=self.repo_root,
                overrides=overrides,
            )

            if result.get("status") == "error":
                return jsonify(result), 400

            return jsonify({
                "schema_version": "factor-scaffold-v1",
                **result,
            }), 201
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    def compare_definitions(self):
        """GET /api/factors/compare-definitions - Compare multiple factor definitions."""
        modules_param = request.args.get("modules", "")
        modules = [m.strip() for m in modules_param.split(",") if m.strip()]

        if len(modules) < 2:
            return jsonify({
                "error": "at least 2 modules required for comparison"
            }), 400

        try:
            result = self.authoring.compare_factor_definitions(modules, repo_root=self.repo_root)
            return jsonify({
                "schema_version": "factor-comparison-v1",
                **result,
            })
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500


def create_template_blueprint(
    repo_root: Path,
    *,
    authoring: FactorAuthoring,
    authorize_write: Callable[[], bool] | None = None,
) -> Blueprint:
    """Create blueprint for factor template and authoring routes.

    Args:
        repo_root: Repository root directory
        authoring: Explicit factor-owned service implementation supplied by the host
        authorize_write: Optional authorization callback for write operations

    Returns:
        Flask blueprint with template routes
    """
    handlers = _TemplateRouteHandlers(repo_root, authoring=authoring, authorize_write=authorize_write)
    blueprint = Blueprint("factor_templates", __name__)

    blueprint.add_url_rule(
        "/api/factors/templates",
        "list_templates",
        handlers.list_templates,
        methods=["GET"],
    )
    blueprint.add_url_rule(
        "/api/factors/scaffold",
        "scaffold_factor",
        handlers.scaffold,
        methods=["POST"],
    )
    blueprint.add_url_rule(
        "/api/factors/compare-definitions",
        "compare_definitions",
        handlers.compare_definitions,
        methods=["GET"],
    )

    return blueprint


__all__ = ["create_template_blueprint"]
