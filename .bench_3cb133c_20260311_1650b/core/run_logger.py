from __future__ import annotations

import logging
from pathlib import Path


def get_run_logger(run_id: str, log_dir: Path, *, name: str = "backtest") -> logging.Logger:
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)

    logger_name = f"{name}.{run_id}"
    logger = logging.getLogger(logger_name)
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    logger.propagate = False

    log_path = log_dir / f"{name}_{run_id}.log"
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


def log_kv(logger: logging.Logger, event: str, **fields) -> None:
    parts = [f"{k}={v}" for k, v in fields.items()]
    msg = f"{event} " + " ".join(parts) if parts else event
    logger.info(msg)
