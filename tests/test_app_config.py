from __future__ import annotations

import configparser
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.exceptions import ConfigurationError
import config.app_config as app_config


pytestmark = pytest.mark.unit


def test_build_parser_uses_expected_candidate_order(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    repo_root = tmp_path / "repo"
    config_dir.mkdir(parents=True)
    repo_root.mkdir(parents=True)

    paths = app_config._iter_config_candidate_paths(config_dir, repo_root)

    assert paths == (
        config_dir / "config.ini",
        config_dir / "config.local.ini",
        repo_root / "config.ini",
        repo_root / "config.local.ini",
    )


def test_build_section_wraps_errors_with_section_name() -> None:
    def _boom(*args, **kwargs):
        raise ValueError("bad config")

    with pytest.raises(ConfigurationError, match=r"load_config\.diagnostics 解析失败: bad config"):
        app_config._build_section("diagnostics", _boom)


def test_load_sections_passes_backtest_to_tushare(monkeypatch, tmp_path: Path) -> None:
    parser = configparser.ConfigParser()
    seen: dict[str, object] = {}
    backtest_cfg = object()

    def _build_tushare(parser, *, backtest):
        seen["tushare_backtest"] = backtest
        return "tushare"

    monkeypatch.setattr(app_config, "build_backtest", lambda parser: backtest_cfg)
    monkeypatch.setattr(app_config, "build_paths", lambda parser, *, repo_root: ("paths", repo_root))
    monkeypatch.setattr(app_config, "build_run", lambda parser: "run")
    monkeypatch.setattr(app_config, "build_joblib", lambda parser: "joblib")
    monkeypatch.setattr(app_config, "build_performance", lambda parser: "performance")
    monkeypatch.setattr(app_config, "build_panel", lambda parser: "panel")
    monkeypatch.setattr(app_config, "build_strategy", lambda parser: "strategy")
    monkeypatch.setattr(app_config, "build_mysql", lambda parser: "mysql")
    monkeypatch.setattr(app_config, "build_tushare", _build_tushare)
    monkeypatch.setattr(app_config, "build_diagnostics", lambda parser: "diagnostics")
    monkeypatch.setattr(app_config, "build_transaction_cost", lambda parser: "transaction_cost")
    monkeypatch.setattr(app_config, "build_portfolio", lambda parser: "portfolio")
    monkeypatch.setattr(app_config, "build_trade_constraints", lambda parser: "trade_constraints")

    sections = app_config._load_sections(parser, repo_root=tmp_path)

    assert sections["backtest"] is backtest_cfg
    assert sections["paths"] == ("paths", tmp_path)
    assert sections["panel"] == "panel"
    assert sections["tushare"] == "tushare"
    assert "ai" not in sections
    assert "factors" not in sections
    assert seen["tushare_backtest"] is backtest_cfg


def test_get_config_caches_until_reload(monkeypatch) -> None:
    values = iter(["cfg-a", "cfg-b"])
    cache = app_config.create_config_cache()
    monkeypatch.setattr(app_config, "load_config", lambda: next(values))

    first = app_config.get_config(cache=cache)
    second = app_config.get_config(cache=cache)
    third = app_config.get_config(reload=True, cache=cache)

    assert first == "cfg-a"
    assert second == "cfg-a"
    assert third == "cfg-b"


def test_get_config_auto_reloads_when_tracked_env_changes(monkeypatch) -> None:
    cache = app_config.create_config_cache()
    monkeypatch.setattr(app_config, "load_config", lambda: {"fast_pipeline": os.environ.get("FAST_PIPELINE", "")})

    monkeypatch.setenv("FAST_PIPELINE", "0")
    first = app_config.get_config(cache=cache)

    monkeypatch.setenv("FAST_PIPELINE", "1")
    second = app_config.get_config(cache=cache)
    third = app_config.get_config(reload=True, cache=cache)

    assert first == {"fast_pipeline": "0"}
    assert second == {"fast_pipeline": "1"}
    assert third == {"fast_pipeline": "1"}


def test_get_config_tracks_price_l2_env_keys(monkeypatch) -> None:
    cache = app_config.create_config_cache()
    monkeypatch.setattr(app_config, "load_config", lambda: {"price_l2_cache": os.environ.get("PRICE_L2_CACHE", "")})

    monkeypatch.setenv("PRICE_L2_CACHE", "0")
    first = app_config.get_config(cache=cache)

    monkeypatch.setenv("PRICE_L2_CACHE", "1")
    second = app_config.get_config(cache=cache)

    assert first == {"price_l2_cache": "0"}
    assert second == {"price_l2_cache": "1"}


@pytest.mark.parametrize(
    "env_key",
    [
        "OFFSET_DAYS",
        "LOOKBACK_DAYS",
        "BENCHMARK_SOURCE_CODES",
        "MYSQL_DAILY_FIELDS",
        "DAILY_FIELDS",
    ],
)
def test_get_config_reloads_for_all_config_env_aliases(monkeypatch, env_key: str) -> None:
    cache = app_config.create_config_cache()
    monkeypatch.setattr(app_config, "load_config", lambda: {env_key: os.environ.get(env_key, "")})

    monkeypatch.setenv(env_key, "first")
    first = app_config.get_config(cache=cache)
    monkeypatch.setenv(env_key, "second")
    second = app_config.get_config(cache=cache)

    assert first == {env_key: "first"}
    assert second == {env_key: "second"}


def test_get_config_ignores_untracked_env_keys(monkeypatch) -> None:
    values = iter(["cfg-a", "cfg-b"])
    cache = app_config.create_config_cache()
    monkeypatch.setattr(app_config, "load_config", lambda: next(values))

    first = app_config.get_config(cache=cache)
    monkeypatch.setenv("UNTRACKED_TEST_ONLY_ENV", "changed")
    second = app_config.get_config(cache=cache)

    assert first == "cfg-a"
    assert second == "cfg-a"


def test_get_config_tracks_dynamic_password_env_only_when_present(monkeypatch, tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    repo_root = tmp_path / "repo"
    config_dir.mkdir(parents=True)
    repo_root.mkdir(parents=True)
    (config_dir / "config.ini").write_text(
        "[mysql]\npassword_env = CUSTOM_DB_PASSWORD\n",
        encoding="utf-8",
    )
    values = iter(["cfg-a", "cfg-b", "cfg-c"])
    cache = app_config.create_config_cache()

    monkeypatch.setattr(app_config, "_resolve_config_roots", lambda: (config_dir, repo_root))
    monkeypatch.setattr(app_config, "load_config", lambda: next(values))
    monkeypatch.delenv("CUSTOM_DB_PASSWORD", raising=False)

    first = app_config.get_config(cache=cache)
    second = app_config.get_config(cache=cache)

    monkeypatch.setenv("CUSTOM_DB_PASSWORD", "secret")
    third = app_config.get_config(cache=cache)

    assert first == "cfg-a"
    assert second == "cfg-a"
    assert third == "cfg-b"


def test_clear_config_cache_forces_next_load(monkeypatch) -> None:
    values = iter(["cfg-a", "cfg-b"])
    cache = app_config.create_config_cache()
    monkeypatch.setattr(app_config, "load_config", lambda: next(values))

    try:
        first = app_config.get_config(cache=cache)
        app_config.clear_config_cache(cache=cache)
        second = app_config.get_config(cache=cache)
    finally:
        app_config.clear_config_cache(cache=cache)

    assert first == "cfg-a"
    assert second == "cfg-b"


def test_config_cache_scope_restores_previous_cache_value() -> None:
    cache = app_config.create_config_cache()
    cache.replace("outer")

    with app_config.config_cache_scope("inner", cache=cache):
        assert app_config.get_config(cache=cache) == "inner"

    assert app_config.get_config(cache=cache) == "outer"


def test_session_config_scope_is_nested_and_does_not_mutate_global_cache() -> None:
    cache = app_config.create_config_cache()
    cache.replace("global")

    assert app_config.get_session_config() != "outer"
    with app_config.session_config_scope("outer"):
        assert app_config.get_session_config() == "outer"
        with app_config.session_config_scope("inner"):
            assert app_config.get_session_config() == "inner"
        assert app_config.get_session_config() == "outer"

    assert app_config.get_config(cache=cache) == "global"


def test_replace_config_cache_returns_previous_value() -> None:
    cache = app_config.create_config_cache()

    assert app_config.replace_config_cache("first", cache=cache) is None
    assert app_config.replace_config_cache("second", cache=cache) == "first"
    assert app_config.get_config(cache=cache) == "second"


def test_load_config_prefers_config_local_ini_over_config_ini(monkeypatch, tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    repo_root = tmp_path / "repo"
    config_dir.mkdir(parents=True)
    repo_root.mkdir(parents=True)
    (config_dir / "config.ini").write_text("[run]\nfast_pipeline = 0\n", encoding="utf-8")
    (config_dir / "config.local.ini").write_text("[run]\nfast_pipeline = 1\n", encoding="utf-8")

    monkeypatch.delenv("FAST_PIPELINE", raising=False)
    app_config.clear_config_cache()
    monkeypatch.setattr(app_config, "_resolve_config_roots", lambda: (config_dir, repo_root))

    cfg = app_config.get_config(reload=True)

    assert cfg.run.fast_pipeline is True


def test_load_config_prefers_env_over_config_local_ini(monkeypatch, tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    repo_root = tmp_path / "repo"
    config_dir.mkdir(parents=True)
    repo_root.mkdir(parents=True)
    (config_dir / "config.ini").write_text("[run]\nfast_pipeline = 0\n", encoding="utf-8")
    (config_dir / "config.local.ini").write_text("[run]\nfast_pipeline = 1\n", encoding="utf-8")

    monkeypatch.setenv("FAST_PIPELINE", "0")
    app_config.clear_config_cache()
    monkeypatch.setattr(app_config, "_resolve_config_roots", lambda: (config_dir, repo_root))

    cfg = app_config.get_config(reload=True)

    assert cfg.run.fast_pipeline is False


def test_mysql_daily_fields_are_loaded_from_config(monkeypatch, tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    repo_root = tmp_path / "repo"
    config_dir.mkdir(parents=True)
    repo_root.mkdir(parents=True)
    (config_dir / "config.ini").write_text(
        "[mysql]\ndaily_fields = amount, net_amount, net_amount_rate\n",
        encoding="utf-8",
    )

    app_config.clear_config_cache()
    monkeypatch.setattr(app_config, "_resolve_config_roots", lambda: (config_dir, repo_root))

    cfg = app_config.get_config(reload=True)

    assert cfg.mysql.daily_fields == ("amount", "net_amount", "net_amount_rate")


def test_panel_config_is_loaded_from_config_and_env(monkeypatch, tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    repo_root = tmp_path / "repo"
    config_dir.mkdir(parents=True)
    repo_root.mkdir(parents=True)
    (config_dir / "config.ini").write_text(
        "[panel]\nsource = summary\npath = data/panel_cache/test_stock_daily\nbatch_codes = 250\ninject_market_rank = 0\nuse_panel_signal_hook = 1\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("PRICE_PANEL_TABLE", "stock_daily_all_env")
    app_config.clear_config_cache()
    monkeypatch.setattr(app_config, "_resolve_config_roots", lambda: (config_dir, repo_root))

    cfg = app_config.get_config(reload=True)

    assert cfg.panel.source == "summary_table"
    assert cfg.panel.table == "stock_daily_all_env"
    assert cfg.panel.path == "data/panel_cache/test_stock_daily"
    assert cfg.panel.batch_codes == 250
    assert cfg.panel.inject_market_rank is False
    assert cfg.panel.use_signal_hook is True
