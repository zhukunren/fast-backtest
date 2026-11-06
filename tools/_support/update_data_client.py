"""TuShare client runtime for the data update tool."""

from __future__ import annotations

import functools
import io
import os
import re
import time
from collections.abc import Callable
from contextlib import redirect_stdout
from dataclasses import dataclass
from datetime import datetime, timedelta
from threading import Lock, Semaphore, current_thread
from typing import Any

import pandas as pd
import tushare as ts

from data.tushare_client import create_tushare_client, redact_tushare_error

Logger = Callable[[str], None]
ClientFactory = Callable[[str], Any]
RedactError = Callable[..., str]
PoolFactory = Callable[[tuple[str, ...], int, int], "TokenPool"]

MISSING_TOKEN_MESSAGE = (
    "缺少 TuShare token：请按主项目配置提供 [tushare] token，"
    "或设置 [tushare] token_env/token_env_alt 指向的环境变量"
    "（默认 TUSHARE_TOKEN 或 TS_TOKEN）；"
    "也可通过 --tushare-token、--tushare-token-env 或 --tushare-token-prompt 传入；"
    "不要把 token 写入源码。"
)


@dataclass(frozen=True, slots=True)
class ClientSettings:
    tokens: tuple[str, ...]
    per_token_concurrency: int
    cooldown_seconds: int
    retry_empty_response: bool
    max_rows: int
    range_max_depth: int
    log_calls: bool


class TokenCallError(Exception):
    def __init__(self, token_index: int, original: Exception, *, token: str, message: str | None = None) -> None:
        super().__init__(message or str(original))
        self.token_index = token_index
        self.original = original


class ProBarError(Exception):
    def __init__(self, original: Exception, output: str) -> None:
        super().__init__(str(original))
        self.original = original
        self.output = output or ""

    def __str__(self) -> str:
        output = self.output.strip()
        return f"{self.original} | pro_bar: {output}" if output else str(self.original)


def callable_name(fn: Any) -> str:
    if isinstance(fn, str):
        return fn
    name = getattr(fn, "__name__", None)
    if name:
        return str(name)
    inner_name = getattr(getattr(fn, "func", None), "__name__", None)
    return str(inner_name) if inner_name else type(fn).__name__


def parse_tokens(raw: str | None) -> list[str]:
    if not raw:
        return []
    parts = re.split(r"[,\s;]+", str(raw).strip())
    return [part.strip() for part in parts if part and part.strip()]


def is_rate_limit_error(error: Exception) -> bool:
    message = str(error)
    keywords = (
        "频率",
        "限流",
        "访问过于频繁",
        "每分钟",
        "每秒",
        "次数限制",
        "超过限制",
        "Too Many Requests",
        "429",
        "rate limit",
        "limit",
    )
    lowered = message.lower()
    return any(keyword.lower() in lowered for keyword in keywords)


def is_pro_bar_fn(fn: Any, *, ts_module: Any = ts) -> bool:
    if fn is ts_module.pro_bar:
        return True
    return isinstance(fn, functools.partial) and fn.func is ts_module.pro_bar


def ts_api_name(fn: Any, *, ts_module: Any = ts) -> str:
    if isinstance(fn, str):
        return fn
    if is_pro_bar_fn(fn, ts_module=ts_module):
        return "pro_bar"
    if isinstance(fn, functools.partial):
        if fn.keywords and "api_name" in fn.keywords:
            return str(fn.keywords["api_name"])
        if fn.args:
            return str(fn.args[0])
    return callable_name(fn)


def format_ts_fields(raw: Any) -> str:
    if raw is None:
        return "默认字段"
    text = str(raw).replace("\n", "").replace(" ", "")
    if len(text) <= 220:
        return text
    return text[:220] + f"...(+{len(text) - 220} chars)"


def format_ts_call_context(kwargs: dict[str, Any]) -> str:
    parts: list[str] = []
    for key in (
        "ts_code",
        "start_date",
        "end_date",
        "trade_date",
        "exchange",
        "list_status",
        "market",
        "asset",
        "freq",
        "adj",
    ):
        value = kwargs.get(key)
        if value is not None:
            parts.append(f"{key}={value}")
    parts.append(f"fields={format_ts_fields(kwargs.get('fields'))}")
    return ", ".join(parts)


def split_date_range_by_year(start_date: str, end_date: str) -> list[tuple[str, str]]:
    start = datetime.strptime(start_date, "%Y%m%d").date()
    end = datetime.strptime(end_date, "%Y%m%d").date()
    parts: list[tuple[str, str]] = []
    for year in range(start.year, end.year + 1):
        segment_start = max(start, datetime(year, 1, 1).date())
        segment_end = min(end, datetime(year, 12, 31).date())
        if segment_start <= segment_end:
            parts.append((segment_start.strftime("%Y%m%d"), segment_end.strftime("%Y%m%d")))
    return parts


def merge_frames(frames: list[pd.DataFrame]) -> pd.DataFrame:
    usable = [frame for frame in frames if frame is not None and not frame.empty]
    if not usable:
        return pd.DataFrame()
    merged = pd.concat(usable, ignore_index=True)
    for column in ("trade_date", "cal_date"):
        if column in merged.columns:
            return merged.drop_duplicates(subset=[column], keep="last").sort_values(column)
    return merged


class TokenPool:
    def __init__(
        self,
        tokens: tuple[str, ...] | list[str],
        per_token_concurrency: int,
        cooldown_seconds: int,
        *,
        client_factory: ClientFactory = create_tushare_client,
        redact_error: RedactError = redact_tushare_error,
        ts_module: Any = ts,
    ) -> None:
        self.tokens = list(tokens)
        self.pros = [client_factory(token) for token in self.tokens]
        self.sems = [Semaphore(max(1, int(per_token_concurrency))) for _ in self.tokens]
        self.cooldown_until = [0.0 for _ in self.tokens]
        self.cooldown_seconds = int(cooldown_seconds)
        self._redact_error = redact_error
        self._ts_module = ts_module
        self._lock = Lock()
        self._rr = 0

    def _pick_index(self) -> int:
        now = time.time()
        with self._lock:
            for _ in range(len(self.tokens)):
                index = self._rr
                self._rr = (self._rr + 1) % len(self.tokens)
                if self.cooldown_until[index] <= now:
                    return index
            return min(range(len(self.tokens)), key=lambda item: self.cooldown_until[item])

    def mark_rate_limited(self, token_index: int, cooldown_seconds: int | None = None) -> None:
        cooldown = self.cooldown_seconds if cooldown_seconds is None else int(cooldown_seconds)
        until = time.time() + max(1, cooldown)
        with self._lock:
            self.cooldown_until[token_index] = max(self.cooldown_until[token_index], until)

    def call(self, method_name: str, **kwargs: Any) -> tuple[int, Any]:
        if not self.tokens:
            raise RuntimeError("TS_TOKEN_POOL 未初始化")
        index = self._pick_index()
        wait = self.cooldown_until[index] - time.time()
        if wait > 0:
            time.sleep(min(wait, self.cooldown_seconds))
        semaphore = self.sems[index]
        semaphore.acquire()
        try:
            try:
                return index, getattr(self.pros[index], method_name)(**kwargs)
            except Exception as exc:
                raise TokenCallError(
                    index, exc, token=self.tokens[index], message=self._redact_error(exc, token=self.tokens[index])
                ) from None
        finally:
            semaphore.release()

    def call_query(self, api_name: str, **kwargs: Any) -> tuple[int, Any]:
        if not self.tokens:
            raise RuntimeError("TS_TOKEN_POOL 未初始化")
        index = self._pick_index()
        wait = self.cooldown_until[index] - time.time()
        if wait > 0:
            time.sleep(min(wait, self.cooldown_seconds))
        semaphore = self.sems[index]
        semaphore.acquire()
        try:
            try:
                return index, self.pros[index].query(api_name, **kwargs)
            except Exception as exc:
                raise TokenCallError(
                    index, exc, token=self.tokens[index], message=self._redact_error(exc, token=self.tokens[index])
                ) from None
        finally:
            semaphore.release()

    def call_pro_bar(self, **kwargs: Any) -> tuple[int, Any]:
        if not self.tokens:
            raise RuntimeError("TS_TOKEN_POOL 未初始化")
        index = self._pick_index()
        wait = self.cooldown_until[index] - time.time()
        if wait > 0:
            time.sleep(min(wait, self.cooldown_seconds))
        semaphore = self.sems[index]
        semaphore.acquire()
        output = io.StringIO()
        try:
            try:
                with redirect_stdout(output):
                    result = self._ts_module.pro_bar(api=self.pros[index], **kwargs)
                return index, result
            except Exception as exc:
                error = ProBarError(exc, output.getvalue())
                raise TokenCallError(
                    index, error, token=self.tokens[index], message=self._redact_error(error, token=self.tokens[index])
                ) from None
        finally:
            semaphore.release()


class ClientRuntime:
    """Stateful TuShare runtime whose settings are refreshed per call."""

    def __init__(
        self,
        settings_provider: Callable[[], ClientSettings],
        logger: Logger,
        *,
        client_factory: ClientFactory = create_tushare_client,
        redact_error: RedactError = redact_tushare_error,
        ts_module: Any = ts,
        pool_factory: PoolFactory | None = None,
    ) -> None:
        self._settings_provider = settings_provider
        self._logger = logger
        self._client_factory = client_factory
        self._redact_error = redact_error
        self._ts_module = ts_module
        self._pool_factory = pool_factory
        self._pool: TokenPool | None = None
        self._pool_key: tuple[Any, ...] | None = None

    @property
    def pool(self) -> TokenPool | None:
        return self._pool

    def reset(self) -> None:
        self._pool = None
        self._pool_key = None

    def ensure_pool(self, settings: ClientSettings | None = None) -> TokenPool:
        current = settings or self._settings_provider()
        tokens = tuple(current.tokens)
        if not tokens:
            raise RuntimeError(MISSING_TOKEN_MESSAGE)
        key = (tokens, int(current.per_token_concurrency), int(current.cooldown_seconds))
        if self._pool is None or self._pool_key != key:
            if self._pool_factory is not None:
                self._pool = self._pool_factory(
                    tokens, int(current.per_token_concurrency), int(current.cooldown_seconds)
                )
            else:
                self._pool = TokenPool(
                    tokens,
                    int(current.per_token_concurrency),
                    int(current.cooldown_seconds),
                    client_factory=self._client_factory,
                    redact_error=self._redact_error,
                    ts_module=self._ts_module,
                )
            self._pool_key = key
        return self._pool

    def _log_call(self, settings: ClientSettings, api_name: str, kwargs: dict[str, Any], attempt: int) -> None:
        if settings.log_calls:
            self._logger(
                f"[ts_call][pid={os.getpid()}][thread={current_thread().name}] "
                f"第{attempt}次调用 {api_name}: {format_ts_call_context(kwargs)}"
            )

    def call(self, fn: Any, **kwargs: Any) -> pd.DataFrame:
        settings = self._settings_provider()
        pool = self.ensure_pool(settings)
        last = pd.DataFrame()
        function_name = callable_name(fn)
        api_log_name = ts_api_name(fn, ts_module=self._ts_module)
        for attempt_index in range(4):
            try:
                self._log_call(settings, api_log_name, kwargs, attempt_index + 1)
                api_name = None
                if isinstance(fn, functools.partial):
                    if fn.keywords and "api_name" in fn.keywords:
                        api_name = fn.keywords["api_name"]
                    elif fn.args:
                        api_name = fn.args[0]

                if isinstance(fn, str):
                    _, frame = pool.call(fn, **kwargs)
                elif is_pro_bar_fn(fn, ts_module=self._ts_module):
                    if kwargs.get("retry_count") is None:
                        kwargs["retry_count"] = 1
                    _, frame = pool.call_pro_bar(**kwargs)
                elif api_name:
                    _, frame = pool.call_query(str(api_name), **kwargs)
                else:
                    method_name = getattr(fn, "__name__", None) or getattr(getattr(fn, "func", None), "__name__", None)
                    if method_name and method_name != "query" and hasattr(pool.pros[0], method_name):
                        _, frame = pool.call(method_name, **kwargs)
                    else:
                        frame = fn(**kwargs)
                if frame is None:
                    frame = pd.DataFrame()
                if not frame.empty or not settings.retry_empty_response:
                    return frame
                last = frame
            except TokenCallError as exc:
                if is_rate_limit_error(exc.original) and len(pool.tokens) > 1:
                    pool.mark_rate_limited(exc.token_index)
                last = pd.DataFrame()
                self._logger(f"[ts_call] {function_name} 调用异常：{exc}，退避 {0.5 * (2**attempt_index):.1f}s 后重试")
            except Exception as exc:
                last = pd.DataFrame()
                self._logger(f"[ts_call] {function_name} 调用异常：{exc}，退避 {0.5 * (2**attempt_index):.1f}s 后重试")
            time.sleep(0.5 * (2**attempt_index))
        return last

    def call_range(
        self, fn: Any, start_date: str, end_date: str, max_rows: int | None = None, **kwargs: Any
    ) -> pd.DataFrame:
        settings = self._settings_provider()
        cap = max(1, int(settings.max_rows if max_rows is None else max_rows))
        return self._call_range_safe(fn, start_date, end_date, int(settings.range_max_depth), cap, kwargs)

    def _call_range_safe(
        self, fn: Any, start_date: str, end_date: str, depth: int, max_rows: int, kwargs: dict[str, Any]
    ) -> pd.DataFrame:
        frame = self.call(fn, start_date=start_date, end_date=end_date, **kwargs)
        if frame is None or frame.empty or len(frame) < max_rows:
            return pd.DataFrame() if frame is None else frame
        if depth <= 0:
            self._logger(
                f"[ts_call_range] {callable_name(fn)} 返回 {len(frame)} 行 >= {max_rows}，"
                f"已达最大拆分深度：{start_date}~{end_date}"
            )
            return frame

        start = datetime.strptime(start_date, "%Y%m%d").date()
        end = datetime.strptime(end_date, "%Y%m%d").date()
        if start >= end:
            self._logger(
                f"[ts_call_range] {callable_name(fn)} 返回 {len(frame)} 行 >= {max_rows}，"
                f"且区间无法再拆分：{start_date}~{end_date}"
            )
            return frame
        if start.year != end.year:
            return merge_frames(
                [
                    self._call_range_safe(fn, part_start, part_end, depth - 1, max_rows, kwargs)
                    for part_start, part_end in split_date_range_by_year(start_date, end_date)
                ]
            )

        midpoint = start + (end - start) // 2
        left = self._call_range_safe(fn, start_date, midpoint.strftime("%Y%m%d"), depth - 1, max_rows, kwargs)
        right_start = (midpoint + timedelta(days=1)).strftime("%Y%m%d")
        right = self._call_range_safe(fn, right_start, end_date, depth - 1, max_rows, kwargs)
        return merge_frames([left, right])


@dataclass(frozen=True)
class ExtendedDataSpec:
    name: str
    api_name: str
    fields: str
    columns: tuple[str, ...]
    required: bool = False
    fail_on_empty: bool = True


def stock_extended_specs() -> list[ExtendedDataSpec]:
    basic_fields = (
        "trade_date,"
        "turnover_rate,turnover_rate_f,volume_ratio,"
        "pe,pe_ttm,pb,ps,ps_ttm,dv_ratio,dv_ttm,"
        "total_share,float_share,free_share,total_mv,circ_mv"
    )
    mf_fields = (
        "trade_date,"
        "buy_sm_vol,buy_sm_amount,sell_sm_vol,sell_sm_amount,"
        "buy_md_vol,buy_md_amount,sell_md_vol,sell_md_amount,"
        "buy_lg_vol,buy_lg_amount,sell_lg_vol,sell_lg_amount,"
        "buy_elg_vol,buy_elg_amount,sell_elg_vol,sell_elg_amount,"
        "net_mf_vol,net_mf_amount"
    )
    bak_fields = (
        "trade_date,"
        "pct_change,vol_ratio,turn_over,swing,"
        "selling,buying,"
        "industry,area,"
        "float_mv,avg_price,"
        "strength,activity,avg_turnover,attack,interval_3,interval_6"
    )
    return [
        ExtendedDataSpec(
            "daily_basic",
            "daily_basic",
            basic_fields,
            (
                "ts_code",
                "trade_date",
                "turnover_rate",
                "turnover_rate_f",
                "volume_ratio",
                "pe",
                "pe_ttm",
                "pb",
                "ps",
                "ps_ttm",
                "dv_ratio",
                "dv_ttm",
                "total_share",
                "float_share",
                "free_share",
                "total_mv",
                "circ_mv",
            ),
        ),
        ExtendedDataSpec(
            "moneyflow",
            "moneyflow",
            mf_fields,
            (
                "ts_code",
                "trade_date",
                "buy_sm_vol",
                "buy_sm_amount",
                "sell_sm_vol",
                "sell_sm_amount",
                "buy_md_vol",
                "buy_md_amount",
                "sell_md_vol",
                "sell_md_amount",
                "buy_lg_vol",
                "buy_lg_amount",
                "sell_lg_vol",
                "sell_lg_amount",
                "buy_elg_vol",
                "buy_elg_amount",
                "sell_elg_vol",
                "sell_elg_amount",
                "net_mf_vol",
                "net_mf_amount",
            ),
        ),
        ExtendedDataSpec("adj_factor", "adj_factor", "trade_date,adj_factor", ("ts_code", "trade_date", "adj_factor")),
        ExtendedDataSpec(
            "stk_limit",
            "stk_limit",
            "trade_date,up_limit,down_limit",
            ("ts_code", "trade_date", "up_limit", "down_limit"),
        ),
        ExtendedDataSpec(
            "suspend_d",
            "suspend_d",
            "trade_date,suspend_timing,suspend_type",
            ("ts_code", "trade_date", "suspend_timing", "suspend_type"),
            fail_on_empty=False,
        ),
        ExtendedDataSpec(
            "margin_detail",
            "margin_detail",
            "trade_date,rzye,rqye,rzmre,rqyl,rzche,rqchl,rqmcl,rzrqye",
            ("ts_code", "trade_date", "rzye", "rqye", "rzmre", "rqyl", "rzche", "rqchl", "rqmcl", "rzrqye"),
            fail_on_empty=False,
        ),
        ExtendedDataSpec(
            "bak_daily",
            "bak_daily",
            bak_fields,
            (
                "ts_code",
                "trade_date",
                "pct_change",
                "vol_ratio",
                "turn_over",
                "swing",
                "selling",
                "buying",
                "industry",
                "area",
                "float_mv",
                "avg_price",
                "strength",
                "activity",
                "avg_turnover",
                "attack",
                "interval_3",
                "interval_6",
            ),
            fail_on_empty=False,
        ),
    ]


__all__ = [
    "ClientRuntime",
    "ClientSettings",
    "ExtendedDataSpec",
    "MISSING_TOKEN_MESSAGE",
    "ProBarError",
    "TokenCallError",
    "TokenPool",
    "callable_name",
    "format_ts_call_context",
    "format_ts_fields",
    "is_pro_bar_fn",
    "is_rate_limit_error",
    "merge_frames",
    "parse_tokens",
    "split_date_range_by_year",
    "stock_extended_specs",
    "ts_api_name",
]
