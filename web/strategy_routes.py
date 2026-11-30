"""Canonical strategy catalog and task API routes."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from flask import Blueprint, Response, jsonify, request

from core.strategy_catalog import has_publication
from web.api_request_support import parse_compare_names
from web.backtest_queue import BacktestQueueError
from web.backtest_request import BacktestRequestError, parse_backtest_submission
from web.library_metadata import BacktestWindowError


@dataclass(frozen=True, slots=True)
class StrategyRouteServices:
    valid_name: Callable[[object], bool]
    catalog: Callable[[], dict[str, object]]
    catalog_summary: Callable[[], dict[str, object]]
    catalog_health: Callable[[], dict[str, object]]
    catalog_names: Callable[[], set[str]]
    strategy_dir: Callable[[str], Path]
    strategy_root: Callable[[], Path]
    strategy_config: Callable[[Path], Mapping[str, Any]]
    redact_config: Callable[[str], str]
    detail: Callable[[str], object]
    net_value: Callable[[str], object]
    trade_records: Callable[[str], object]
    trade_summary: Callable[[str], object]
    holdings_history: Callable[[str], object]
    holdings_summary: Callable[[str], object]
    metrics: Callable[[str], object]
    analysis: Callable[[str], object]
    market_states: Callable[[str], object]
    review: Callable[[str], object]
    report: Callable[[str], object]
    clear_cache: Callable[[str], bool]
    catalog_csv: Callable[[], str]
    catalog_export: Callable[[], dict[str, object]]
    compare: Callable[[list[str]], dict[str, object] | None]
    reject_submission_if_busy: Callable[..., object]
    is_backtest_running: Callable[[], bool]
    start_backtest: Callable[..., bool | dict[str, Any]]
    backtest_progress: Callable[[], dict[str, object]]
    log_event: Callable[..., None]
    allow_queue: bool = False
    run_progress: Callable[[str], dict[str, Any] | None] | None = None
    cancel_run: Callable[[str], dict[str, Any] | None] | None = None


def _comparison_response(payload: dict[str, object] | None):
    if not isinstance(payload, dict):
        return jsonify({"error": "no data"}), 404
    usable_names = payload.get("names")
    if not isinstance(usable_names, list) or len(usable_names) < 2:
        error_payload = dict(payload)
        error_payload["error"] = "at least 2 valid curves required"
        return jsonify(error_payload), 404
    return jsonify(payload)


def _catalog(services: StrategyRouteServices):
    response = jsonify(services.catalog_summary())
    response.set_etag(hashlib.sha256(response.get_data()).hexdigest())
    return response.make_conditional(request)


def _export(services: StrategyRouteServices):
    normalized = str(request.args.get("format") or "json").strip().lower()
    if normalized == "csv":
        return Response(
            services.catalog_csv(),
            mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=strategy_library_catalog.csv"},
        )
    if normalized == "json":
        return jsonify(services.catalog_export())
    return jsonify({"error": "unsupported format"}), 400


def _strategy_json(name: str, *, services: StrategyRouteServices, loader: Callable[[str], object], missing_error: str):
    if not services.valid_name(name):
        return jsonify({"error": "invalid name"}), 400
    data = loader(str(name)) if _published(services, name) else None
    if data is None:
        return jsonify({"error": missing_error}), 404
    return jsonify(data)


def _register_catalog_routes(blueprint: Blueprint, services: StrategyRouteServices) -> None:
    blueprint.add_url_rule("/api/strategies", "catalog", partial(_catalog, services), methods=["GET"])
    blueprint.add_url_rule(
        "/api/strategies/health", "health", lambda: jsonify(services.catalog_health()), methods=["GET"]
    )
    blueprint.add_url_rule("/api/strategies/export", "export", partial(_export, services), methods=["GET"])


def _register_data_routes(blueprint: Blueprint, services: StrategyRouteServices) -> None:
    getters = (
        ("detail", services.detail, "not found"),
        ("net_value", services.net_value, "no data"),
        ("trades/records", services.trade_records, "no data"),
        ("trades/summary", services.trade_summary, "no data"),
        ("holdings/history", services.holdings_history, "no data"),
        ("holdings/summary", services.holdings_summary, "no data"),
        ("metrics", services.metrics, "no data"),
        ("analysis", services.analysis, "no data"),
        ("market_states", services.market_states, "no data"),
        ("review", services.review, "no data"),
    )
    for route, loader, missing_error in getters:
        blueprint.add_url_rule(
            f"/api/strategies/<name>/{route}",
            f"strategy_{route.replace('/', '_')}",
            partial(_strategy_json, services=services, loader=loader, missing_error=missing_error),
            methods=["GET"],
        )

    blueprint.add_url_rule(
        "/api/strategies/<name>/report", "report", partial(_report, services=services), methods=["GET"]
    )
    blueprint.add_url_rule(
        "/api/strategies/<name>/cache", "clear_cache", partial(_clear_cache, services=services), methods=["DELETE"]
    )
    blueprint.add_url_rule(
        "/api/strategies/<name>/config", "config", partial(_config, services=services), methods=["GET"]
    )
    blueprint.add_url_rule("/api/strategies/compare/enhanced", "compare", partial(_compare, services), methods=["GET"])


def _report(name: str, *, services: StrategyRouteServices):
    response_format = request.args.get("format")
    if not services.valid_name(name):
        return jsonify({"error": "invalid name"}), 400
    content = services.report(str(name)) if _published(services, name) else None
    if content is None:
        return jsonify({"error": "not found"}), 404
    if str(response_format or "").strip().lower() == "json":
        return jsonify({"content": content})
    return Response(
        content,
        mimetype="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f"inline; filename={name}_strategy_report.md"},
    )


def _clear_cache(name: str, *, services: StrategyRouteServices):
    if not services.valid_name(name):
        return jsonify({"error": "invalid name"}), 400
    return jsonify({"cleared": bool(services.clear_cache(name))})


def _config(name: str, *, services: StrategyRouteServices):
    library_root = services.strategy_root()
    if not services.valid_name(name):
        return jsonify({"error": "invalid name"}), 400
    config_path = library_root / str(name) / "config.ini"
    if not _published(services, name):
        return jsonify({"error": "not found"}), 404
    try:
        return jsonify({"content": services.redact_config(config_path.read_text(encoding="utf-8"))})
    except Exception:
        return jsonify({"error": "read error"}), 500


def _compare(services: StrategyRouteServices):
    try:
        names = parse_compare_names(request.args.get("names", ""), valid_name=services.valid_name)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return _comparison_response(services.compare(names))


def _submit_run(services: StrategyRouteServices):
    busy_response = services.reject_submission_if_busy(
        backtest_running=False if services.allow_queue else services.is_backtest_running()
    )
    if busy_response is not None:
        return busy_response

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "payload must be a JSON object"}), 400
    try:
        names, date_overrides = parse_backtest_submission(
            data,
            valid_name=services.valid_name,
            known_names=services.catalog_names,
            strategy_config=lambda name: services.strategy_config(services.strategy_dir(name) / "config.ini"),
        )
    except BacktestRequestError as exc:
        return jsonify({"error": str(exc)}), exc.status_code

    try:
        accepted = services.start_backtest(names, date_overrides=date_overrides)
    except BacktestQueueError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    except BacktestWindowError as exc:
        services.log_event(
            "WARNING",
            "backtest_api",
            "Backtest run rejected because the date window is invalid",
            names=names,
            error=str(exc),
        )
        return jsonify({"error": str(exc)}), exc.status_code
    if not accepted:
        services.log_event(
            "WARNING",
            "backtest_api",
            "Backtest run rejected",
            names=names,
            date_override_count=len(date_overrides or {}),
        )
        return jsonify({"error": "no strategies or already running"}), 400
    progress = accepted if isinstance(accepted, dict) else services.backtest_progress()
    services.log_event(
        "INFO",
        "backtest_api",
        "Backtest run accepted",
        names=names,
        strategy_count=len(names),
        date_override_count=len(date_overrides or {}),
        task_id=str(progress.get("task_id") or ""),
    )
    return jsonify({"status": "started", "progress": progress}), 202


def _run_status(task_id: str, *, services: StrategyRouteServices):
    if services.run_progress is not None:
        progress = services.run_progress(task_id)
        if progress is not None:
            return jsonify(progress)
    progress = services.backtest_progress()
    current_task_id = str(progress.get("task_id") or "")
    if not current_task_id or task_id != current_task_id:
        return jsonify({"error": "strategy run not found"}), 404
    return jsonify(progress)


def _cancel_run(task_id: str, *, services: StrategyRouteServices):
    progress = services.cancel_run(task_id) if services.cancel_run is not None else None
    if progress is None:
        return jsonify({"error": "strategy run not found"}), 404
    return jsonify(progress), 202 if progress.get("running") else 200


def _register_run_routes(blueprint: Blueprint, services: StrategyRouteServices) -> None:
    blueprint.add_url_rule("/api/strategy-runs", "submit_run", partial(_submit_run, services), methods=["POST"])
    blueprint.add_url_rule(
        "/api/strategy-runs/<task_id>", "run_status", partial(_run_status, services=services), methods=["GET"]
    )
    blueprint.add_url_rule(
        "/api/strategy-runs/<task_id>/cancel", "cancel_run", partial(_cancel_run, services=services), methods=["POST"]
    )


def _published(services: StrategyRouteServices, name: str) -> bool:
    return has_publication(services.strategy_root() / name)


def create_strategy_blueprint(services: StrategyRouteServices) -> Blueprint:
    blueprint = Blueprint("strategy_api", __name__)

    _register_catalog_routes(blueprint, services)
    _register_data_routes(blueprint, services)
    _register_run_routes(blueprint, services)

    return blueprint


__all__ = ["StrategyRouteServices", "create_strategy_blueprint"]
