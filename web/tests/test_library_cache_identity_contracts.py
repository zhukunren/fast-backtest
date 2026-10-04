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
        "mysql.daily_fields": "close, volume",
        "mysql.etf_db": "market",
        "panel.source": "parquet",
        "fixed_rebalance.target_weights": "AAA.SZ:0.5",
        "fixed_rebalance.rebalance_dates": "20240102,20240202",
        "fixed_rebalance.normalize_weights": "yes",
        "paths.output": "secret-output",
        "strategy.api_key": "do-not-persist",
    }
    value.update(updates)
    return value


def _valid_signature(cfg: dict[str, str], *, date_source: str = "config") -> dict[str, object]:
    signature = cache_identity._build_cache_config_signature(
        cfg, effective_window={"start_time": "20240101", "end_time": "20241231"}, date_overrides=None
    )
    signature["date_source"] = date_source
    return signature


def _valid_meta(cfg: dict[str, str], *, date_source: str = "config") -> dict[str, object]:
    return {
        "strategy_module": cfg["strategy.module"],
        "cache_config": _valid_signature(cfg, date_source=date_source),
        "evaluation_identity": {
            "schema": cache_identity.EVALUATION_IDENTITY_SCHEMA_VERSION,
            "run_kind": "default" if date_source != "override" else "ad_hoc",
            "default_eligible": date_source != "override",
            "context_id": "context-id",
        },
    }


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
    assert static["mysql"]["daily_fields"] == ["close", "volume"]


@pytest.mark.parametrize(
    ("expected", "actual", "result"),
    [
        ("strategy_library.a", "", False),
        ("", "strategy_library.a", True),
        ("strategy_library.a", "strategy_library.a", True),
        ("strategy_library.a", "strategy_library.b", False),
    ],
)
def test_cached_module_matching_is_fail_closed(expected: str, actual: str, result: bool) -> None:
    assert cache_identity._cached_meta_matches_module({"strategy_module": actual}, expected) is result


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


@pytest.mark.parametrize(
    ("signature", "message"),
    [
        ({"date_source": "bad"}, "日期来源无效"),
        ({"date_source": "config", "configured_window": {}, "effective_window": {}}, "配置窗口不一致"),
        (
            {
                "date_source": "config",
                "configured_window": {"start_time": "20240101", "end_time": "20241231"},
                "effective_window": None,
            },
            "缺少有效",
        ),
        (
            {
                "date_source": "config",
                "configured_window": {"start_time": "20240101", "end_time": "20241231"},
                "effective_window": {"start_time": "2024-01-01", "end_time": "20241231"},
            },
            "有效回测窗口无效",
        ),
        (
            {
                "date_source": "config",
                "configured_window": {"start_time": "20240101", "end_time": "20241231"},
                "effective_window": {"start_time": "20250101", "end_time": "20240101"},
            },
            "起始日晚于截止日",
        ),
    ],
)
def test_cache_window_error_rejects_invalid_metadata(signature: dict[str, object], message: str) -> None:
    assert message in cache_identity._cache_window_error(signature, _cfg())


def test_cache_window_error_checks_latest_and_override_semantics() -> None:
    cfg = _cfg()
    base = {"configured_window": {"start_time": "20240101", "end_time": "20241231"}}
    assert (
        cache_identity._cache_window_error(
            {**base, "date_source": "config", "effective_window": {"start_time": "20240101", "end_time": "20241130"}},
            cfg,
        )
        == "缓存配置窗口与有效窗口不一致"
    )
    assert (
        cache_identity._cache_window_error(
            {
                **base,
                "date_source": "latest_available",
                "effective_window": {"start_time": "20240201", "end_time": "20241130"},
            },
            cfg,
        )
        == "缓存最新可用窗口起始日不一致"
    )
    assert (
        cache_identity._cache_window_error(
            {
                **base,
                "date_source": "latest_available",
                "effective_window": {"start_time": "20240101", "end_time": "20250101"},
            },
            cfg,
        )
        == "缓存最新可用窗口超出配置截止日"
    )
    assert (
        cache_identity._cache_window_error(
            {**base, "date_source": "override", "effective_window": base["configured_window"]}, cfg
        )
        == "缓存覆盖窗口未体现日期覆盖"
    )


def test_current_cache_signature_checks_each_identity_component() -> None:
    cfg = _cfg()
    meta = _valid_meta(cfg)
    assert cache_identity._current_cache_signature(meta, cfg) == (True, "")
    assert cache_identity._cache_signature_matches_config(meta, cfg) is True

    cases = [
        ({"strategy.module": "other"}, "策略模块不一致"),
        ({"cache_config": {}}, "缓存缺少 schema-v2 完整签名"),
        ({"cache_config": {**meta["cache_config"], "static": {}}}, "关键配置不一致"),
        ({"evaluation_identity": None}, "缓存缺少 evaluation identity"),
        ({"evaluation_identity": {"schema": 2}}, "缓存 evaluation identity 版本不匹配"),
        ({"evaluation_identity": {"schema": 1, "run_kind": "bad"}}, "缓存评估类型无效"),
        (
            {"evaluation_identity": {"schema": 1, "run_kind": "default", "default_eligible": False}},
            "缓存评估类型与资格标记不一致",
        ),
        (
            {"evaluation_identity": {"schema": 1, "run_kind": "default", "default_eligible": True}},
            "缓存缺少评估口径身份",
        ),
    ]
    for changes, message in cases:
        candidate = dict(meta)
        for key, value in changes.items():
            if key == "strategy.module":
                candidate["strategy_module"] = value
            elif key == "cache_config":
                candidate["cache_config"] = value
            else:
                candidate["evaluation_identity"] = value
        assert cache_identity._current_cache_signature(candidate, cfg)[1] == message


def test_cached_window_and_signature_error_keep_legacy_metadata_diagnostics() -> None:
    cfg = _cfg()
    assert cache_identity._cached_meta_window(None) == {"start_time": "", "end_time": ""}
    assert cache_identity._cached_meta_window({"backtest": {"start": "2024-01-01", "end": "2024-02-01"}}) == {
        "start_time": "20240101",
        "end_time": "20240201",
    }
    assert cache_identity._cache_signature_error(None, cfg) == "缺少 meta.json"
    assert cache_identity._cache_signature_error({"strategy_module": ""}, cfg) == "缓存缺少策略模块信息"
    assert cache_identity._cache_signature_error({"strategy_module": "strategy_library.other"}, cfg).startswith(
        "策略模块不一致"
    )
