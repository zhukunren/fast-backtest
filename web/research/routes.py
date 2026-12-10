"""Bounded, read-only history and security drilldown API."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from flask import Blueprint, jsonify, request

from backtest.artifacts import ArtifactGenerationError
from web.cache.generation import resolve_web_cache_generation
from web.research import history as research_history


def create_research_blueprint(root: Callable[[], Path], valid_name: Callable[[object], bool]) -> Blueprint:
    blueprint = Blueprint("strategy_research", __name__)

    def directory(name: str) -> Path:
        base = root().resolve()
        target = (base / name).resolve()
        from core.strategy_catalog import has_publication

        if not valid_name(name) or target != base / name or not has_publication(target):
            raise ValueError("策略不存在")
        return target

    @blueprint.get("/api/strategies/<name>/generations")
    def history(name: str):
        try:
            return jsonify(research_history.list_history(directory(name)))
        except ValueError:
            return jsonify({"error": "策略不存在"}), 404

    @blueprint.get("/api/strategies/<name>/generations/<generation_id>")
    def detail(name: str, generation_id: str):
        try:
            return jsonify(research_history.history_detail(directory(name), generation_id))
        except (ArtifactGenerationError, ValueError, OSError):
            return jsonify({"error": "此回测版本不可用，请刷新历史列表"}), 404

    @blueprint.get("/api/strategies/<name>/generations/<generation_id>/stocks/<symbol>")
    def stock(name: str, generation_id: str, symbol: str):
        start, end = request.args.get("start", ""), request.args.get("end", "")
        try:
            research_history.validate_stock_request(symbol, start, end)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        try:
            snapshot = resolve_web_cache_generation(directory(name), generation_id)
            executions = research_history.stock_executions(snapshot, symbol, start, end)
        except (ArtifactGenerationError, ValueError, OSError):
            return jsonify({"error": "成交所属回测版本不可用，请刷新策略后重试"}), 404
        try:
            prices = research_history.load_stock_prices(symbol, start, end)
        except Exception:
            return jsonify({"error": "本地行情暂不可用，请检查行情数据后重试"}), 503
        return jsonify({**prices, "generation_id": snapshot.generation_id, "symbol": symbol, "executions": executions})

    return blueprint
