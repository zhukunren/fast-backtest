"""Browser page and built-frontend routes."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from flask import Blueprint, g, render_template, send_from_directory


@dataclass(frozen=True, slots=True)
class PageRouteServices:
    resolve_frontend_entry: Callable[[], dict[str, object] | None]
    frontend_dist_root: Callable[[], Path]
    valid_name: Callable[[object], bool]


def create_page_blueprint(services: PageRouteServices) -> Blueprint:
    blueprint = Blueprint("pages", __name__)

    def render_frontend_entry():
        bundle = services.resolve_frontend_entry()
        if bundle is None:
            g.web_frontend_mode = "prod"
            return "frontend build not found", 503
        g.web_frontend_mode = str(bundle.get("mode") or "prod")
        return render_template("index.html", frontend_bundle=bundle)

    @blueprint.route("/")
    @blueprint.route("/strategies")
    @blueprint.route("/strategies/")
    @blueprint.route("/factors")
    @blueprint.route("/factors/")
    def index():
        return render_frontend_entry()

    @blueprint.route("/strategies/compare")
    @blueprint.route("/strategies/compare/")
    @blueprint.route("/factors/compare")
    @blueprint.route("/factors/compare/")
    def research_compare():
        return render_frontend_entry()

    @blueprint.route("/strategies/<name>")
    @blueprint.route("/strategies/<name>/")
    @blueprint.route("/factors/<name>")
    @blueprint.route("/factors/<name>/")
    def research_detail(name: str):
        if not services.valid_name(name):
            return "invalid name", 400
        return render_frontend_entry()

    @blueprint.route("/admin")
    @blueprint.route("/admin/")
    @blueprint.route("/codex")
    @blueprint.route("/codex/")
    @blueprint.route("/strategy-production")
    @blueprint.route("/strategy-production/")
    def admin_page():
        return render_frontend_entry()

    @blueprint.route("/__frontend/<path:filename>")
    def frontend_asset(filename: str):
        dist_root = services.frontend_dist_root()
        if not dist_root.is_dir():
            return "frontend build not found", 404
        is_hashed_asset = filename.startswith("assets/")
        response = send_from_directory(dist_root, filename, max_age=31_536_000 if is_hashed_asset else None)
        if is_hashed_asset:
            response.cache_control.public = True
            response.cache_control.max_age = 31_536_000
            response.cache_control.immutable = True

        # Build artifacts are bounded, so materializing them permits shared
        # response compression instead of Flask's direct-passthrough path.
        response.direct_passthrough = False
        return response

    return blueprint


__all__ = ["PageRouteServices", "create_page_blueprint"]
