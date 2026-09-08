from __future__ import annotations

import configparser
import io
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.exceptions import ConfigurationError
import config.app_config as app_config
from config.config_cache import TRACKED_CONFIG_ENV_KEYS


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


@pytest.mark.parametrize("value", ["0", "1"])
def test_removed_topn_precheck_ini_is_rejected(monkeypatch, tmp_path, value):
    with pytest.raises(ConfigurationError, match="已删除"):
        _load_with_local_override(monkeypatch, tmp_path, f"[run]\nprecheck_tradable_topn={value}\n")


@pytest.mark.parametrize("value", ["0", "1", ""])
def test_removed_topn_precheck_env_is_rejected_even_with_warm_cache(monkeypatch, value):
    cache = app_config.create_config_cache()
    app_config.get_config(cache=cache)
    monkeypatch.setenv("PRECHECK_TRADABLE_TOPN", value)
    with pytest.raises(ConfigurationError, match="已删除"):
        app_config.get_config(cache=cache)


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
    monkeypatch.setattr(app_config, "load_config", lambda: {"profile_timing": os.environ.get("PROFILE_TIMING", "")})

    monkeypatch.setenv("PROFILE_TIMING", "0")
    first = app_config.get_config(cache=cache)

    monkeypatch.setenv("PROFILE_TIMING", "1")
    second = app_config.get_config(cache=cache)
    third = app_config.get_config(reload=True, cache=cache)

    assert first == {"profile_timing": "0"}
    assert second == {"profile_timing": "1"}
    assert third == {"profile_timing": "1"}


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
        "BENCHMARK_SOURCE_CODES",
        "MYSQL_DAILY_FIELDS",
    ],
)
def test_get_config_reloads_for_all_config_env_keys(monkeypatch, env_key: str) -> None:
    cache = app_config.create_config_cache()
    monkeypatch.setattr(app_config, "load_config", lambda: {env_key: os.environ.get(env_key, "")})

    monkeypatch.setenv(env_key, "first")
    first = app_config.get_config(cache=cache)
    monkeypatch.setenv(env_key, "second")
    second = app_config.get_config(cache=cache)

    assert first == {env_key: "first"}
    assert second == {env_key: "second"}


@pytest.mark.parametrize("env_key", ["LOOKBACK_DAYS", "DAILY_FIELDS"])
def test_removed_config_env_aliases_are_not_tracked(env_key: str) -> None:
    assert env_key not in TRACKED_CONFIG_ENV_KEYS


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
    (config_dir / "config.ini").write_text("[run]\nprofile_timing = 0\n", encoding="utf-8")
    (config_dir / "config.local.ini").write_text("[run]\nprofile_timing = 1\n", encoding="utf-8")

    monkeypatch.delenv("PROFILE_TIMING", raising=False)
    app_config.clear_config_cache()
    monkeypatch.setattr(app_config, "_resolve_config_roots", lambda: (config_dir, repo_root))

    cfg = app_config.get_config(reload=True)

    assert cfg.run.profile_timing is True


def _load_with_local_override(monkeypatch, tmp_path: Path, local_text: str):
    config_dir = tmp_path / "config"
    repo_root = tmp_path / "repo"
    config_dir.mkdir(parents=True)
    repo_root.mkdir(parents=True)
    (config_dir / "config.ini").write_text(
        (ROOT / "config" / "config.ini").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (config_dir / "config.local.ini").write_text(local_text, encoding="utf-8")
    monkeypatch.setattr(app_config, "_resolve_config_roots", lambda: (config_dir, repo_root))
    monkeypatch.delenv("TUSHARE_TOKEN", raising=False)
    monkeypatch.delenv("TS_TOKEN", raising=False)
    monkeypatch.delenv("MYSQL_PASSWORD", raising=False)
    app_config.clear_config_cache()
    return app_config.get_config(reload=True)


def _expand_override(base_text: str, override_text: str) -> str:
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read_string(base_text)
    override = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    override.read_string(override_text)
    for section in override.sections():
        if not parser.has_section(section):
            parser.add_section(section)
        for key, value in override.items(section):
            parser.set(section, key, value)
    output = io.StringIO()
    parser.write(output)
    return output.getvalue()


def test_quickstart_override_is_small_and_semantically_equivalent_to_expanded_config(
    monkeypatch,
    tmp_path: Path,
) -> None:
    quickstart = (ROOT / "config" / "config.quickstart.ini").read_text(encoding="utf-8")
    non_comment_values = [
        line
        for line in quickstart.splitlines()
        if line.strip() and not line.lstrip().startswith(("#", "["))
    ]
    assert len(non_comment_values) <= 20
    assert not any(
        name in quickstart.casefold()
        for name in ("tushare_token", "ts_token", "mysql_password", "password =", "token =")
    )

    base_text = (ROOT / "config" / "config.ini").read_text(encoding="utf-8")
    minimal = _load_with_local_override(monkeypatch, tmp_path / "minimal", quickstart)
    expanded = _load_with_local_override(
        monkeypatch,
        tmp_path / "expanded",
        _expand_override(base_text, quickstart),
    )

    assert minimal.backtest.start_time == expanded.backtest.start_time
    assert minimal.backtest.end_time == expanded.backtest.end_time
    assert minimal.run.signal_available_at == expanded.run.signal_available_at
    assert minimal.run.exec_buy_timing == expanded.run.exec_buy_timing
    assert minimal.run.exec_sell_timing == expanded.run.exec_sell_timing
    assert minimal.run.exec_shift_t1 == expanded.run.exec_shift_t1
    assert minimal.portfolio.engine == expanded.portfolio.engine == "legacy"
    assert minimal.transaction_cost == expanded.transaction_cost
    assert minimal.trade_constraints == expanded.trade_constraints
    assert minimal.panel == expanded.panel


def test_load_config_prefers_env_over_config_local_ini(monkeypatch, tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    repo_root = tmp_path / "repo"
    config_dir.mkdir(parents=True)
    repo_root.mkdir(parents=True)
    (config_dir / "config.ini").write_text("[run]\nprofile_timing = 0\n", encoding="utf-8")
    (config_dir / "config.local.ini").write_text("[run]\nprofile_timing = 1\n", encoding="utf-8")

    monkeypatch.setenv("PROFILE_TIMING", "0")
    app_config.clear_config_cache()
    monkeypatch.setattr(app_config, "_resolve_config_roots", lambda: (config_dir, repo_root))

    cfg = app_config.get_config(reload=True)

    assert cfg.run.profile_timing is False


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
        "[panel]\nsource = parquet\npath = data/panel_cache/test_stock_daily\n"
        "incomplete_ohlcv_policy = reject\n",
        encoding="utf-8",
    )

    app_config.clear_config_cache()
    monkeypatch.setattr(app_config, "_resolve_config_roots", lambda: (config_dir, repo_root))

    cfg = app_config.get_config(reload=True)

    assert cfg.panel.source == "parquet"
    assert cfg.panel.path == "data/panel_cache/test_stock_daily"
    assert cfg.panel.incomplete_ohlcv_policy == "reject"
