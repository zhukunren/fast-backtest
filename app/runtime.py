from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from config import AppConfig
from core import MemoryStore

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
    meta: dict[str, Any] | None = None

