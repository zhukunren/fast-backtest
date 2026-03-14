from __future__ import annotations

def is_fast_pipeline(cfg) -> bool:
    return bool(cfg.run.fast_pipeline)


def should_write_outputs(cfg) -> bool:
    return not is_fast_pipeline(cfg)
