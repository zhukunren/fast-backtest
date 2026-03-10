from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from config import AppConfig
from core.global_store import MemoryStore

from .console import WarningCollector


@dataclass
class RuntimeContext:
    cfg: AppConfig
    start_ts: float
    run_id: str
    store: MemoryStore
    output_root: Path
    run_meta_dir: Path
    logger: logging.Logger
    raw_print: Callable[..., None]
    warn_collector: WarningCollector
    execution_policy: Any | None = None
    strategy_spec: Any | None = None
    risk_cfg: Any | None = None
    meta: dict[str, Any] | None = None

