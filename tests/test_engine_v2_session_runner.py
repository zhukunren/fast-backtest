from __future__ import annotations

import logging
import time
from dataclasses import replace
from pathlib import Path

import pytest

from app.backtest_session_service import run_backtest_session
from app.engine_v2_session_runner import (
    EngineV2SessionResult,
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


def test_resolve_engine_v2_universe_prefers_local_price_files(tmp_path: Path) -> None:
    with offline_runtime_env(tmp_path, engine="v2"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2")

        assert resolve_engine_v2_universe(cfg) == (OFFLINE_SMOKE_STOCK_CODE,)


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
