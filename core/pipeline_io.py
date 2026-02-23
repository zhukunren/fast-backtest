from __future__ import annotations

from config import get_config


def is_fast_pipeline(cfg=None) -> bool:
    cfg = cfg or get_config()
    return bool(cfg.run.fast_pipeline)


def should_write_outputs(cfg=None) -> bool:
    return not is_fast_pipeline(cfg)
