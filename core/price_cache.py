from __future__ import annotations

import os
from typing import Dict, Optional

import pandas as pd

from core.dataframe_schema import normalize_price_frame
from core.exceptions import PriceDataError
from core.runtime_cache import RuntimeCacheLike
from core.schema import PRICE_NORMALIZED_ATTR

_NORMALIZED_ATTR = PRICE_NORMALIZED_ATTR


class PriceDataCache:
    """
    统一的价格数据缓存层。

    - fast_pipeline=True 时可复用 runtime_cache.prices.stock_data_dict
    - 非 fast_pipeline 时使用内存缓存
    - 自动做 normalize_price_frame 并标记，避免重复规范化
    """

    def __init__(
        self,
        *,
        cfg=None,
        runtime_cache: RuntimeCacheLike | None = None,
        frames: Dict[str, pd.DataFrame] | None = None,
        use_runtime_cache: bool = False,
        allow_missing: bool = False,
    ) -> None:
        if cfg is None:
            raise ValueError("PriceDataCache 需要显式传入 cfg。")
        self.cfg = cfg
        self.runtime_cache = runtime_cache
        self.frames = frames
        self.use_runtime_cache = bool(use_runtime_cache)
        self.allow_missing = bool(allow_missing)
        self._mem_cache: Dict[str, pd.DataFrame] = {}
        self.cache_hits = 0
        self.cache_misses = 0

    def _mark_normalized(self, df: pd.DataFrame) -> pd.DataFrame:
        df.attrs[_NORMALIZED_ATTR] = True
        return df

    def _is_normalized(self, df: pd.DataFrame) -> bool:
        return bool(df.attrs.get(_NORMALIZED_ATTR, False))

    def _normalize_if_needed(self, df: pd.DataFrame, *, code: str, source: str) -> pd.DataFrame:
        if self._is_normalized(df):
            return df
        out = normalize_price_frame(df, stock_code=code, source=source)
        return self._mark_normalized(out)

    def _get_from_runtime_cache(self, code: str) -> Optional[pd.DataFrame]:
        if self.frames is not None:
            return self.frames.get(code)
        if not (self.use_runtime_cache and self.runtime_cache is not None):
            return None
        return self.runtime_cache.prices.stock_data_dict.get(code)

    def _put_to_runtime_cache(self, code: str, df: pd.DataFrame) -> None:
        if self.frames is not None:
            self.frames[code] = df
        if self.use_runtime_cache and self.runtime_cache is not None:
            self.runtime_cache.prices.stock_data_dict[code] = df

    def _get_from_mem(self, code: str) -> Optional[pd.DataFrame]:
        return self._mem_cache.get(code)

    def _put_to_mem(self, code: str, df: pd.DataFrame) -> None:
        self._mem_cache[code] = df

    def get(self, code: str, *, allow_missing: Optional[bool] = None) -> Optional[pd.DataFrame]:
        code = str(code).strip()
        allow_missing = self.allow_missing if allow_missing is None else bool(allow_missing)

        df = self._get_from_runtime_cache(code)
        if df is not None:
            self.cache_hits += 1
            df = self._normalize_if_needed(df, code=code, source="memory")
            # 归一化后回写，避免下次重复 normalize
            self._put_to_runtime_cache(code, df)
            return df

        df = self._get_from_mem(code)
        if df is not None:
            self.cache_hits += 1
            return df

        path = os.path.join(str(self.cfg.paths.stock_data), f"{code}_data.csv")
        if not os.path.exists(path):
            self.cache_misses += 1
            if allow_missing:
                return None
            raise PriceDataError(f"{code}: stock_data 文件不存在：{path}")

        try:
            df = pd.read_csv(path)
        except Exception as e:
            self.cache_misses += 1
            raise PriceDataError(f"{code}: stock_data 读取失败：{e}") from e

        df = self._normalize_if_needed(df, code=code, source=path)
        self.cache_misses += 1
        # 缓存到 runtime cache 或进程内存
        if self.use_runtime_cache:
            self._put_to_runtime_cache(code, df)
        else:
            self._put_to_mem(code, df)
        return df

    def get_stats(self) -> dict:
        total = self.cache_hits + self.cache_misses
        hit_rate = self.cache_hits / total if total else 0.0
        return {
            "hits": self.cache_hits,
            "misses": self.cache_misses,
            "hit_rate": hit_rate,
            "mem_cache": len(self._mem_cache),
        }
