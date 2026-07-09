from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from config import AppConfig
from core.execution_policy import ExecutionPolicy
from core.caching.runtime_cache import RuntimeCache
from core.run_events import JsonlRunEventLogger
from core.strategy_spec import RiskControlSpec, StrategySpec
from core.universe import UniverseResolution

from .console import WarningCollector


@dataclass
class RuntimeIOContext:
    """Run-scoped IO, logging and output paths."""

    run_id: str
    runtime_cache: RuntimeCache
    output_root: Path
    run_meta_dir: Path
    tag_log_path: Path
    logger: logging.Logger
    raw_print: Callable[..., None]
    warn_collector: WarningCollector
    event_logger: JsonlRunEventLogger | None = None


@dataclass
class RuntimeStrategyContext:
    """Strategy contract resolved during bootstrap."""

    execution_policy: ExecutionPolicy | None = None
    strategy_spec: StrategySpec | None = None
    risk_cfg: RiskControlSpec | None = None
    universe_resolution: UniverseResolution | None = None


@dataclass
class RuntimeDiagnosticsContext:
    """Mutable diagnostics/metadata owned by one run."""

    meta: dict[str, Any] | None = None
    diagnostic_report: dict[str, Any] | None = None
    diagnostic_path: Path | None = None


@dataclass
class RuntimeContext:
    cfg: AppConfig
    start_ts: float
    run_id: str
    runtime_cache: RuntimeCache
    output_root: Path
    run_meta_dir: Path
    tag_log_path: Path
    logger: logging.Logger
    raw_print: Callable[..., None]
    warn_collector: WarningCollector
    execution_policy: ExecutionPolicy | None = None
    strategy_spec: StrategySpec | None = None
    risk_cfg: RiskControlSpec | None = None
    universe_resolution: UniverseResolution | None = None
    meta: dict[str, Any] | None = None
    diagnostic_report: dict[str, Any] | None = None
    diagnostic_path: Path | None = None
    event_logger: JsonlRunEventLogger | None = None

    @property
    def io_context(self) -> RuntimeIOContext:
        return RuntimeIOContext(
            run_id=self.run_id,
            runtime_cache=self.runtime_cache,
            output_root=self.output_root,
            run_meta_dir=self.run_meta_dir,
            tag_log_path=self.tag_log_path,
            logger=self.logger,
            raw_print=self.raw_print,
            warn_collector=self.warn_collector,
            event_logger=self.event_logger,
        )

    @property
    def strategy_context(self) -> RuntimeStrategyContext:
        return RuntimeStrategyContext(
            execution_policy=self.execution_policy,
            strategy_spec=self.strategy_spec,
            risk_cfg=self.risk_cfg,
            universe_resolution=self.universe_resolution,
        )

    @property
    def diagnostics_context(self) -> RuntimeDiagnosticsContext:
        return RuntimeDiagnosticsContext(
            meta=self.meta,
            diagnostic_report=self.diagnostic_report,
            diagnostic_path=self.diagnostic_path,
        )

