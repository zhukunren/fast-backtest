from __future__ import annotations

from pathlib import Path
from typing import Callable

from core.caching.runtime_cache import OutputSink, clear_runtime_cache


def is_fast_pipeline(cfg) -> bool:
    return bool(cfg.run.fast_pipeline)


def should_write_outputs(cfg) -> bool:
    return not is_fast_pipeline(cfg)


def clear_output_files(
    cfg,
    *,
    output_sink: OutputSink | None = None,
    printer: Callable[[str], None] = print,
) -> None:
    """清理输出文件（限定在 config.paths.* 输出目录）。"""
    for p in [
        cfg.paths.signal_data,
        cfg.paths.stock_data,
        cfg.paths.trade_data,
        cfg.paths.return_date,
        cfg.paths.return_date_with_returns,
        cfg.paths.net_value_unique_date,
    ]:
        p = Path(p)
        if not p.is_dir():
            continue
        for child in sorted(p.iterdir(), key=lambda x: str(x.name).casefold()):
            if not child.is_file():
                continue
            if child.suffix.lower() not in {".csv", ".xlsx", ".xls"}:
                continue
            try:
                child.unlink()
            except FileNotFoundError:
                continue
            except PermissionError as e:
                printer(f"[WARN] 无法删除文件（权限不足）: {child} error={e}")
            except Exception as e:
                printer(f"[WARN] 删除文件失败: {child} error={e}")
    printer("输出目录清理完成")
    if output_sink is not None:
        clear_runtime_cache(runtime_cache=output_sink)
