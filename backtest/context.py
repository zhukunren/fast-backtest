"""
Backtest shared context.
"""
from __future__ import annotations

from dataclasses import dataclass
import logging
from config import AppConfig
from core.execution_policy import ExecutionPolicy
from core.global_store import MemoryStore
from core.strategy_protocol import StrategyLike
from core.strategy_spec import RiskControlSpec, StrategySpec


@dataclass(frozen=True)
class BacktestContext:
    cfg: AppConfig
    spec: StrategySpec
    execution_policy: ExecutionPolicy
    risk_cfg: RiskControlSpec | None
    store: MemoryStore
    price_cache: object | None = None
    stock_code_list: tuple[str, ...] | None = None
    strategy: StrategyLike | None = None
    logger: logging.Logger | None = None
    run_id: str | None = None

    @property
    def fast_pipeline(self) -> bool:
        return bool(self.cfg.run.fast_pipeline)


def create_backtest_context(
    *,
    cfg: AppConfig,
    spec: StrategySpec,
    execution_policy: ExecutionPolicy,
    risk_cfg: RiskControlSpec | None = None,
    store: MemoryStore,
    price_cache: object | None = None,
    stock_code_list: tuple[str, ...] | None = None,
    strategy: StrategyLike | None = None,
    logger: logging.Logger | None = None,
    run_id: str | None = None,
) -> BacktestContext:
    return BacktestContext(
        cfg=cfg,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
        store=store,
        price_cache=price_cache,
        stock_code_list=stock_code_list,
        strategy=strategy,
        logger=logger,
        run_id=run_id,
    )
