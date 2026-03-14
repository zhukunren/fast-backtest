from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import pandas as pd

from core.normalizers import dedup_by_date_code


def load_candidate_signals(
    *,
    sort_cols: list[str],
    sort_asc: list[bool],
    store=None,
    cfg=None,
    fast_pipeline: bool,
    signal_dir: str | Path,
) -> Optional[pd.DataFrame]:
    """
    统一加载 TopN 候补信号（merged_signals_candidates.csv 或内存）。

    返回已规范化、排序、去重后的候补 DataFrame（若无候补返回 None）。
    """
    if cfg is None:
        raise ValueError("load_candidate_signals 需要显式传入 cfg")
    candidate_factor = float(cfg.run.topn_candidate_factor or 1.0)
    if candidate_factor <= 1.0:
        return None

    cand_df = None
    if fast_pipeline:
        cand_df = getattr(store, "merged_signals_candidates_df", None)
    else:
        cand_path = os.path.join(str(signal_dir), "merged_signals_candidates.csv")
        if os.path.exists(cand_path):
            cand_df = pd.read_csv(cand_path)

    if cand_df is None or len(cand_df) == 0:
        return None

    cand_df = dedup_by_date_code(
        cand_df,
        keep="first",
        sort_cols=sort_cols,
        sort_asc=sort_asc,
    )
    return cand_df
