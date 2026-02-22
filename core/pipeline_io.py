from __future__ import annotations

from config import get_config


def is_fast_pipeline(cfg=None) -> bool:
    cfg = cfg or get_config()
    return bool(getattr(cfg.run, "fast_pipeline", False))


def should_write_outputs(cfg=None) -> bool:
    return not is_fast_pipeline(cfg)
