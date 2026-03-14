"""
Backtest shared context.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.global_store import MemoryStore


@dataclass(frozen=True)
class BacktestContext:
    cfg: Any
    spec: Any
    execution_policy: Any
    risk_cfg: Any | None
    store: MemoryStore
    logger: Any = None
    run_id: str | None = None

    @property
    def fast_pipeline(self) -> bool:
        return bool(self.cfg.run.fast_pipeline)


def create_backtest_context(
    *,
    cfg: Any,
    spec: Any,
    execution_policy: Any,
    risk_cfg: Any | None = None,
    store: MemoryStore,
    logger: Any = None,
    run_id: str | None = None,
) -> BacktestContext:
    return BacktestContext(
        cfg=cfg,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
        store=store,
        logger=logger,
        run_id=run_id,
    )
