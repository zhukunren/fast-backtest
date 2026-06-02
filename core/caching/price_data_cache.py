from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Dict, Optional

import pandas as pd

from core.dataframe_schema import normalize_price_frame
from core.exceptions import PriceDataNotFoundError, PriceDataReadError, PriceCacheError
from core.caching.price_l2 import (
    PriceParquetL2Cache,
    default_price_l2_cache_dir,
    price_l2_cache_enabled_from_env,
    price_l2_cache_write_enabled_from_env,
)
from core.caching.price_frame import (
    is_price_frame_normalized,
    mark_price_frame_normalized,
    normalize_price_cache_code,
    normalized_price_cache_codes,
    slice_price_frame_by_date,
)
from core.caching.runtime_cache import RuntimeCacheLike


logger = logging.getLogger(__name__)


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
        l2_cache: PriceParquetL2Cache | None = None,
        use_l2_cache: bool | None = None,
        write_l2_cache: bool | None = None,
    ) -> None:
        if cfg is None:
            raise ValueError("PriceDataCache 需要显式传入 cfg。")
        self.cfg = cfg
        self.runtime_cache = runtime_cache
        self.frames = frames
        self.use_runtime_cache = bool(use_runtime_cache)
        self.allow_missing = bool(allow_missing)
        self._mem_cache: Dict[str, pd.DataFrame] = {}
        self._l2_cache = l2_cache
        self.use_l2_cache = price_l2_cache_enabled_from_env() if use_l2_cache is None else bool(use_l2_cache)
        self.write_l2_cache = price_l2_cache_write_enabled_from_env(
            default=self.use_l2_cache,
        ) if write_l2_cache is None else bool(write_l2_cache)
        self.cache_hits = 0
        self.cache_misses = 0
        self.requires_thread_backend = True
        self.worker_shared_proxy_enabled = False

    def _mark_normalized(self, df: pd.DataFrame) -> pd.DataFrame:
        return mark_price_frame_normalized(df)

    def _is_normalized(self, df: pd.DataFrame) -> bool:
        return is_price_frame_normalized(df)

    def _normalize_if_needed(self, df: pd.DataFrame, *, code: str, source: str) -> pd.DataFrame:
        if self._is_normalized(df):
            return df
        out = normalize_price_frame(df, stock_code=code, source=source)
        self._record_normalized()
        return self._mark_normalized(out)

    def _runtime_price_diagnostics(self):
        diagnostics = getattr(self.runtime_cache, "diagnostics", None)
        return getattr(diagnostics, "price_cache", None)

    def _record_hit(self, source: str) -> None:
        diagnostics = self._runtime_price_diagnostics()
        if diagnostics is not None and hasattr(diagnostics, "record_hit"):
            diagnostics.record_hit(source)

    def _record_miss(self, reason: str) -> None:
        diagnostics = self._runtime_price_diagnostics()
        if diagnostics is not None and hasattr(diagnostics, "record_miss"):
            diagnostics.record_miss(reason)

    def _record_write(self, target: str) -> None:
        diagnostics = self._runtime_price_diagnostics()
        if diagnostics is not None and hasattr(diagnostics, "record_write"):
            diagnostics.record_write(target)

    def _record_normalized(self) -> None:
        diagnostics = self._runtime_price_diagnostics()
        if diagnostics is not None and hasattr(diagnostics, "record_normalized"):
            diagnostics.record_normalized()

    def _get_mapping_frame(self, mapping: Dict[str, pd.DataFrame], code: str) -> Optional[pd.DataFrame]:
        df = mapping.get(code)
        if df is not None:
            return df
        folded = code.casefold()
        for raw_code, value in mapping.items():
            if str(raw_code).strip().casefold() == folded:
                return value
        return None

    def _get_from_runtime_cache(self, code: str) -> tuple[Optional[pd.DataFrame], str | None]:
        if self.frames is not None:
            return self._get_mapping_frame(self.frames, code), "frames"
        if not (self.use_runtime_cache and self.runtime_cache is not None):
            return None, None
        return self._get_mapping_frame(self.runtime_cache.prices.stock_data_dict, code), "runtime"

    def _put_to_runtime_cache(self, code: str, df: pd.DataFrame) -> None:
        if self.frames is not None:
            self.frames[code] = df
            self._record_write("frames")
        if self.use_runtime_cache and self.runtime_cache is not None:
            self.runtime_cache.prices.stock_data_dict[code] = df
            self._record_write("runtime")

    def _get_from_mem(self, code: str) -> Optional[pd.DataFrame]:
        return self._mem_cache.get(code)

    def _put_to_mem(self, code: str, df: pd.DataFrame) -> None:
        self._mem_cache[code] = df
        self._record_write("mem")

    def _get_l2_cache(self) -> PriceParquetL2Cache | None:
        if not self.use_l2_cache and not self.write_l2_cache:
            return None
        if self._l2_cache is None:
            self._l2_cache = PriceParquetL2Cache(default_price_l2_cache_dir(self.cfg))
        return self._l2_cache

    def _try_read_l2_cache(self, code: str, path: Path) -> Optional[pd.DataFrame]:
        """
        尝试从 L2 缓存读取。

        Returns:
            DataFrame 或 None（缓存未命中，或非致命读取/解析失败）

        Raises:
            PriceCacheError: L2 权限/磁盘类严重错误，避免静默掩盖环境故障。
        """
        l2_cache = self._get_l2_cache()
        if not (self.use_l2_cache and l2_cache is not None):
            return None

        try:
            cached = l2_cache.read_if_fresh(code, source_csv_path=path)
            if cached is None:
                return None

            df = self._normalize_if_needed(cached.frame, code=code, source=str(cached.path))
            self.cache_hits += 1
            self._record_hit("l2_parquet")
            return df

        except PermissionError as e:
            # 权限错误应该抛出，这是配置问题
            logger.error(f"L2 cache permission denied for {code}: {e}")
            self._record_miss("l2_read_error")
            raise PriceCacheError(f"L2 缓存权限错误 {code}: {e}") from e

        except OSError as e:
            # 磁盘错误（满盘、损坏等）应该抛出
            if e.errno in (28, 30):  # ENOSPC, EROFS
                logger.error(f"L2 cache disk error for {code}: {e}")
                self._record_miss("l2_read_error")
                raise PriceCacheError(f"L2 缓存磁盘错误 {code}: {e}") from e
            # 其他 OSError 记录日志但继续
            logger.warning(f"L2 cache read failed for {code}: {e}")
            self._record_miss("l2_read_error")
            return None

        except Exception as e:
            # 其他异常（格式错误、解析失败等）记录日志但继续
            logger.warning(f"L2 cache read failed for {code}: {e}")
            self._record_miss("l2_read_error")
            return None

    def _try_write_l2_cache(self, code: str, df: pd.DataFrame, path: Path) -> None:
        """
        尝试写入 L2 缓存，失败时记录日志但不抛出异常
        """
        if not self.write_l2_cache:
            return

        l2_cache = self._get_l2_cache()
        if l2_cache is None:
            return

        try:
            l2_cache.write(code, df, source_csv_path=path)
            self._record_write("l2_parquet")

        except PermissionError as e:
            logger.error(f"L2 cache write permission denied for {code}: {e}")
            self._record_miss("l2_write_error")
            # 权限错误不抛出，避免阻塞主流程

        except OSError as e:
            if e.errno in (28, 30):  # ENOSPC, EROFS
                logger.error(f"L2 cache write disk error for {code}: {e}")
                self._record_miss("l2_write_error")
                # 磁盘错误不抛出，但记录严重日志
            else:
                logger.warning(f"L2 cache write failed for {code}: {e}")
                self._record_miss("l2_write_error")

        except Exception as e:
            logger.warning(f"L2 cache write failed for {code}: {e}")
            self._record_miss("l2_write_error")

    def __len__(self) -> int:
        return len(self.available_codes())

    def available_codes(self) -> set[str]:
        codes: set[str] = set(self._mem_cache)
        if self.frames is not None:
            codes.update(str(code) for code in self.frames)
        if self.use_runtime_cache and self.runtime_cache is not None:
            codes.update(str(code) for code in self.runtime_cache.prices.stock_data_dict)
        l2_cache = self._get_l2_cache()
        if self.use_l2_cache and l2_cache is not None:
            codes.update(l2_cache.available_codes())
        return set(normalized_price_cache_codes(codes))

    def row_count(self, stock_code: str) -> int:
        code = normalize_price_cache_code(stock_code)
        df, _source = self._get_from_runtime_cache(code)
        if df is None:
            df = self._get_from_mem(code)
        if df is not None:
            try:
                return max(0, int(len(df)))
            except Exception:
                return 0
        l2_cache = self._get_l2_cache()
        if self.use_l2_cache and l2_cache is not None:
            manifest = l2_cache.read_manifest(code)
            if isinstance(manifest, dict):
                try:
                    return max(0, int(manifest.get("rows") or 0))
                except Exception:
                    return 0
        return 0

    def get(self, code: str, *, allow_missing: Optional[bool] = None) -> Optional[pd.DataFrame]:
        code = normalize_price_cache_code(code)
        allow_missing = self.allow_missing if allow_missing is None else bool(allow_missing)

        # 1. 检查 runtime cache
        df, source = self._get_from_runtime_cache(code)
        if df is not None:
            self.cache_hits += 1
            self._record_hit(source or "runtime")
            df = self._normalize_if_needed(df, code=code, source="memory")
            self._put_to_runtime_cache(code, df)
            return df

        # 2. 检查进程内存缓存
        df = self._get_from_mem(code)
        if df is not None:
            self.cache_hits += 1
            self._record_hit("mem")
            return df

        # 3. 尝试 L2 缓存
        path = Path(str(self.cfg.paths.stock_data)) / f"{code}_data.csv"
        df = self._try_read_l2_cache(code, path)
        if df is not None:
            if self.use_runtime_cache:
                self._put_to_runtime_cache(code, df)
            else:
                self._put_to_mem(code, df)
            return df

        # 4. 读取 CSV 文件
        if not path.exists():
            self.cache_misses += 1
            self._record_miss("missing_file")
            if allow_missing:
                return None
            raise PriceDataNotFoundError(f"{code}: stock_data 文件不存在：{path}")

        try:
            df = pd.read_csv(path)
        except PermissionError as e:
            self.cache_misses += 1
            self._record_miss("read_error")
            raise PriceDataReadError(f"{code}: stock_data 权限错误：{e}") from e
        except pd.errors.ParserError as e:
            self.cache_misses += 1
            self._record_miss("read_error")
            raise PriceDataReadError(f"{code}: stock_data 格式错误：{e}") from e
        except Exception as e:
            self.cache_misses += 1
            self._record_miss("read_error")
            raise PriceDataReadError(f"{code}: stock_data 读取失败：{e}") from e

        df = self._normalize_if_needed(df, code=code, source=str(path))
        self.cache_misses += 1
        self._record_miss("disk_read")

        # 5. 写入 L2 缓存（失败不影响主流程）
        self._try_write_l2_cache(code, df, path)

        # 6. 缓存到内存
        if self.use_runtime_cache:
            self._put_to_runtime_cache(code, df)
        else:
            self._put_to_mem(code, df)

        return df

    def slice_df(
        self,
        stock_code: str,
        start_date: str,
        end_date: str,
        *,
        allow_missing: Optional[bool] = None,
    ) -> Optional[pd.DataFrame]:
        code = normalize_price_cache_code(stock_code)
        df = self.get(code, allow_missing=allow_missing)
        if df is None:
            return None
        return slice_price_frame_by_date(
            df,
            stock_code=code,
            start_date=start_date,
            end_date=end_date,
        )

    def get_stats(self) -> dict:
        total = self.cache_hits + self.cache_misses
        hit_rate = self.cache_hits / total if total else 0.0
        stats = {
            "hits": self.cache_hits,
            "misses": self.cache_misses,
            "hit_rate": hit_rate,
            "mem_cache": len(self._mem_cache),
            "l2_cache_enabled": bool(self.use_l2_cache),
        }
        if self._l2_cache is not None:
            stats["l2_cache_dir"] = str(self._l2_cache.root)
        runtime_cache = self.runtime_cache
        if runtime_cache is not None and hasattr(runtime_cache, "diagnostics_snapshot"):
            stats["runtime_cache"] = runtime_cache.diagnostics_snapshot()
        return stats
