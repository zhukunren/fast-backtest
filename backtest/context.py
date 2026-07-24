"""
Backtest shared context.
"""
from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import TYPE_CHECKING

from core.caching.runtime_cache import create_runtime_cache
from core.run_metadata import create_run_id

if TYPE_CHECKING:
    from config.models import AppConfig
    from core.execution_policy import ExecutionPolicy
    from core.market_timing import BoardMemberCache, IndexTimingCache
    from core.caching.runtime_cache import RuntimeCache
    from core.strategy_protocol import StrategyLike
    from core.strategy_spec import RiskControlSpec, StrategySpec
    from core.universe import UniverseResolution
    from backtest.signal.board_cache import BoardTimeCache


@dataclass(frozen=True)
class BacktestContext:
    cfg: AppConfig
    spec: StrategySpec | None
    execution_policy: ExecutionPolicy
    risk_cfg: RiskControlSpec | None
    runtime_cache: RuntimeCache
    timing_cache: IndexTimingCache
    board_member_cache: BoardMemberCache
    board_time_cache: BoardTimeCache
    price_cache: object | None = None
    stock_code_list: tuple[str, ...] | None = None
    universe_resolution: UniverseResolution | None = None
    strategy: StrategyLike | None = None
    logger: logging.Logger | None = None
    run_id: str | None = None
    defer_artifact_publish: bool = False

    @property
    def fast_pipeline(self) -> bool:
        return bool(self.cfg.run.fast_pipeline)


def create_backtest_context(
    *,
    cfg: AppConfig,
    spec: StrategySpec | None,
    execution_policy: ExecutionPolicy,
    risk_cfg: RiskControlSpec | None = None,
    runtime_cache: RuntimeCache | None = None,
    timing_cache: IndexTimingCache | None = None,
    board_member_cache: BoardMemberCache | None = None,
    board_time_cache: BoardTimeCache | None = None,
    price_cache: object | None = None,
    stock_code_list: tuple[str, ...] | None = None,
    universe_resolution: UniverseResolution | None = None,
    strategy: StrategyLike | None = None,
    logger: logging.Logger | None = None,
    run_id: str | None = None,
    defer_artifact_publish: bool = False,
) -> BacktestContext:
    from backtest.signal.board_cache import create_board_time_cache
    from core.market_timing import create_index_timing_cache
    from data.timing_readers import create_board_member_cache

    resolved_runtime_cache = runtime_cache if runtime_cache is not None else create_runtime_cache()
    return BacktestContext(
        cfg=cfg,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
        runtime_cache=resolved_runtime_cache,
        timing_cache=timing_cache if timing_cache is not None else create_index_timing_cache(),
        board_member_cache=board_member_cache if board_member_cache is not None else create_board_member_cache(),
        board_time_cache=board_time_cache if board_time_cache is not None else create_board_time_cache(),
        price_cache=price_cache,
        stock_code_list=stock_code_list,
        universe_resolution=universe_resolution,
        strategy=strategy,
        logger=logger,
        run_id=str(run_id or "").strip() or create_run_id(),
        defer_artifact_publish=bool(defer_artifact_publish),
    )
