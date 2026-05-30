from __future__ import annotations

import logging
import time
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

import app.engine_v2_session_runner as engine_v2_session_runner
from app.backtest_session_service import run_backtest_session
from app.engine_v2_session_runner import (
    EngineV2SessionResult,
    load_engine_v2_price_frames,
    run_engine_v2_session,
    resolve_engine_v2_universe,
)
from app.runtime import RuntimeContext
from backtest.results import PortfolioRunResult
from core.runtime_cache import create_runtime_cache
from core.strategy_spec import StrategySpec
from app.console import WarningCollector
from tests_support.v2_runtime_smoke import (
    OFFLINE_SMOKE_STOCK_CODE,
    load_offline_runtime_cfg,
    offline_runtime_env,
)


pytestmark = pytest.mark.integration


def _v2_price_load_spec() -> StrategySpec:
    return StrategySpec(
        top_n=1,
        sort_spec=(("score", False),),
        price_columns=("open", "high", "low", "close", "volume"),
        use_index_timing=False,
        use_board_timing=False,
        board_index_codes=(),
        require_board_member=False,
        portfolio_num_j=1,
        portfolio_num_i=1,
    )


def test_run_backtest_session_v2_returns_native_engine_v2_result(tmp_path: Path) -> None:
    with offline_runtime_env(tmp_path, engine="v2", v2_runner_mode="interleaved"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2", v2_runner_mode="interleaved")

        outcome = run_backtest_session(
            cfg,
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
        )

    assert isinstance(outcome.result, EngineV2SessionResult)
    assert not isinstance(outcome.result, PortfolioRunResult)
    assert outcome.result.run_result.run_id.startswith("engine_v2")
    assert outcome.result.run_result.request.run_spec.universe == (OFFLINE_SMOKE_STOCK_CODE,)
    assert outcome.ctx.meta["extra"]["status"] == "completed"
    assert "v2_native_run_engine_sec" in outcome.result.stage_timings_or_empty()


def test_run_backtest_session_v2_loads_native_module_strategy_without_base_strategy(tmp_path: Path) -> None:
    with offline_runtime_env(tmp_path, engine="v2", v2_runner_mode="interleaved"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2", v2_runner_mode="interleaved")
        cfg = replace(
            cfg,
            strategy=replace(cfg.strategy, module="strategies.templates.v2_panel_strategy_template"),
        )

        outcome = run_backtest_session(
            cfg,
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
        )

    assert isinstance(outcome.result, EngineV2SessionResult)
    assert outcome.strategy.__class__.__name__ == "NativeV2ModuleStrategy"
    assert outcome.result.run_result.request.strategy.__class__.__name__ == "PanelSignalAdapter"


def test_resolve_engine_v2_universe_prefers_local_price_files(tmp_path: Path) -> None:
    with offline_runtime_env(tmp_path, engine="v2"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2")

        assert resolve_engine_v2_universe(cfg) == (OFFLINE_SMOKE_STOCK_CODE,)


def test_load_engine_v2_price_frames_uses_panel_source_and_records_missing_symbols(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with offline_runtime_env(tmp_path, engine="v2"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2")
        cfg = replace(
            cfg,
            backtest=replace(cfg.backtest, offset_days=0),
            panel=replace(cfg.panel, source="parquet"),
            mysql=replace(cfg.mysql, daily_fields=("volume",)),
        )
        calls: dict[str, object] = {}

        def _fake_read_price_panel(stock_codes, **kwargs):
            calls["stock_codes"] = tuple(stock_codes)
            calls["source"] = kwargs.get("source")
            calls["columns"] = tuple(kwargs.get("columns") or ())
            return pd.DataFrame(
                {
                    "trade_date": ["20250103", "20250102"],
                    "stock_code": ["aaa.sz", "AAA.SZ"],
                    "open": [11.0, 10.0],
                    "high": [11.5, 10.5],
                    "low": [10.5, 9.5],
                    "close": [11.2, 10.2],
                    "volume": [1200, 1000],
                }
            )

        monkeypatch.setattr(engine_v2_session_runner, "read_price_panel", _fake_read_price_panel)
        monkeypatch.setattr(
            engine_v2_session_runner,
            "read_ohlcv_from_mysql",
            lambda *args, **kwargs: pytest.fail("panel source should not fall back to per-symbol mysql"),
        )

        result = load_engine_v2_price_frames(
            cfg,
            ("bbb.sz", "aaa.sz"),
            spec=_v2_price_load_spec(),
        )

    assert calls["stock_codes"] == ("AAA.SZ", "BBB.SZ")
    assert calls["source"] == "parquet"
    assert "volume" in calls["columns"]
    assert result.source == "panel:parquet"
    assert result.loaded_universe == ("AAA.SZ",)
    assert result.requested_universe == ("AAA.SZ", "BBB.SZ")
    assert result.skipped == ({"symbol": "BBB.SZ", "reason": "missing_price"},)
    frame = result.frames["AAA.SZ"]
    assert frame["trade_date"].tolist() == [pd.Timestamp("2025-01-02"), pd.Timestamp("2025-01-03")]
    assert frame["stock_code"].tolist() == ["AAA.SZ", "AAA.SZ"]
    assert frame["direction"].tolist() == ["", ""]
    assert result.diagnostics()["v2_native_price_frame_source"] == "panel:parquet"
    assert result.diagnostics()["v2_native_price_frame_panel_rows"] == 2


def test_load_engine_v2_price_frames_auto_falls_back_to_mysql(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with offline_runtime_env(tmp_path, engine="v2"):
        monkeypatch.delenv("LOCAL_DATA_DIR", raising=False)
        monkeypatch.delenv("SAMPLE_DATA_DIR", raising=False)
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2")
        cfg = replace(
            cfg,
            backtest=replace(cfg.backtest, offset_days=0),
            panel=replace(cfg.panel, source="auto"),
            mysql=replace(cfg.mysql, daily_fields=("volume",)),
        )
        mysql_calls: list[str] = []

        def _fake_read_ohlcv_from_mysql(symbol, **kwargs):
            mysql_calls.append(symbol)
            return pd.DataFrame(
                {
                    "trade_date": ["20250102"],
                    "stock_code": [symbol],
                    "open": [10.0],
                    "high": [10.5],
                    "low": [9.5],
                    "close": [10.2],
                    "volume": [1000],
                }
            )

        monkeypatch.setattr(
            engine_v2_session_runner,
            "read_price_panel",
            lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("panel unavailable")),
        )
        monkeypatch.setattr(engine_v2_session_runner, "read_ohlcv_from_mysql", _fake_read_ohlcv_from_mysql)

        result = load_engine_v2_price_frames(
            cfg,
            ("aaa.sz",),
            spec=_v2_price_load_spec(),
        )

    assert mysql_calls == ["AAA.SZ"]
    assert result.source == "mysql_per_symbol"
    assert result.fallback_reason.startswith("panel_error: panel unavailable")
    assert result.loaded_universe == ("AAA.SZ",)
    assert result.diagnostics()["v2_native_price_frame_fallback_reason"].startswith("panel_error:")


def test_load_engine_v2_price_frames_off_skips_panel_reader(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with offline_runtime_env(tmp_path, engine="v2"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2")
        cfg = replace(
            cfg,
            backtest=replace(cfg.backtest, offset_days=0),
            panel=replace(cfg.panel, source="off"),
            mysql=replace(cfg.mysql, daily_fields=("volume",)),
        )

        def _fake_read_ohlcv_from_mysql(symbol, **kwargs):
            return pd.DataFrame(
                {
                    "trade_date": ["20250102"],
                    "stock_code": [symbol],
                    "open": [10.0],
                    "high": [10.5],
                    "low": [9.5],
                    "close": [10.2],
                    "volume": [1000],
                }
            )

        monkeypatch.setattr(
            engine_v2_session_runner,
            "read_price_panel",
            lambda *args, **kwargs: pytest.fail("panel reader should be skipped when source=off"),
        )
        monkeypatch.setattr(engine_v2_session_runner, "read_ohlcv_from_mysql", _fake_read_ohlcv_from_mysql)

        result = load_engine_v2_price_frames(
            cfg,
            ("aaa.sz",),
            spec=_v2_price_load_spec(),
        )

    assert result.source == "mysql_per_symbol"
    assert result.loaded_universe == ("AAA.SZ",)
    assert result.fallback_reason == ""


def test_load_engine_v2_price_frames_non_auto_panel_error_does_not_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with offline_runtime_env(tmp_path, engine="v2"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2")
        cfg = replace(
            cfg,
            backtest=replace(cfg.backtest, offset_days=0),
            panel=replace(cfg.panel, source="parquet"),
            mysql=replace(cfg.mysql, daily_fields=("volume",)),
        )
        monkeypatch.setattr(
            engine_v2_session_runner,
            "read_price_panel",
            lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("panel unavailable")),
        )
        monkeypatch.setattr(
            engine_v2_session_runner,
            "read_ohlcv_from_mysql",
            lambda *args, **kwargs: pytest.fail("non-auto panel error should not fall back"),
        )

        with pytest.raises(RuntimeError, match="panel unavailable"):
            load_engine_v2_price_frames(
                cfg,
                ("aaa.sz",),
                spec=_v2_price_load_spec(),
            )


def test_run_engine_v2_session_accepts_native_v2_strategy(tmp_path: Path) -> None:
    class NativeV2Strategy:
        def generate_intents(self, *, run_spec, market_data):
            from engine_v2.domain.enums import IntentSide
            from engine_v2.domain.intents import SignalIntent

            del market_data
            return (
                SignalIntent(
                    trade_date=run_spec.start_date,
                    symbol=run_spec.universe[0],
                    side=IntentSide.LONG,
                    score=1.0,
                ),
            )

    with offline_runtime_env(tmp_path, engine="v2", v2_runner_mode="interleaved"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2", v2_runner_mode="interleaved")
        ctx = RuntimeContext(
            cfg=cfg,
            start_ts=time.time(),
            run_id="native_v2_strategy",
            runtime_cache=create_runtime_cache(),
            output_root=tmp_path,
            run_meta_dir=tmp_path,
            tag_log_path=tmp_path / "tags.log",
            logger=logging.getLogger("test_engine_v2_session_runner"),
            raw_print=lambda *args, **kwargs: None,
            warn_collector=WarningCollector(),
        )

        result = run_engine_v2_session(
            ctx,
            NativeV2Strategy(),
            spec=StrategySpec(
                top_n=1,
                sort_spec=(("score", False),),
                price_columns=("open", "high", "low", "close", "volume"),
                use_index_timing=False,
                use_board_timing=False,
                board_index_codes=(),
                require_board_member=False,
                portfolio_num_j=1,
                portfolio_num_i=1,
            ),
            execution_policy=object(),
            risk_cfg=object(),
        )

    assert isinstance(result, EngineV2SessionResult)
    assert result.run_result.request.strategy.__class__.__name__ == "NativeV2Strategy"
    assert result.run_result.request.run_spec.universe == (OFFLINE_SMOKE_STOCK_CODE,)
    assert result.run_result.request.portfolio_policy.sizing_policy.denominator == 1


def test_run_engine_v2_session_prefers_native_panel_signals_before_legacy_adapter(tmp_path: Path) -> None:
    class NativePanelStrategy:
        called = False

        def build_v2_signals(self, panel: pd.DataFrame) -> pd.DataFrame:
            self.called = True
            assert sorted(panel["stock_code"].unique(), key=str.casefold) == [OFFLINE_SMOKE_STOCK_CODE]
            signals = panel.loc[:, ["trade_date", "stock_code"]].copy()
            signals["side"] = "long"
            signals["score"] = 1.0
            return signals

        def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
            raise AssertionError("native panel strategy should not use legacy trade_function")

    strategy = NativePanelStrategy()
    with offline_runtime_env(tmp_path, engine="v2", v2_runner_mode="interleaved"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2", v2_runner_mode="interleaved")
        ctx = RuntimeContext(
            cfg=cfg,
            start_ts=time.time(),
            run_id="native_panel_v2_strategy",
            runtime_cache=create_runtime_cache(),
            output_root=tmp_path,
            run_meta_dir=tmp_path,
            tag_log_path=tmp_path / "tags.log",
            logger=logging.getLogger("test_engine_v2_session_runner"),
            raw_print=lambda *args, **kwargs: None,
            warn_collector=WarningCollector(),
        )

        result = run_engine_v2_session(
            ctx,
            strategy,
            spec=StrategySpec(
                top_n=1,
                sort_spec=(("score", False),),
                price_columns=("open", "high", "low", "close", "volume"),
                use_index_timing=False,
                use_board_timing=False,
                board_index_codes=(),
                require_board_member=False,
                portfolio_num_j=1,
                portfolio_num_i=1,
            ),
            execution_policy=object(),
            risk_cfg=object(),
        )

    assert strategy.called
    assert result.run_result.request.strategy.__class__.__name__ == "PanelSignalAdapter"
    assert result.run_result.intents[0].symbol == OFFLINE_SMOKE_STOCK_CODE


def test_run_engine_v2_session_uses_topn_as_sizing_denominator(tmp_path: Path) -> None:
    class NativeV2Strategy:
        def generate_intents(self, *, run_spec, market_data):
            from engine_v2.domain.enums import IntentSide
            from engine_v2.domain.intents import SignalIntent

            del market_data
            return (
                SignalIntent(
                    trade_date=run_spec.start_date,
                    symbol=run_spec.universe[0],
                    side=IntentSide.LONG,
                    score=1.0,
                ),
            )

    with offline_runtime_env(tmp_path, engine="v2", v2_runner_mode="interleaved"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2", v2_runner_mode="interleaved")
        ctx = RuntimeContext(
            cfg=cfg,
            start_ts=time.time(),
            run_id="native_v2_sizing_denominator",
            runtime_cache=create_runtime_cache(),
            output_root=tmp_path,
            run_meta_dir=tmp_path,
            tag_log_path=tmp_path / "tags.log",
            logger=logging.getLogger("test_engine_v2_session_runner"),
            raw_print=lambda *args, **kwargs: None,
            warn_collector=WarningCollector(),
        )

        result = run_engine_v2_session(
            ctx,
            NativeV2Strategy(),
            spec=StrategySpec(
                top_n=4,
                sort_spec=(("score", False),),
                price_columns=("open", "high", "low", "close", "volume"),
                use_index_timing=False,
                use_board_timing=False,
                board_index_codes=(),
                require_board_member=False,
                portfolio_num_j=2,
                portfolio_num_i=2,
            ),
            execution_policy=object(),
            risk_cfg=object(),
        )

    policy = result.run_result.request.portfolio_policy
    assert policy.top_n == 4
    assert policy.sizing_policy.denominator == 4


def test_run_engine_v2_session_uses_configured_rule_template(tmp_path: Path) -> None:
    class NativeV2Strategy:
        def generate_intents(self, *, run_spec, market_data):
            from engine_v2.domain.enums import IntentSide
            from engine_v2.domain.intents import SignalIntent

            del market_data
            return (
                SignalIntent(
                    trade_date=run_spec.start_date,
                    symbol=run_spec.universe[0],
                    side=IntentSide.LONG,
                    score=1.0,
                ),
            )

    with offline_runtime_env(tmp_path, engine="v2", v2_runner_mode="interleaved"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2", v2_runner_mode="interleaved")
        cfg = replace(
            cfg,
            run=replace(cfg.run, v2_rule_module="strategies.templates.v2_rule_template"),
        )
        ctx = RuntimeContext(
            cfg=cfg,
            start_ts=time.time(),
            run_id="native_v2_rule_template",
            runtime_cache=create_runtime_cache(),
            output_root=tmp_path,
            run_meta_dir=tmp_path,
            tag_log_path=tmp_path / "tags.log",
            logger=logging.getLogger("test_engine_v2_session_runner"),
            raw_print=lambda *args, **kwargs: None,
            warn_collector=WarningCollector(),
        )

        result = run_engine_v2_session(
            ctx,
            NativeV2Strategy(),
            spec=StrategySpec(
                top_n=1,
                sort_spec=(("score", False),),
                price_columns=("open", "high", "low", "close", "volume"),
                use_index_timing=False,
                use_board_timing=False,
                board_index_codes=(),
                require_board_member=False,
                portfolio_num_j=1,
                portfolio_num_i=1,
            ),
            execution_policy=object(),
            risk_cfg=object(),
        )

    metadata = result.run_result.request.metadata
    diagnostics = result.diagnostics
    assert metadata["root_v2_rule_module"] == "strategies.templates.v2_rule_template"
    assert metadata["compiled_rule_template_id"] == "user_v2_rule_template"
    assert diagnostics["compiled_rule_template_id"] == "user_v2_rule_template"
    assert result.run_result.request.portfolio_policy.max_positions == 4
    assert result.run_result.request.portfolio_policy.inner.top_n == 4
