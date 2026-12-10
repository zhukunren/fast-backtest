from __future__ import annotations

from pathlib import Path

import pytest

import web.library_cache_identity as cache_identity

pytestmark = pytest.mark.unit


def _cfg(**updates: str) -> dict[str, str]:
    value = {
        "strategy.module": "strategy_library.custom.example",
        "backtest.start_time": "20240101",
        "backtest.end_time": "20241231",
        "backtest.offset_days": "2",
        "backtest.universe_prefixes": "300, 688",
        "backtest.exclude_bj": "true",
        "backtest.exclude_st": "0",
        "run.compute_metrics": "yes",
        "run.build_topn_trade_segments_report": "on",
        "run.exec_buy_timing": "next_open",
        "run.exec_sell_timing": "signal_close",
        "run.exec_shift_t1": "1",
        "portfolio.engine": "slot_broker",
        "portfolio.initial_capital": "1000000",
        "transaction_cost.enable": "true",
        "panel.daily_fields": "close, volume",
        "panel.source": "parquet",
        "fixed_rebalance.target_weights": "AAA.SZ:0.5",
        "fixed_rebalance.rebalance_dates": "20240102,20240202",
        "fixed_rebalance.normalize_weights": "yes",
        "paths.output": "secret-output",
        "strategy.api_key": "do-not-persist",
    }
    value.update(updates)
    return value


def test_cache_override_and_static_signature_preserve_semantic_identity() -> None:
    assert cache_identity._cache_override_value("ordinary", " value ") == "value"
    assert cache_identity._cache_override_value("api-key", "secret") == (
        "<sha256:2bb80d537b1da3e38bd30361aa855686bde0eacd7162fef6a25fe97bf527a25b>"
    )
    assert cache_identity._cache_override_value("empty", "") == ""

    static = cache_identity._cache_static_signature(_cfg())
    assert static["module"] == "strategy_library.custom.example"
    assert static["backtest"]["universe_prefixes"] == ["300", "688"]
    assert static["fixed_rebalance"]["rebalance_dates"] == ["20240102", "20240202"]
    assert static["strategy_overrides"]["strategy.api_key"].startswith("<sha256:")
    assert "paths.output" not in static["strategy_overrides"]
    assert static["panel"]["source"] == "parquet"
    assert static["panel"]["daily_fields"] == ["close", "volume"]


def test_price_adjustment_changes_library_cache_signature() -> None:
    raw = cache_identity._cache_static_signature(_cfg(**{"panel.price_adjustment": "none"}))
    adjusted = cache_identity._cache_static_signature(_cfg(**{"panel.price_adjustment": "hfq"}))
    assert raw != adjusted
    assert adjusted["panel"]["price_adjustment"] == "hfq"


def test_strategy_version_summary_distinguishes_current_verified_and_changed(tmp_path: Path) -> None:
    source = tmp_path / "strategy.py"
    source.write_text("def compute_signals(frame):\n    return frame\n", encoding="utf-8")
    cfg = _cfg()
    current = cache_identity._build_strategy_version_summary(tmp_path, cfg, source_path=source, cached_meta=None)
    assert current["version_status"] == "current"
    assert current["source_sha256"]

    cached = {
        "cache_config": {
            "source": cache_identity._source_file_signature(tmp_path, source),
            "static": cache_identity._cache_static_signature(cfg),
            "configured_window": cache_identity._configured_backtest_window(cfg),
        },
        "run_id": "run-1",
        "git": {"commit": "abc", "describe": "tag", "dirty": False},
    }
    verified = cache_identity._build_strategy_version_summary(
        tmp_path, cfg, source_path=source, cached_meta=cached, cache_status="valid"
    )
    assert verified["version_status"] == "verified"
    assert verified["run_id"] == "run-1"
    assert verified["git_commit"] == "abc"

    changed = cache_identity._build_strategy_version_summary(
        tmp_path, {**cfg, "backtest.offset_days": "3"}, source_path=source, cached_meta=cached, cache_status="failed"
    )
    assert changed["version_status"] == "changed"

    failed = cache_identity._build_strategy_version_summary(
        tmp_path,
        cfg,
        source_path=None,
        cached_meta={"cache_config": {"static": {}, "configured_window": {}}},
        cache_status="failed",
    )
    assert failed["version_status"] == "failed"


def test_cache_config_signature_tracks_override_latest_and_config_windows() -> None:
    cfg = _cfg()
    configured = cache_identity._build_cache_config_signature(
        cfg, effective_window={"start_time": "2024-01-01", "end_time": "2024-12-31"}
    )
    assert configured["date_source"] == "config"
    latest = cache_identity._build_cache_config_signature(
        cfg, effective_window={"start_time": "20240101", "end_time": "20241130"}
    )
    assert latest["date_source"] == "latest_available"
    override = cache_identity._build_cache_config_signature(
        cfg,
        effective_window={"start_time": "20240201", "end_time": "20241231"},
        date_overrides={"start_time": "20240201"},
    )
    assert override["date_source"] == "override"
    assert cache_identity._date_overrides_change_config_window(cfg, None) is False
    assert cache_identity._date_overrides_change_config_window(cfg, {}) is False
    assert cache_identity._date_overrides_change_config_window(cfg, {"end_time": "20240131"}) is True


def test_cached_window_keeps_legacy_metadata_diagnostics() -> None:
    assert cache_identity._cached_meta_window(None) == {"start_time": "", "end_time": ""}
    assert cache_identity._cached_meta_window({"backtest": {"start": "2024-01-01", "end": "2024-02-01"}}) == {
        "start_time": "20240101",
        "end_time": "20240201",
    }
