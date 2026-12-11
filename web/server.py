"""Flask composition root for the strategy and factor research Web app.

Usage:
    python -m web
    python web/server.py
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from time import perf_counter

from flask import Flask, request, url_for

_project_root = Path(__file__).resolve().parent.parent
_web_root = Path(__file__).resolve().parent
_frontend_root = _web_root / "frontend"
_frontend_dist_root = _frontend_root / "dist"
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))
_source_root = _project_root / "src"
if (_source_root / "core" / "__init__.py").is_file():
    sys.path.insert(0, str(_source_root))
    from core import use_checkout_import_roots

    use_checkout_import_roots(_project_root)

from web.assistant.routes import create_strategy_assistant_blueprint
from web.cache.generation import resolve_web_cache_generation
from web.domains.codex.routes import codex_api
from web.domains.factors.routes import create_factor_library_blueprint
from web.domains.library.catalog import get_library_catalog, get_library_catalog_summary, get_library_detail
from web.domains.library.reports import (
    build_library_catalog_csv,
    build_library_export_payload,
    build_strategy_markdown_report,
)
from web.domains.library.results import get_library_daily_holdings, get_library_net_value, get_library_trades
from web.domains.library.summary_views import get_library_daily_holdings_summary, get_library_trades_summary
from web.frontend_entry import resolve_vue_entry
from web.http.admin import admin_api
from web.http.compression import compress_response
from web.http.lifecycle import configure_cors, log_api_error_response, log_unhandled_request_exception
from web.http.pages import PageRouteServices, create_page_blueprint
from web.http.security import (
    SENSITIVE_API_ENDPOINTS,
    apply_security_response_headers,
    authorize_sensitive_request,
    is_sensitive_request,
    redact_ini_secrets,
)
from web.insights.health import get_library_health
from web.insights.holding_review import compute_library_holding_trade_review
from web.insights.metrics import compute_derived_metrics
from web.insights.strategy_analysis import (
    compute_enhanced_compare,
    compute_library_market_state_analysis,
    compute_library_strategy_analysis,
    compute_strategy_comparison,
)
from web.library.metadata import LIBRARY_ROOT, _parse_strategy_config
from web.library.queue_runtime import cancel_library_run, get_library_run_progress
from web.library.queue_runtime import submit_library_backtest as start_library_backtest
from web.library.runtime import clear_library_cache
from web.operations.logs import get_log_dir, list_log_files, log_event, read_log_tail
from web.operations.routes import OperationsRouteServices, create_operations_blueprint
from web.research.routes import create_research_blueprint
from web.runs.events import list_run_event_files, read_run_events_for_web
from web.server_restart import reject_during_restart
from web.server_runtime import serve_web_app
from web.server_startup import cleanup_stale_server_processes as _cleanup_stale_server_processes
from web.shared.research_tasks import ResearchTaskCoordinator
from web.shared.routes import DYNAMIC_API_PREFIXES, create_task_blueprint
from web.strategies.routes import StrategyRouteServices, create_strategy_blueprint
from web.tasks.gate import reject_backtest_submission_if_busy

_SAFE_NAME = re.compile(r"^[a-zA-Z0-9_\-]+$")


def _valid_name(name: object) -> bool:
    return isinstance(name, str) and bool(_SAFE_NAME.fullmatch(name))


def _library_name_set() -> set[str]:
    catalog = get_library_catalog()
    items = catalog.get("items") if isinstance(catalog, dict) else []
    if not isinstance(items, list):
        return set()
    return {str(item.get("name") or "") for item in items if isinstance(item, dict) and str(item.get("name") or "")}


def _strategy_dir(name: str) -> Path:
    return LIBRARY_ROOT / name


def _frontend_dev_server_url() -> str:
    return str(os.environ.get("WEB_VUE_DEV_SERVER") or "").strip().rstrip("/")


def _resolve_vue_entry() -> dict[str, object] | None:
    return resolve_vue_entry(
        frontend_dist_root=_frontend_dist_root,
        dev_server=_frontend_dev_server_url(),
        asset_url=lambda filename: url_for("pages.frontend_asset", filename=filename),
    )


def _strategy_route_services() -> StrategyRouteServices:
    # Resolve globals at request time so the composition root remains the only
    # place that binds route contracts to concrete service owners.
    return StrategyRouteServices(
        valid_name=_valid_name,
        catalog=lambda: get_library_catalog(),
        catalog_summary=lambda: get_library_catalog_summary(),
        catalog_health=lambda: get_library_health(),
        catalog_names=lambda: _library_name_set(),
        strategy_dir=lambda name: _strategy_dir(name),
        strategy_root=lambda: LIBRARY_ROOT,
        strategy_config=lambda path: _parse_strategy_config(path),
        redact_config=lambda text: redact_ini_secrets(text),
        load_snapshot=lambda name, generation: resolve_web_cache_generation(
            _strategy_dir(name), generation, reuse_validated_current=True
        ),
        detail=lambda name, **kwargs: get_library_detail(name, **kwargs),
        net_value=lambda name, **kwargs: get_library_net_value(name, **kwargs),
        trade_records=lambda name, **kwargs: get_library_trades(name, **kwargs),
        trade_summary=lambda name, **kwargs: get_library_trades_summary(name, **kwargs),
        holdings_history=lambda name, **kwargs: get_library_daily_holdings(name, **kwargs),
        holdings_summary=lambda name, **kwargs: get_library_daily_holdings_summary(name, **kwargs),
        metrics=lambda name, **kwargs: compute_derived_metrics(name, **kwargs),
        analysis=lambda name, **kwargs: compute_library_strategy_analysis(name, **kwargs),
        market_states=lambda name, **kwargs: compute_library_market_state_analysis(name, **kwargs),
        review=lambda name, **kwargs: compute_library_holding_trade_review(name, **kwargs),
        report=lambda name, **kwargs: build_strategy_markdown_report(name, **kwargs),
        clear_cache=lambda name: clear_library_cache(name),
        catalog_csv=lambda: build_library_catalog_csv(),
        catalog_export=lambda: build_library_export_payload(),
        compare=lambda names: compute_enhanced_compare(names),
        compare_view=lambda names, generations, with_curves: compute_strategy_comparison(
            names, generations, with_curves=with_curves
        ),
        reject_submission_if_busy=lambda: reject_backtest_submission_if_busy(),
        start_backtest=lambda names, **kwargs: start_library_backtest(names, **kwargs),
        log_event=lambda *args, **kwargs: log_event(*args, **kwargs),
        run_progress=lambda task_id: get_library_run_progress(task_id),
        cancel_run=lambda task_id: cancel_library_run(task_id),
    )


def _operations_route_services() -> OperationsRouteServices:
    return OperationsRouteServices(
        get_log_dir=lambda: get_log_dir(),
        list_log_files=lambda **kwargs: list_log_files(**kwargs),
        read_log_tail=lambda *args, **kwargs: read_log_tail(*args, **kwargs),
        log_event=lambda *args, **kwargs: log_event(*args, **kwargs),
        list_run_event_files=lambda **kwargs: list_run_event_files(**kwargs),
        read_run_events=lambda *args, **kwargs: read_run_events_for_web(*args, **kwargs),
    )


def create_app() -> Flask:
    web_app = Flask(__name__, template_folder=str(_web_root / "templates"))
    web_app.config["MAX_CONTENT_LENGTH"] = 60 * 1024 * 1024
    coordinator = ResearchTaskCoordinator(_web_root / "data" / "task_state.sqlite3")
    web_app.register_blueprint(admin_api)
    web_app.register_blueprint(codex_api)
    web_app.register_blueprint(create_task_blueprint(coordinator))
    web_app.register_blueprint(create_factor_library_blueprint(_web_root))
    web_app.register_blueprint(
        create_page_blueprint(
            PageRouteServices(
                resolve_frontend_entry=lambda: _resolve_vue_entry(),
                frontend_dist_root=lambda: _frontend_dist_root,
                valid_name=_valid_name,
            )
        )
    )
    web_app.register_blueprint(create_strategy_blueprint(_strategy_route_services()))
    web_app.register_blueprint(create_research_blueprint(lambda: LIBRARY_ROOT, _valid_name))
    web_app.register_blueprint(create_strategy_assistant_blueprint(lambda: LIBRARY_ROOT, _valid_name))
    web_app.register_blueprint(create_operations_blueprint(_operations_route_services()))
    web_app.after_request(apply_security_response_headers)
    web_app.before_request(reject_during_restart)
    configure_cors(web_app, os.environ.get("WEB_CORS_ORIGINS"))

    @web_app.before_request
    def track_request_start() -> None:
        request.environ["web.request_start"] = perf_counter()

    @web_app.before_request
    def authorize_sensitive_api_request():
        if request.blueprint in {codex_api.name, "research_tasks", "strategy_assistant"}:
            # These blueprints authorize their own request boundary.
            return None
        if request.endpoint in SENSITIVE_API_ENDPOINTS:
            return authorize_sensitive_request()
        return None

    @web_app.after_request
    def compress_browser_response(response):
        if is_sensitive_request():
            return response
        return compress_response(response, request=request)

    @web_app.after_request
    def disable_dynamic_api_cache(response):
        if request.path.startswith(DYNAMIC_API_PREFIXES):
            response.cache_control.no_store = True
            response.cache_control.max_age = 0
            response.cache_control.must_revalidate = True
            response.headers["Pragma"] = "no-cache"
        return response

    @web_app.after_request
    def log_api_errors(response):
        return log_api_error_response(response, request=request, event_logger=log_event)

    @web_app.teardown_request
    def log_unhandled_exception(exc: BaseException | None) -> None:
        log_unhandled_request_exception(exc, request=request, event_logger=log_event)

    return web_app


app = create_app()


def main() -> None:
    _cleanup_stale_server_processes()
    from web.domains.codex.execution.worker_process import prime_backtest_standby

    prime_backtest_standby()
    serve_web_app(app, event_logger=log_event)


if __name__ == "__main__":
    main()
