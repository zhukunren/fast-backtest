"""Factor catalog routes and explicitly gated factor mutations."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from flask import Blueprint, jsonify, request

from web.shared.task_coordinator import ResearchTaskCoordinator, ResourceBusyError

from .catalog import FactorLibrary
from .templates import create_template_blueprint


class _FactorRouteHandlers:
    def __init__(
        self,
        library: FactorLibrary,
        coordinator: ResearchTaskCoordinator,
        *,
        authorize_run: Callable[[], bool] | None,
        authorize_admin: Callable[[], bool] | None,
    ) -> None:
        self.library = library
        self.coordinator = coordinator
        self.authorize_run = authorize_run
        self.authorize_admin = authorize_admin

    def catalog(self):
        payload = self.library.catalog()
        payload["capabilities"] = {
            "evaluation": self.authorize_run is None,
        }
        return jsonify(payload)

    def health(self):
        return jsonify(self.library.health_all())

    def compare(self):
        names = [name.strip() for name in str(request.args.get("names") or "").split(",") if name.strip()]
        try:
            return jsonify(self.library.compare(names))
        except (ValueError, RuntimeError) as exc:
            return jsonify({"error": str(exc)}), 400

    def detail(self, name: str):
        try:
            payload = self.library.detail(name)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        if payload is None:
            return jsonify({"error": "factor not found"}), 404
        return jsonify(payload)

    def _resource(self, name: str, filename: str):
        try:
            payload = self.library.resource(name, filename)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except RuntimeError as exc:
            return jsonify({"error": str(exc)}), 409
        if payload is None:
            return jsonify({"error": "factor not found"}), 404
        return jsonify(payload)

    def ic(self, name: str):
        return self._resource(name, "daily_ic.json")

    def layers(self, name: str):
        return self._resource(name, "layer_returns.json")

    def exposures(self, name: str):
        return self._resource(name, "exposure_report.json")

    def submit(self):
        if self.authorize_run is not None and not self.authorize_run():
            return jsonify({"error": "unauthorized"}), 401
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify({"error": "payload must be an object"}), 400
        names = body.get("target_names")
        if not isinstance(names, list):
            return jsonify({"error": "target_names must be a list"}), 400
        unknown = sorted({str(name) for name in names} - set(self.library.names()), key=str.casefold)
        if unknown:
            return jsonify({"error": f"unknown factors: {unknown}"}), 400
        try:
            task = self.coordinator.submit(
                kind="factor_evaluation",
                target_names=names,
                run_contract_hash=str(body.get("run_contract_hash") or ""),
            )
        except (ValueError, ResourceBusyError) as exc:
            return jsonify({"error": str(exc)}), 409
        return jsonify(task.to_dict()), 202

    def activate(self, name: str, generation_id: str):
        if self.authorize_admin is not None and not self.authorize_admin():
            return jsonify({"error": "unauthorized"}), 401
        try:
            return jsonify(self.library.activate(name, generation_id))
        except (ValueError, RuntimeError) as exc:
            return jsonify({"error": str(exc)}), 400


def create_factor_blueprint(
    library: FactorLibrary,
    coordinator: ResearchTaskCoordinator,
    *,
    authorize_run: Callable[[], bool] | None = None,
    authorize_admin: Callable[[], bool] | None = None,
) -> Blueprint:
    handlers = _FactorRouteHandlers(
        library,
        coordinator,
        authorize_run=authorize_run,
        authorize_admin=authorize_admin,
    )
    blueprint = Blueprint("factors", __name__)
    blueprint.add_url_rule("/api/factors", "factor_catalog", handlers.catalog, methods=["GET"])
    blueprint.add_url_rule("/api/factors/health", "factor_health", handlers.health, methods=["GET"])
    blueprint.add_url_rule("/api/factors/compare", "factor_compare", handlers.compare, methods=["GET"])
    blueprint.add_url_rule("/api/factors/<name>", "factor_detail", handlers.detail, methods=["GET"])
    blueprint.add_url_rule("/api/factors/<name>/ic", "factor_ic", handlers.ic, methods=["GET"])
    blueprint.add_url_rule("/api/factors/<name>/layers", "factor_layers", handlers.layers, methods=["GET"])
    blueprint.add_url_rule(
        "/api/factors/<name>/exposures",
        "factor_exposures",
        handlers.exposures,
        methods=["GET"],
    )
    blueprint.add_url_rule("/api/factor-runs", "submit_factor_run", handlers.submit, methods=["POST"])
    blueprint.add_url_rule(
        "/api/factors/<name>/generations/<generation_id>/activate",
        "activate_factor_generation",
        handlers.activate,
        methods=["POST"],
    )
    return blueprint


def create_factor_library_blueprint(web_root: Path) -> Blueprint:
    return create_factor_blueprint(
        FactorLibrary(web_root / "factor_library"),
        ResearchTaskCoordinator(web_root / "data" / "factor_task_state.sqlite3"),
        authorize_run=lambda: False,
        authorize_admin=lambda: False,
    )


def create_combined_factor_blueprint(
    web_root: Path,
    *,
    authorize_run: Callable[[], bool] | None = None,
    authorize_admin: Callable[[], bool] | None = None,
    authorize_write: Callable[[], bool] | None = None,
) -> Blueprint:
    """Create combined blueprint with factor catalog and template routes.

    Args:
        web_root: Web root directory
        authorize_run: Optional authorization for factor runs
        authorize_admin: Optional authorization for admin operations
        authorize_write: Optional authorization for template scaffolding

    Returns:
        Combined blueprint with all factor routes
    """
    main_blueprint = create_factor_blueprint(
        FactorLibrary(web_root / "factor_library"),
        ResearchTaskCoordinator(web_root / "data" / "factor_task_state.sqlite3"),
        authorize_run=authorize_run,
        authorize_admin=authorize_admin,
    )

    template_blueprint = create_template_blueprint(
        web_root,
        authorize_write=authorize_write,
    )

    # Merge routes from template blueprint into main blueprint
    for rule in template_blueprint.url_map.iter_rules():
        if rule.endpoint.startswith("factor_templates."):
            view_func = template_blueprint.view_functions[rule.endpoint.split(".", 1)[1]]
            endpoint = rule.endpoint.split(".", 1)[1]
            main_blueprint.add_url_rule(
                rule.rule,
                endpoint,
                view_func,
                methods=list(rule.methods - {"HEAD", "OPTIONS"}),
            )

    return main_blueprint


__all__ = ["create_factor_blueprint", "create_factor_library_blueprint", "create_combined_factor_blueprint"]
