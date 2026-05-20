from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Mapping

import pandas as pd

from backtest.engine_one_stock_signals import _apply_trade_func_and_state_machine
from backtest.engine_batch_support import resolve_backtest_stock_codes
from backtest.results import (
    PortfolioArtifacts,
    PortfolioRunResult,
    PortfolioStageResult,
    SignalArtifacts,
    SignalSelectionResult,
)
from backtest.signal.processor import run_signal_pipeline
from core.exceptions import ConfigurationError, DataSourceError
from core.price_data_errors import is_expected_missing_price_data_error
from core.schema import SIGNAL_NORMALIZED_ATTR, SIGNAL_SORTED_DATE_CODE_ATTR
from core.constants import SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW
from data import compute_trade_date_offset, get_trade_days_cached, read_ohlcv_from_mysql

from .runtime import RuntimeContext


@dataclass(frozen=True, slots=True)
class V2RootRuntimeResult:
    """Root-facing V2 runtime output before projection into PortfolioRunResult."""

    runtime_result: Any
    duration_sec: float
    selection_result: V2RootSelectionResult | None = None
    production_request: Any | None = None
    stage_timings_sec: Mapping[str, float] | None = None


@dataclass(frozen=True, slots=True)
class V2RootRuntimeRequestBundle:
    """Production runtime request plus root-only artifacts needed for projection."""

    request: Any
    selection_result: V2RootSelectionResult
    stage_timings_sec: Mapping[str, float] | None = None


@dataclass(frozen=True, slots=True)
class V2PriceFrameLoadResult:
    """Root production IO load result for the V2 request mapper."""

    frames: dict[str, pd.DataFrame]
    requested_universe: tuple[str, ...]
    loaded_universe: tuple[str, ...]
    skipped: tuple[dict[str, str], ...] = ()
    read_start_date: str = ""
    read_end_date: str = ""

    @property
    def requested_count(self) -> int:
        return len(self.requested_universe)

    @property
    def loaded_count(self) -> int:
        return len(self.loaded_universe)

    @property
    def skipped_count(self) -> int:
        return len(self.skipped)

    def diagnostics(self) -> dict[str, object]:
        return {
            "v2_price_frame_requested_count": self.requested_count,
            "v2_price_frame_loaded_count": self.loaded_count,
            "v2_price_frame_skipped_count": self.skipped_count,
            "v2_price_frame_read_start_date": self.read_start_date,
            "v2_price_frame_read_end_date": self.read_end_date,
            "v2_price_frame_skipped": [dict(item) for item in self.skipped[:10]],
        }


@dataclass(frozen=True, slots=True)
class V2RootSelectionResult:
    """Root-side V1-compatible selection artifacts used to constrain V2 intents."""

    signal_frames: dict[str, pd.DataFrame]
    price_frames: dict[str, pd.DataFrame]
    selected_entry_keys: frozenset[tuple[str, str]]
    signal_result: SignalSelectionResult
    diagnostics: dict[str, object]
    stage_timings_sec: Mapping[str, float] | None = None
    signal_frame_build_diagnostics: Mapping[str, object] | None = None


@dataclass(frozen=True, slots=True)
class V2RootSignalFrameBuildResult:
    """Root-side processed signal frames plus build diagnostics."""

    frames: dict[str, pd.DataFrame]
    diagnostics: dict[str, object]


@dataclass(slots=True)
class RootLegacySelectionIntentAdapter:
    """Filter V2 legacy intents by root V1 TopN/precheck selection keys."""

    base_strategy: Any
    selected_entry_keys: frozenset[tuple[str, str]]

    @property
    def shift_t1_sell(self) -> bool:
        return bool(getattr(self.base_strategy, "shift_t1_sell", False))

    def generate_intents(self, *, run_spec: object, market_data: object) -> tuple[object, ...]:
        raw_intents = tuple(self.base_strategy.generate_intents(run_spec=run_spec, market_data=market_data))
        selected: list[object] = []
        active_symbols: set[str] = set()

        for intent in raw_intents:
            side = str(getattr(getattr(intent, "side", None), "value", getattr(intent, "side", "")) or "")
            symbol = _normalize_symbol_key(getattr(intent, "symbol", ""))
            if not symbol:
                continue

            if side == "long":
                key = (_normalize_key_date(getattr(intent, "trade_date", "")), symbol)
                if key not in self.selected_entry_keys:
                    continue
                selected.append(intent)
                active_symbols.add(symbol)
                continue

            if side == "exit_long" and symbol in active_symbols:
                selected.append(intent)
                active_symbols.remove(symbol)

        return tuple(selected)


@dataclass(frozen=True, slots=True)
class RootSelectionFrameProvider:
    """Provide root-processed signal frames to Engine V2 without re-running strategy code."""

    frames: Mapping[str, pd.DataFrame]

    def __call__(
        self,
        *,
        symbol: str,
        run_spec: object,
        market_data: object,
    ) -> pd.DataFrame:
        del run_spec, market_data
        frame = self.frames.get(symbol)
        if not isinstance(frame, pd.DataFrame):
            return pd.DataFrame(columns=["trade_date", "stock_code", "direction", "score"])
        return frame.copy()


@dataclass(frozen=True, slots=True)
class RootProcessedSignalStrategy:
    """Identity strategy for already-processed root signal frames."""

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        return df


def run_v2_session(
    ctx: RuntimeContext,
    strategy: object,
    *,
    spec: object,
    execution_policy: object,
    risk_cfg: object,
) -> PortfolioRunResult:
    """Run Engine V2 through the root session selector opt-in path."""
    del risk_cfg

    started_at = time.perf_counter()
    request_bundle = build_v2_runtime_request_bundle(
        ctx,
        strategy,
        spec=spec,
        execution_policy=execution_policy,
    )
    runtime_started = time.perf_counter()
    runtime = _load_engine_v2_runtime(ctx.cfg.paths.repo_root)
    runtime_result = runtime.run_production_runtime(request_bundle.request)
    runtime_duration = time.perf_counter() - runtime_started
    total_duration = time.perf_counter() - started_at
    stage_timings = dict(request_bundle.stage_timings_sec or {})
    stage_timings["v2_production_runtime_sec"] = runtime_duration
    stage_timings["v2_root_total_sec"] = total_duration
    return project_v2_runtime_result(
        V2RootRuntimeResult(
            runtime_result=runtime_result,
            duration_sec=total_duration,
            selection_result=request_bundle.selection_result,
            production_request=request_bundle.request,
            stage_timings_sec=stage_timings,
        )
    )


def build_v2_runtime_request(
    ctx: RuntimeContext,
    strategy: object,
    *,
    spec: object,
    execution_policy: object,
):
    """Map root runtime inputs to Engine V2 ProductionRuntimeRequest."""
    return build_v2_runtime_request_bundle(
        ctx,
        strategy,
        spec=spec,
        execution_policy=execution_policy,
    ).request


def build_v2_runtime_request_bundle(
    ctx: RuntimeContext,
    strategy: object,
    *,
    spec: object,
    execution_policy: object,
) -> V2RootRuntimeRequestBundle:
    """Map root runtime inputs to V2 request plus root selection artifacts."""
    timings: dict[str, float] = {}
    stage_started = time.perf_counter()
    _require_next_open_policy(execution_policy)
    runtime = _load_engine_v2_runtime(ctx.cfg.paths.repo_root)
    runner_mode = resolve_v2_runner_mode(ctx.cfg, runtime=runtime)
    _record_stage_timing(timings, "v2_runtime_setup_sec", stage_started)

    stage_started = time.perf_counter()
    requested_universe = resolve_v2_universe(ctx.cfg)
    _record_stage_timing(timings, "v2_resolve_universe_sec", stage_started)
    stage_started = time.perf_counter()
    price_frame_result = load_v2_price_frame_result(ctx.cfg, requested_universe)
    price_frames = price_frame_result.frames
    universe = price_frame_result.loaded_universe
    _record_stage_timing(timings, "v2_load_price_frames_sec", stage_started)
    stage_started = time.perf_counter()
    trade_dates = resolve_v2_trade_dates(ctx.cfg, price_frames)
    _record_stage_timing(timings, "v2_resolve_trade_dates_sec", stage_started)
    io_diagnostics = price_frame_result.diagnostics()
    stage_started = time.perf_counter()
    run_spec = runtime.RunSpec(
        start_date=_normalize_date(ctx.cfg.backtest.start_time),
        end_date=_normalize_date(ctx.cfg.backtest.end_time),
        universe=universe,
        benchmark=str(getattr(ctx.cfg.backtest, "benchmark_code", "") or "") or None,
        frequency=runtime.Frequency.DAILY,
        execution_timing=runtime.ExecutionTiming.NEXT_OPEN,
        initial_cash=float(ctx.cfg.portfolio.initial_capital),
    )
    _record_stage_timing(timings, "v2_build_run_spec_sec", stage_started)

    stage_started = time.perf_counter()
    rule_template = runtime.build_cn_a_share_cash_v1_template()
    compiled_rules = runtime.compile_rule_profile(
        _overlay_rule_template_from_root_config(rule_template, ctx.cfg),
        runtime_mode="long_only",
    )
    _record_stage_timing(timings, "v2_compile_rule_profile_sec", stage_started)
    stage_started = time.perf_counter()
    io_bundle = runtime.load_production_io_bundle(
        runtime.ProductionIOSourceConfig(
            price_frames=price_frames,
            trade_dates=trade_dates,
            universe_metadata={
                "source": "root_project_v2_request_mapper",
                "root_run_id": ctx.run_id,
                **io_diagnostics,
            },
            metadata={
                "root_project": True,
                "root_run_id": ctx.run_id,
                "root_engine": "v2",
                **io_diagnostics,
            },
        )
    )
    _record_stage_timing(timings, "v2_load_io_bundle_sec", stage_started)
    stage_started = time.perf_counter()
    selection_result = build_v2_root_selection_result(
        ctx,
        strategy,
        spec=spec,
        execution_policy=execution_policy,
        price_frames=price_frames,
        trade_dates=trade_dates,
        universe=universe,
    )
    timings.update(dict(selection_result.stage_timings_sec or {}))
    _record_stage_timing(timings, "v2_build_root_selection_sec", stage_started)
    stage_started = time.perf_counter()
    base_strategy = runtime.LegacySignalAdapter(
        legacy_strategy=RootProcessedSignalStrategy(),
        frame_provider=RootSelectionFrameProvider(selection_result.signal_frames),
        shift_t1_sell=bool(getattr(execution_policy, "shift_t1_sell", False)),
    )
    strategy_adapter = RootLegacySelectionIntentAdapter(
        base_strategy=base_strategy,
        selected_entry_keys=selection_result.selected_entry_keys,
    )
    request = runtime.ProductionRuntimeRequest(
        run_spec=run_spec,
        strategy=strategy_adapter,
        io_bundle=io_bundle,
        runner_mode=runner_mode,
        portfolio_policy=runtime.TopNEqualWeightPortfolioPolicy(
            top_n=int(getattr(spec, "top_n", 1)),
            lot_size=int(ctx.cfg.portfolio.lot_size),
            commission_rate=_enabled_commission_rate(ctx.cfg),
            stamp_duty_rate=_enabled_stamp_duty_rate(ctx.cfg),
            slippage_bps=_enabled_slippage_bps(ctx.cfg),
        ),
        compiled_rules=compiled_rules,
        analytics_policy=runtime.DefaultAnalyticsPolicy(
            extra_metadata={
                "root_project": True,
                "root_run_id": ctx.run_id,
                "root_engine": "v2",
                "root_v2_runner_mode": runner_mode,
                "root_strategy_module": str(getattr(ctx.cfg.strategy, "module", "")),
            }
        ),
        approval=runtime.ProductionRuntimeApproval(
            implementation_approved=True,
            default_entrypoint_cutover_approved=True,
            approved_by="root_session_engine_selector",
            notes="Root run.engine=v2 default path; run.engine=v1 remains the explicit rollback path.",
        ),
        metadata={
            "root_project": True,
            "root_run_id": ctx.run_id,
            "root_engine": "v2",
            "root_v2_runner_mode": runner_mode,
            "root_strategy_module": str(getattr(ctx.cfg.strategy, "module", "")),
            **selection_result.diagnostics,
            **io_diagnostics,
        },
    )
    _record_stage_timing(timings, "v2_build_production_request_sec", stage_started)
    return V2RootRuntimeRequestBundle(
        request=request,
        selection_result=selection_result,
        stage_timings_sec=timings,
    )


def resolve_v2_runner_mode(cfg: object, *, runtime: object | None = None) -> str:
    """Resolve the root opt-in V2 production runner mode."""
    raw = getattr(getattr(cfg, "run", None), "v2_runner_mode", "batch")
    runner_mode = str(raw or "batch").strip().lower() or "batch"
    allowed = tuple(getattr(runtime, "PRODUCTION_RUNNER_MODES", ("batch", "interleaved")))
    if runner_mode not in allowed:
        allowed_text = ", ".join(str(item) for item in allowed)
        raise ConfigurationError(f"run.v2_runner_mode must be one of: {allowed_text}.")
    return runner_mode


def _record_stage_timing(timings: dict[str, float], name: str, started_at: float) -> None:
    timings[str(name)] = float(time.perf_counter() - started_at)


def resolve_v2_universe(cfg: object) -> tuple[str, ...]:
    """Resolve the root stock universe for V2 without entering the V1 batch pipeline."""
    local_codes = _resolve_local_price_universe()
    if local_codes:
        return local_codes

    codes = tuple(
        sorted(
            {str(code).strip() for code in resolve_backtest_stock_codes(cfg=cfg) if str(code).strip()},
            key=str.casefold,
        )
    )
    if codes:
        return codes

    fallback = str(getattr(cfg.backtest, "default_stock_code", "") or "").strip()
    if fallback:
        return (fallback,)
    raise DataSourceError("V2 request mapper could not resolve a non-empty universe.")


def load_v2_price_frame_result(cfg: object, universe: tuple[str, ...]) -> V2PriceFrameLoadResult:
    frames: dict[str, pd.DataFrame] = {}
    skipped: list[dict[str, str]] = []
    price_cfg = _with_required_v2_ohlcv_fields(cfg)
    read_start_date, read_end_date = _resolve_v2_price_read_window(cfg)
    for symbol in sorted(universe, key=str.casefold):
        try:
            frame = read_ohlcv_from_mysql(
                symbol,
                start_date=read_start_date,
                end_date=read_end_date,
                cfg=price_cfg,
            )
        except Exception as exc:
            if not is_expected_missing_price_data_error(exc):
                raise
            skipped.append(
                {
                    "symbol": str(symbol),
                    "reason": "missing_price",
                    "error": str(exc),
                }
            )
            continue
        prepared = prepare_v2_price_frame(symbol=symbol, frame=frame)
        if prepared.empty:
            skipped.append(
                {
                    "symbol": str(symbol),
                    "reason": "empty_price_frame",
                    "error": "",
                }
            )
            continue
        frames[symbol] = prepared
    if frames:
        loaded_universe = tuple(sorted(frames.keys(), key=str.casefold))
        return V2PriceFrameLoadResult(
            frames=frames,
            requested_universe=tuple(sorted(universe, key=str.casefold)),
            loaded_universe=loaded_universe,
            skipped=tuple(skipped),
            read_start_date=read_start_date,
            read_end_date=read_end_date,
        )
    raise DataSourceError("V2 request mapper loaded no non-empty price frames.")


def load_v2_price_frames(cfg: object, universe: tuple[str, ...]) -> dict[str, pd.DataFrame]:
    return load_v2_price_frame_result(cfg, universe).frames


def build_v2_root_selection_result(
    ctx: RuntimeContext,
    strategy: object,
    *,
    spec: object,
    execution_policy: object,
    price_frames: Mapping[str, pd.DataFrame],
    trade_dates: tuple[str, ...],
    universe: tuple[str, ...],
) -> V2RootSelectionResult:
    timings: dict[str, float] = {}
    stage_started = time.perf_counter()
    signal_frame_result = build_v2_root_signal_frame_result(
        ctx,
        strategy,
        spec=spec,
        execution_policy=execution_policy,
        price_frames=price_frames,
        universe=universe,
    )
    signal_frames = signal_frame_result.frames
    _record_stage_timing(timings, "v2_build_root_signal_frames_sec", stage_started)
    stage_started = time.perf_counter()
    selection_cfg = _cfg_with_fast_pipeline(ctx.cfg)
    signal_result = run_signal_pipeline(
        signal_frames=signal_frames,
        price_frames=signal_frames,
        return_data=True,
        start_time=ctx.cfg.backtest.start_time,
        end_time=ctx.cfg.backtest.end_time,
        trade_func=getattr(strategy, "trade_function", None),
        allowed_stock_codes=set(universe),
        cfg=selection_cfg,
        spec=spec,
        strategy=strategy,
        logger=ctx.logger,
    )
    _record_stage_timing(timings, "v2_run_root_signal_pipeline_sec", stage_started)
    stage_started = time.perf_counter()
    topn_df = signal_result.topn_df if isinstance(signal_result.topn_df, pd.DataFrame) else pd.DataFrame()
    selected_entry_keys = frozenset(_entry_key_records(topn_df))
    diagnostics = {
        "v2_root_selection_signal_frame_count": len(signal_frames),
        "v2_root_selection_topn_rows": int(len(topn_df)),
        "v2_root_selection_candidate_rows": int(
            len(signal_result.candidate_df) if isinstance(signal_result.candidate_df, pd.DataFrame) else 0
        ),
        "v2_root_selection_selected_entry_count": len(selected_entry_keys),
    }
    if not selected_entry_keys:
        diagnostics["v2_root_selection_empty"] = True
    diagnostics.update(signal_frame_result.diagnostics)
    _record_stage_timing(timings, "v2_finalize_root_selection_sec", stage_started)
    diagnostics["v2_root_stage_timings_sec"] = dict(sorted(timings.items(), key=lambda item: item[0]))
    return V2RootSelectionResult(
        signal_frames=signal_frames,
        price_frames=dict(price_frames),
        selected_entry_keys=selected_entry_keys,
        signal_result=signal_result,
        diagnostics=diagnostics,
        stage_timings_sec=timings,
        signal_frame_build_diagnostics=signal_frame_result.diagnostics,
    )


def build_v2_root_signal_frames(
    ctx: RuntimeContext,
    strategy: object,
    *,
    spec: object,
    execution_policy: object,
    price_frames: Mapping[str, pd.DataFrame],
    universe: tuple[str, ...],
) -> dict[str, pd.DataFrame]:
    return build_v2_root_signal_frame_result(
        ctx,
        strategy,
        spec=spec,
        execution_policy=execution_policy,
        price_frames=price_frames,
        universe=universe,
    ).frames


def build_v2_root_signal_frame_result(
    ctx: RuntimeContext,
    strategy: object,
    *,
    spec: object,
    execution_policy: object,
    price_frames: Mapping[str, pd.DataFrame],
    universe: tuple[str, ...],
) -> V2RootSignalFrameBuildResult:
    trade_func = getattr(strategy, "trade_function", None)
    if not callable(trade_func):
        raise ConfigurationError("V2 root selection adapter requires strategy.trade_function.")

    signal_frames: dict[str, pd.DataFrame] = {}
    start_eval = pd.to_datetime(ctx.cfg.backtest.start_time, format="%Y%m%d", errors="raise").normalize()
    end_eval = pd.to_datetime(ctx.cfg.backtest.end_time, format="%Y%m%d", errors="raise").normalize()
    offset_days = int(getattr(ctx.cfg.backtest, "offset_days", 0) or 0)
    symbols = tuple(sorted(universe, key=str.casefold))

    def _build_one(symbol: str) -> tuple[str, pd.DataFrame | None]:
        frame = price_frames.get(symbol)
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            return symbol, None
        processed, _, _, _, skip_reason = _apply_trade_func_and_state_machine(
            frame.copy(),
            trade_func=trade_func,
            execution_policy=execution_policy,
            spec=spec,
            cfg=ctx.cfg,
            stock_code=symbol,
            offset_days=offset_days,
            start_eval=start_eval,
            end_eval=end_eval,
            aggregate_t1_stats=False,
        )
        if skip_reason or not isinstance(processed, pd.DataFrame) or processed.empty:
            return symbol, None
        signal_frame = _drop_raw_signal_columns(processed)
        signal_frame.attrs[SIGNAL_NORMALIZED_ATTR] = True
        signal_frame.attrs[SIGNAL_SORTED_DATE_CODE_ATTR] = True
        return symbol, signal_frame

    n_jobs = _resolve_v2_root_signal_frame_n_jobs(ctx.cfg, len(symbols))
    for symbol, signal_frame in _iter_v2_root_signal_frame_results(
        symbols=symbols,
        build_one=_build_one,
        n_jobs=n_jobs,
        batch_size=getattr(getattr(ctx.cfg, "joblib", None), "batch_size", "auto"),
    ):
        if isinstance(signal_frame, pd.DataFrame) and not signal_frame.empty:
            signal_frames[symbol] = signal_frame
    diagnostics = {
        "v2_root_signal_frame_build_backend": "serial" if n_jobs <= 1 else "threading",
        "v2_root_signal_frame_build_n_jobs": int(n_jobs),
        "v2_root_signal_frame_input_count": len(symbols),
        **_v2_root_signal_frame_build_diagnostics(signal_frames),
    }
    return V2RootSignalFrameBuildResult(frames=signal_frames, diagnostics=diagnostics)


def _resolve_v2_root_signal_frame_n_jobs(cfg: object, symbol_count: int) -> int:
    if symbol_count <= 1:
        return 1
    raw_override = os.environ.get("V2_ROOT_SIGNAL_FRAME_N_JOBS")
    if raw_override is not None and raw_override.strip():
        try:
            return max(1, min(int(raw_override), int(symbol_count)))
        except Exception:
            return 1
    configured = int(getattr(getattr(cfg, "joblib", None), "n_jobs", 1) or 1)
    return max(1, min(configured, int(symbol_count)))


def _iter_v2_root_signal_frame_results(
    *,
    symbols: tuple[str, ...],
    build_one,
    n_jobs: int,
    batch_size: object,
):
    if n_jobs <= 1 or len(symbols) <= 1:
        for symbol in symbols:
            yield build_one(symbol)
        return
    from joblib import Parallel, delayed

    yield from Parallel(
        n_jobs=int(n_jobs),
        backend="threading",
        batch_size=batch_size,
        pre_dispatch="2*n_jobs",
        return_as="generator",
    )(delayed(build_one)(symbol) for symbol in symbols)


def _v2_root_signal_frame_build_diagnostics(signal_frames: Mapping[str, pd.DataFrame]) -> dict[str, object]:
    return {
        "v2_root_signal_frame_non_empty_count": len(signal_frames),
        "v2_root_signal_frame_rows": int(sum(len(frame) for frame in signal_frames.values())),
    }


def _drop_raw_signal_columns(frame: pd.DataFrame) -> pd.DataFrame:
    raw_cols = [col for col in (SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW) if col in frame.columns]
    if not raw_cols:
        return frame.copy()
    return frame.drop(columns=raw_cols).copy()


def _resolve_v2_price_read_window(cfg: object) -> tuple[str, str]:
    start_time = str(cfg.backtest.start_time)
    end_time = _resolve_v2_runtime_calendar_end(cfg)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    if offset_days <= 0:
        return start_time, end_time
    try:
        return compute_trade_date_offset(
            start_time,
            end_time,
            offset_days,
            cfg=cfg,
            exchange=getattr(cfg.tushare, "exchange", "SSE"),
            cal_start=getattr(cfg.tushare, "trade_cal_start", ""),
            cal_end=getattr(cfg.tushare, "trade_cal_end", ""),
            allow_clamp=True,
            stock_code="ALL",
            offset_clamp_log=False,
        )
    except Exception as exc:
        raise ConfigurationError(f"V2 request mapper failed to resolve warmup read window: {exc}") from exc


def _resolve_v2_runtime_calendar_end(cfg: object) -> str:
    end_time = str(cfg.backtest.end_time)
    extension_days = _required_v2_calendar_extension_days(cfg)
    if extension_days <= 0:
        return end_time
    try:
        _, extended_end = compute_trade_date_offset(
            end_time,
            end_time,
            extension_days,
            cfg=cfg,
            exchange=getattr(cfg.tushare, "exchange", "SSE"),
            cal_start=getattr(cfg.tushare, "trade_cal_start", ""),
            cal_end=getattr(cfg.tushare, "trade_cal_end", ""),
            allow_clamp=True,
            stock_code="ALL",
            offset_clamp_log=False,
        )
    except Exception as exc:
        raise ConfigurationError(f"V2 request mapper failed to resolve execution calendar end: {exc}") from exc
    return str(extended_end)


def _required_v2_calendar_extension_days(cfg: object) -> int:
    settlement_lag = int(getattr(getattr(cfg, "portfolio", None), "sell_cash_settlement_lag", 1) or 0)
    return max(1, settlement_lag)


def _with_required_v2_ohlcv_fields(cfg: object) -> object:
    from dataclasses import replace

    required_fields = ("volume",)
    current = tuple(getattr(getattr(cfg, "mysql", None), "daily_fields", ()) or ())
    merged = tuple(dict.fromkeys((*current, *required_fields)))
    if merged == current:
        return cfg
    return replace(cfg, mysql=replace(cfg.mysql, daily_fields=merged))


def prepare_v2_price_frame(*, symbol: str, frame: pd.DataFrame) -> pd.DataFrame:
    required = {"trade_date", "open", "close", "volume"}
    missing = sorted(required - set(frame.columns), key=str.casefold)
    if missing:
        raise DataSourceError(f"V2 price frame for {symbol} missing columns: {missing}")

    prepared = frame.copy()
    prepared["trade_date"] = pd.to_datetime(prepared["trade_date"], errors="raise")
    prepared = prepared.sort_values(["trade_date"], kind="mergesort").reset_index(drop=True)
    if "stock_code" not in prepared.columns:
        prepared["stock_code"] = symbol
    else:
        codes = prepared["stock_code"].fillna("").astype(str).str.strip()
        prepared["stock_code"] = codes.mask(codes.eq(""), symbol)

    prepared["ask_price"] = pd.to_numeric(
        prepared["ask_price"] if "ask_price" in prepared.columns else prepared["open"],
        errors="raise",
    )
    prepared["bid_price"] = pd.to_numeric(
        prepared["bid_price"] if "bid_price" in prepared.columns else prepared["open"],
        errors="raise",
    )
    prepared["ask_volume"] = pd.to_numeric(
        prepared["ask_volume"] if "ask_volume" in prepared.columns else prepared["volume"],
        errors="raise",
    )
    prepared["bid_volume"] = pd.to_numeric(
        prepared["bid_volume"] if "bid_volume" in prepared.columns else prepared["volume"],
        errors="raise",
    )
    for flag_col in ("is_suspended", "is_limit_up", "is_limit_down"):
        if flag_col not in prepared.columns:
            prepared[flag_col] = False
    return prepared


def resolve_v2_trade_dates(cfg: object, price_frames: Mapping[str, pd.DataFrame]) -> tuple[str, ...]:
    try:
        days = get_trade_days_cached(
            str(cfg.backtest.start_time),
            _resolve_v2_runtime_calendar_end(cfg),
            cfg=cfg,
        )
        trade_dates = tuple(pd.Timestamp(day).strftime("%Y-%m-%d") for day in days)
    except Exception:
        trade_dates = ()
    if trade_dates:
        return trade_dates
    return _trade_dates_from_price_frames(price_frames)


def project_v2_runtime_result(v2_result: V2RootRuntimeResult) -> PortfolioRunResult:
    runtime_result = v2_result.runtime_result
    run_result = runtime_result.run_result
    selection_result = v2_result.selection_result
    compiled_rules = getattr(v2_result.production_request, "compiled_rules", None)
    stage_timings = dict(v2_result.stage_timings_sec or {})
    intents = tuple(getattr(run_result, "intents", ()) or ())
    metadata = dict(getattr(run_result.request, "metadata", {}) or {})
    net_value_df = _ledger_to_net_value_df(run_result.ledger, initial_cash=run_result.request.run_spec.initial_cash)
    intents_df = _intents_to_frame(intents)
    orders_df = _orders_to_frame(run_result.orders, fills=run_result.fills, rejections=run_result.rejections)
    fills_df = _fills_to_frame(run_result.fills)
    rejections_df = _rejections_to_frame(run_result.rejections)
    daily_state_df = _daily_state_to_frame(
        ledger=run_result.ledger,
        fills=run_result.fills,
        initial_cash=run_result.request.run_spec.initial_cash,
    )
    stage = PortfolioStageResult(
        merged_df=net_value_df,
        portfolio_intents_df=intents_df,
        portfolio_orders_df=orders_df,
        portfolio_fills_df=fills_df,
        portfolio_rejections_df=rejections_df,
        portfolio_daily_state_df=daily_state_df,
        diagnostics={
            "engine": "v2",
            "run_id": run_result.run_id,
            "intent_count": len(intents),
            "intent_head": _intents_to_head(intents),
            "intent_side_counts": _intent_side_counts(intents),
            "order_count": len(run_result.orders),
            "fill_count": len(run_result.fills),
            "rejection_count": len(run_result.rejections),
            "rejection_reason_counts": _rejection_reason_counts(run_result.rejections),
            "daily_state_summary": _daily_state_summary(daily_state_df),
            "daily_state_head": _daily_state_head(daily_state_df),
            **_compiled_rule_profile_diagnostics(compiled_rules),
            **(selection_result.diagnostics if selection_result is not None else {}),
            "v2_root_stage_timings_sec": dict(sorted(stage_timings.items(), key=lambda item: item[0])),
            "observability": runtime_result.observability.to_manifest(),
            **{
                key: value
                for key, value in metadata.items()
                if str(key).startswith("v2_price_frame_")
                or str(key).startswith("interleaved_prefix_evaluation_")
                or key in {"production_runner_mode", "root_v2_runner_mode"}
            },
        },
    )
    result = PortfolioRunResult.from_data(
        mode="curve",
        data=net_value_df,
        artifacts=PortfolioArtifacts(
            merged_df=net_value_df,
            signals=SignalArtifacts.from_pipeline_result(
                selection_result.signal_result if selection_result is not None else None
            ),
            stage=stage,
        ),
        signal_stock_count=len(run_result.request.run_spec.universe),
        duration_sec=v2_result.duration_sec,
    )
    return replace(result, stage_timings_sec=dict(sorted(stage_timings.items(), key=lambda item: item[0])))


def _compiled_rule_profile_diagnostics(compiled_rules: object) -> dict[str, object]:
    broker_profile = getattr(compiled_rules, "broker_rule_profile", None)
    template_metadata = getattr(compiled_rules, "template_metadata", None)
    validation_summary = getattr(compiled_rules, "validation_summary", {}) or {}
    return {
        "rule_profile_template_id": str(getattr(template_metadata, "template_id", "") or ""),
        "rule_profile_template_version": int(getattr(template_metadata, "template_version", 0) or 0),
        "rule_profile_runtime_mode": str(
            validation_summary.get("runtime_mode", "") if isinstance(validation_summary, dict) else ""
        ),
        "rule_volume_limit_enabled": bool(getattr(broker_profile, "volume_limit_enabled", True)),
        "rule_max_volume_fraction": float(getattr(broker_profile, "max_volume_fraction", 1.0)),
        "rule_lot_size": int(getattr(broker_profile, "lot_size", 1)),
        "rule_slippage_bps": float(getattr(broker_profile, "slippage_bps", 0.0)),
        "rule_commission_rate": float(getattr(broker_profile, "commission_rate", 0.0)),
        "rule_stamp_duty_rate": float(getattr(broker_profile, "stamp_duty_rate", 0.0)),
    }


def _ensure_engine_v2_importable(repo_root: Path) -> None:
    src_path = Path(repo_root).resolve() / "projects" / "engine_v2" / "src"
    if not src_path.is_dir():
        raise ConfigurationError(f"Engine V2 source path does not exist: {src_path}")
    src_text = str(src_path)
    if not any(Path(path).resolve() == src_path for path in sys.path if path):
        sys.path.insert(0, src_text)


def _load_engine_v2_runtime(repo_root: Path):
    _ensure_engine_v2_importable(repo_root)
    from engine_v2.adapters.production.io import ProductionIOSourceConfig, load_production_io_bundle
    from engine_v2.adapters.production.runtime import PRODUCTION_RUNNER_MODES
    from engine_v2.adapters.production.runtime import ProductionRuntimeApproval, ProductionRuntimeRequest
    from engine_v2.adapters.production.runtime import run_production_runtime
    from engine_v2.analytics import DefaultAnalyticsPolicy
    from engine_v2.api.models import RunSpec
    from engine_v2.domain.enums import ExecutionTiming, Frequency
    from engine_v2.portfolio import TopNEqualWeightPortfolioPolicy
    from engine_v2.rules import build_cn_a_share_cash_v1_template, compile_rule_profile
    from engine_v2.strategy import LegacySignalAdapter

    return _EngineV2Runtime(
        DefaultAnalyticsPolicy=DefaultAnalyticsPolicy,
        ExecutionTiming=ExecutionTiming,
        Frequency=Frequency,
        LegacySignalAdapter=LegacySignalAdapter,
        PRODUCTION_RUNNER_MODES=PRODUCTION_RUNNER_MODES,
        ProductionIOSourceConfig=ProductionIOSourceConfig,
        ProductionRuntimeApproval=ProductionRuntimeApproval,
        ProductionRuntimeRequest=ProductionRuntimeRequest,
        RunSpec=RunSpec,
        TopNEqualWeightPortfolioPolicy=TopNEqualWeightPortfolioPolicy,
        build_cn_a_share_cash_v1_template=build_cn_a_share_cash_v1_template,
        compile_rule_profile=compile_rule_profile,
        load_production_io_bundle=load_production_io_bundle,
        run_production_runtime=run_production_runtime,
    )


@dataclass(frozen=True, slots=True)
class _EngineV2Runtime:
    DefaultAnalyticsPolicy: Any
    ExecutionTiming: Any
    Frequency: Any
    LegacySignalAdapter: Any
    PRODUCTION_RUNNER_MODES: Any
    ProductionIOSourceConfig: Any
    ProductionRuntimeApproval: Any
    ProductionRuntimeRequest: Any
    RunSpec: Any
    TopNEqualWeightPortfolioPolicy: Any
    build_cn_a_share_cash_v1_template: Any
    compile_rule_profile: Any
    load_production_io_bundle: Any
    run_production_runtime: Any


def _overlay_rule_template_from_root_config(rule_template: object, cfg: object) -> object:
    from dataclasses import replace

    return replace(
        rule_template,
        execution={
            **dict(rule_template.execution),
            "lot_size": int(cfg.portfolio.lot_size),
            "slippage_bps": _enabled_slippage_bps(cfg),
            "volume_limit_enabled": bool(getattr(cfg.trade_constraints, "enable_volume_limit", True)),
            "max_volume_fraction": float(getattr(cfg.trade_constraints, "max_participation_rate", 1.0) or 1.0),
        },
        fees_taxes={
            **dict(rule_template.fees_taxes),
            "commission_rate": _enabled_commission_rate(cfg),
            "stamp_duty_rate": _enabled_stamp_duty_rate(cfg),
        },
    )


def _resolve_local_price_universe() -> tuple[str, ...]:
    local_dir_raw = os.environ.get("LOCAL_DATA_DIR") or os.environ.get("SAMPLE_DATA_DIR")
    if not local_dir_raw:
        return ()

    local_dir = Path(local_dir_raw).resolve()
    candidates = [local_dir / "prices", local_dir]
    codes: set[str] = set()
    for directory in candidates:
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.csv"), key=lambda item: item.name.casefold()):
            if path.name.casefold() in {"stock_basic.csv", "trade_calendar.csv"}:
                continue
            codes.add(path.stem.replace("_", "."))
    return tuple(sorted(codes, key=str.casefold))


def _trade_dates_from_price_frames(price_frames: Mapping[str, pd.DataFrame]) -> tuple[str, ...]:
    dates: set[str] = set()
    for _, frame in sorted(price_frames.items(), key=lambda item: str(item[0]).casefold()):
        if "trade_date" not in frame.columns:
            continue
        trade_dates = pd.to_datetime(frame["trade_date"], errors="raise")
        dates.update(pd.Timestamp(value).strftime("%Y-%m-%d") for value in trade_dates)
    if not dates:
        raise DataSourceError("V2 request mapper could not resolve non-empty trade dates.")
    return tuple(sorted(dates, key=str.casefold))


def _ledger_to_net_value_df(ledger: tuple[object, ...], *, initial_cash: float) -> pd.DataFrame:
    if not ledger:
        return pd.DataFrame(columns=["trade_date", "sum_net_value"])

    rows = [
        {
            "trade_date": pd.Timestamp(snapshot.trade_date),
            "cash": float(snapshot.cash),
            "market_value_long": float(snapshot.market_value_long),
            "market_value_short": float(snapshot.market_value_short),
            "gross_exposure": float(snapshot.gross_exposure),
            "net_exposure": float(snapshot.net_exposure),
            "realized_pnl": float(snapshot.realized_pnl),
            "unrealized_pnl": float(snapshot.unrealized_pnl),
            "equity": float(snapshot.equity),
            "sum_net_value": float(snapshot.equity) / float(initial_cash),
            "position_value": float(snapshot.market_value_long) + float(snapshot.market_value_short),
            "utilization_rate": (
                float(snapshot.gross_exposure) / float(snapshot.equity)
                if abs(float(snapshot.equity)) > 1e-12
                else 0.0
            ),
        }
        for snapshot in ledger
    ]
    return pd.DataFrame(rows).sort_values("trade_date", kind="mergesort").reset_index(drop=True)


def _daily_state_to_frame(*, ledger: tuple[object, ...], fills: tuple[object, ...], initial_cash: float) -> pd.DataFrame:
    columns = [
        "trade_date",
        "active_position_count",
        "active_symbols",
        "settled_cash",
        "available_cash",
        "blocked_cash",
        "pending_proceeds",
        "buying_power",
        "market_value_long",
        "market_value_short",
        "position_value",
        "gross_exposure",
        "net_exposure",
        "equity",
        "sum_net_value",
    ]
    if not ledger:
        return pd.DataFrame(columns=columns)

    fills_by_date = _fills_by_trade_date(fills)
    positions: dict[str, float] = {}
    rows = []
    for snapshot in sorted(ledger, key=lambda item: str(getattr(item, "trade_date", ""))):
        trade_date = _normalize_key_date(getattr(snapshot, "trade_date", ""))
        for fill in fills_by_date.get(trade_date, ()):
            _apply_fill_to_position_state(positions, fill)
        active_symbols = _active_symbols_from_positions(positions)
        equity = float(getattr(snapshot, "equity", 0.0) or 0.0)
        market_value_long = float(getattr(snapshot, "market_value_long", 0.0) or 0.0)
        market_value_short = float(getattr(snapshot, "market_value_short", 0.0) or 0.0)
        rows.append(
            {
                "trade_date": pd.Timestamp(trade_date),
                "active_position_count": len(active_symbols),
                "active_symbols": ",".join(active_symbols),
                "settled_cash": float(getattr(snapshot, "cash", 0.0) or 0.0),
                "available_cash": float(getattr(snapshot, "available_cash", 0.0) or 0.0),
                "blocked_cash": float(getattr(snapshot, "blocked_cash", 0.0) or 0.0),
                "pending_proceeds": float(getattr(snapshot, "pending_proceeds", 0.0) or 0.0),
                "buying_power": float(getattr(snapshot, "buying_power", 0.0) or 0.0),
                "market_value_long": market_value_long,
                "market_value_short": market_value_short,
                "position_value": market_value_long + market_value_short,
                "gross_exposure": float(getattr(snapshot, "gross_exposure", 0.0) or 0.0),
                "net_exposure": float(getattr(snapshot, "net_exposure", 0.0) or 0.0),
                "equity": equity,
                "sum_net_value": equity / float(initial_cash),
            }
        )
    return pd.DataFrame(rows, columns=columns).sort_values("trade_date", kind="mergesort").reset_index(drop=True)


def _fills_by_trade_date(fills: tuple[object, ...]) -> dict[str, tuple[object, ...]]:
    grouped: dict[str, list[object]] = {}
    for fill in sorted(fills, key=lambda item: (str(getattr(item, "trade_date", "")), str(getattr(item, "fill_id", "")))):
        trade_date = _normalize_key_date(getattr(fill, "trade_date", ""))
        if not trade_date:
            continue
        grouped.setdefault(trade_date, []).append(fill)
    return {trade_date: tuple(items) for trade_date, items in sorted(grouped.items(), key=lambda item: item[0])}


def _apply_fill_to_position_state(positions: dict[str, float], fill: object) -> None:
    symbol = _normalize_symbol_key(getattr(fill, "symbol", ""))
    if not symbol:
        return
    quantity = float(getattr(fill, "quantity", 0.0) or 0.0)
    side = str(getattr(getattr(fill, "side", None), "value", "") or "").strip().lower()
    if side in {"buy", "sell_short"}:
        positions[symbol] = positions.get(symbol, 0.0) + quantity
    elif side in {"sell", "buy_to_cover"}:
        positions[symbol] = positions.get(symbol, 0.0) - quantity


def _active_symbols_from_positions(positions: Mapping[str, float]) -> tuple[str, ...]:
    return tuple(sorted((symbol for symbol, qty in positions.items() if abs(qty) > 1e-9), key=str.casefold))


def _daily_state_summary(df: pd.DataFrame) -> dict[str, object]:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return {
            "available": False,
            "rows": 0,
            "max_active_position_count": 0,
            "final_active_position_count": 0,
            "final_settled_cash": None,
            "final_pending_proceeds": None,
            "final_buying_power": None,
            "run_end_pending_proceeds": False,
        }
    final = df.iloc[-1]
    return {
        "available": True,
        "rows": int(len(df)),
        "max_active_position_count": int(pd.to_numeric(df["active_position_count"], errors="coerce").fillna(0).max()),
        "final_active_position_count": int(final["active_position_count"]),
        "final_active_symbols": str(final.get("active_symbols", "") or ""),
        "final_settled_cash": _optional_float(final.get("settled_cash")),
        "final_pending_proceeds": _optional_float(final.get("pending_proceeds")),
        "final_buying_power": _optional_float(final.get("buying_power")),
        "final_equity": _optional_float(final.get("equity")),
        "run_end_pending_proceeds": bool(float(final.get("pending_proceeds", 0.0) or 0.0) > 1e-9),
    }


def _daily_state_head(df: pd.DataFrame, *, limit: int = 20) -> list[dict[str, object]]:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return []
    work = df.head(max(0, int(limit))).copy()
    work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce").dt.strftime("%Y-%m-%d")
    return [dict(record) for record in work.to_dict(orient="records")]


def _orders_to_frame(
    orders: tuple[object, ...],
    *,
    fills: tuple[object, ...] = (),
    rejections: tuple[object, ...] = (),
) -> pd.DataFrame:
    filled_qty_by_order = _filled_quantity_by_order(fills)
    rejected_order_ids = {str(rejection.order_id) for rejection in rejections}
    rows = [
        {
            "order_id": order.order_id,
            "trade_date": order.trade_date,
            "stock_code": order.symbol,
            "side": order.side.value,
            "qty": float(order.quantity),
            "filled_qty": float(filled_qty_by_order.get(str(order.order_id), 0.0)),
            "price": _metadata_float(order.metadata, "price_proxy"),
            "status": _order_status(order, filled_qty_by_order=filled_qty_by_order, rejected_order_ids=rejected_order_ids),
            "source": _metadata_text(order.metadata, "source", default="strategy"),
            "exec_price_type": order.order_type.value,
            "order_type": order.order_type.value,
            "tif": order.tif.value,
            "reason": order.reason,
            "sizing_cash_date": _metadata_text(order.metadata, "sizing_cash_date", default=""),
            "sizing_settled_cash_before": _metadata_float(order.metadata, "sizing_settled_cash_before"),
            "sizing_pending_proceeds_before": _metadata_float(order.metadata, "sizing_pending_proceeds_before"),
            "sizing_margin_headroom_before": _metadata_float(order.metadata, "sizing_margin_headroom_before"),
            "sizing_margin_debt_before": _metadata_float(order.metadata, "sizing_margin_debt_before"),
            "sizing_buying_power_before": _metadata_float(order.metadata, "sizing_buying_power_before"),
            "sizing_settled_cash_after": _metadata_float(order.metadata, "sizing_settled_cash_after"),
            "sizing_pending_proceeds_after": _metadata_float(order.metadata, "sizing_pending_proceeds_after"),
            "sizing_margin_headroom_after": _metadata_float(order.metadata, "sizing_margin_headroom_after"),
            "sizing_margin_debt_after": _metadata_float(order.metadata, "sizing_margin_debt_after"),
            "sizing_buying_power_after": _metadata_float(order.metadata, "sizing_buying_power_after"),
            "slot_id": _metadata_text(order.metadata, "slot_id", default="portfolio"),
            "note": _order_note(order),
        }
        for order in orders
    ]
    return _sorted_frame(pd.DataFrame(rows), ["trade_date", "order_id"])


def _fills_to_frame(fills: tuple[object, ...]) -> pd.DataFrame:
    rows = [
        {
            "fill_id": fill.fill_id,
            "order_id": fill.order_id,
            "trade_date": fill.trade_date,
            "stock_code": fill.symbol,
            "side": fill.side.value,
            "qty": float(fill.quantity),
            "price": float(fill.price),
            "gross_amount": float(fill.gross_amount),
            "commission": float(fill.fees),
            "stamp_tax": float(fill.taxes),
            "slippage_cost": float(fill.slippage),
            "total_cost": float(fill.total_cost),
            "cash_delta": _fill_cash_delta(fill),
            "requested_quantity": _metadata_float(getattr(fill, "metadata", None), "requested_quantity"),
            "unfilled_quantity": _metadata_float(getattr(fill, "metadata", None), "unfilled_quantity"),
            "partial_fill": _metadata_bool(getattr(fill, "metadata", None), "partial_fill"),
            "available_cash_before": _metadata_float(getattr(fill, "metadata", None), "available_cash_before"),
            "settled_cash_before": _metadata_float(getattr(fill, "metadata", None), "settled_cash_before"),
            "pending_proceeds_before": _metadata_float(getattr(fill, "metadata", None), "pending_proceeds_before"),
            "buying_power_before": _metadata_float(getattr(fill, "metadata", None), "buying_power_before"),
            "settled_cash_after": _metadata_float(getattr(fill, "metadata", None), "settled_cash_after"),
            "pending_proceeds_after": _metadata_float(getattr(fill, "metadata", None), "pending_proceeds_after"),
            "buying_power_after": _metadata_float(getattr(fill, "metadata", None), "buying_power_after"),
            "position_quantity_before": _metadata_float(getattr(fill, "metadata", None), "position_quantity_before"),
            "position_quantity_after": _metadata_float(getattr(fill, "metadata", None), "position_quantity_after"),
            "bar_liquidity_before": _metadata_float(getattr(fill, "metadata", None), "bar_liquidity_before"),
            "bar_liquidity_after": _metadata_float(getattr(fill, "metadata", None), "bar_liquidity_after"),
            "source": _metadata_text(fill.metadata, "source", default="strategy"),
            "slot_id": _metadata_text(fill.metadata, "slot_id", default="portfolio"),
            "note": _fill_note(fill),
        }
        for fill in fills
    ]
    return _sorted_frame(pd.DataFrame(rows), ["trade_date", "order_id", "fill_id"])


def _rejections_to_frame(rejections: tuple[object, ...]) -> pd.DataFrame:
    columns = [
        "rejection_id",
        "order_id",
        "trade_date",
        "stock_code",
        "side",
        "stage",
        "reason_code",
        "requested_quantity",
        "message",
        "blocking_reason_code",
        "last_attempt_reason_code",
        "next_bar_trade_date",
        "reference_price_source",
        "observed_price",
        "filled_quantity",
        "remaining_quantity",
        "max_fillable_quantity",
        "max_liquidity_qty",
        "max_cash_qty",
        "max_position_qty",
        "max_maintenance_qty",
        "max_borrow_qty",
        "max_locate_qty",
        "available_cash_before",
        "settled_cash_before",
        "held_short_proceeds_before",
        "pending_proceeds_before",
        "intraday_credit_used_before",
        "intraday_credit_headroom_before",
        "margin_loan_before",
        "margin_headroom_before",
        "buying_power_before",
        "covering_power_before",
        "maintenance_margin_requirement_before",
        "maintenance_margin_excess_before",
        "maintenance_margin_target_excess_before",
        "house_maintenance_margin_buffer_ratio",
        "attempted_execution_dates",
        "lineage_path",
    ]
    rows: list[dict[str, object]] = []
    for rejection in rejections:
        metadata = getattr(rejection, "metadata", None)
        side = getattr(rejection, "side", None)
        rows.append(
            {
                "rejection_id": str(getattr(rejection, "rejection_id", "") or ""),
                "order_id": str(getattr(rejection, "order_id", "") or ""),
                "trade_date": str(getattr(rejection, "trade_date", "") or ""),
                "stock_code": str(getattr(rejection, "symbol", "") or ""),
                "side": str(getattr(side, "value", side) or ""),
                "stage": str(getattr(rejection, "stage", "") or ""),
                "reason_code": str(getattr(rejection, "reason_code", "") or ""),
                "requested_quantity": _optional_float(getattr(rejection, "requested_quantity", None)),
                "message": str(getattr(rejection, "message", "") or ""),
                "blocking_reason_code": _metadata_text(metadata, "blocking_reason_code"),
                "last_attempt_reason_code": _metadata_text(metadata, "last_attempt_reason_code"),
                "next_bar_trade_date": _metadata_text(metadata, "next_bar_trade_date"),
                "reference_price_source": _metadata_text(metadata, "reference_price_source"),
                "observed_price": _metadata_float(metadata, "observed_price"),
                "filled_quantity": _metadata_float(metadata, "filled_quantity"),
                "remaining_quantity": _metadata_float_first(
                    metadata,
                    ("remaining_quantity", "unfilled_quantity", "remaining_order_quantity", "lineage_remaining_quantity_after"),
                ),
                "max_fillable_quantity": _metadata_float(metadata, "max_fillable_quantity"),
                "max_liquidity_qty": _metadata_float(metadata, "max_liquidity_qty"),
                "max_cash_qty": _metadata_float(metadata, "max_cash_qty"),
                "max_position_qty": _metadata_float(metadata, "max_position_qty"),
                "max_maintenance_qty": _metadata_float(metadata, "max_maintenance_qty"),
                "max_borrow_qty": _metadata_float(metadata, "max_borrow_qty"),
                "max_locate_qty": _metadata_float(metadata, "max_locate_qty"),
                "available_cash_before": _metadata_float(metadata, "available_cash_before"),
                "settled_cash_before": _metadata_float(metadata, "settled_cash_before"),
                "held_short_proceeds_before": _metadata_float(metadata, "held_short_proceeds_before"),
                "pending_proceeds_before": _metadata_float(metadata, "pending_proceeds_before"),
                "intraday_credit_used_before": _metadata_float(metadata, "intraday_credit_used_before"),
                "intraday_credit_headroom_before": _metadata_float(metadata, "intraday_credit_headroom_before"),
                "margin_loan_before": _metadata_float(metadata, "margin_loan_before"),
                "margin_headroom_before": _metadata_float(metadata, "margin_headroom_before"),
                "buying_power_before": _metadata_float(metadata, "buying_power_before"),
                "covering_power_before": _metadata_float(metadata, "covering_power_before"),
                "maintenance_margin_requirement_before": _metadata_float(metadata, "maintenance_margin_requirement_before"),
                "maintenance_margin_excess_before": _metadata_float(metadata, "maintenance_margin_excess_before"),
                "maintenance_margin_target_excess_before": _metadata_float(
                    metadata,
                    "maintenance_margin_target_excess_before",
                ),
                "house_maintenance_margin_buffer_ratio": _metadata_float(
                    metadata,
                    "house_maintenance_margin_buffer_ratio",
                ),
                "attempted_execution_dates": _metadata_joined(metadata, "attempted_execution_dates"),
                "lineage_path": _metadata_joined(metadata, "lineage_path"),
            }
        )
    return _sorted_frame(pd.DataFrame(rows, columns=columns), ["trade_date", "order_id", "rejection_id"])


def _intents_to_frame(intents: tuple[object, ...]) -> pd.DataFrame:
    rows = []
    for index, intent in enumerate(intents, start=1):
        side = getattr(intent, "side", None)
        rows.append(
            {
                "intent_id": f"intent_{index}",
                "trade_date": str(getattr(intent, "trade_date", "") or ""),
                "stock_code": str(getattr(intent, "symbol", "") or ""),
                "side": str(getattr(side, "value", side) or ""),
                "score": _optional_float(getattr(intent, "score", None)),
                "strength": _optional_float(getattr(intent, "strength", None)),
                "target_weight": _optional_float(getattr(intent, "target_weight", None)),
            }
        )
    return _sorted_frame(pd.DataFrame(rows), ["trade_date", "intent_id"])


def _entry_key_records(frame: pd.DataFrame) -> tuple[tuple[str, str], ...]:
    if frame is None or frame.empty or not {"trade_date", "stock_code"}.issubset(frame.columns):
        return ()
    records: list[tuple[str, str]] = []
    for trade_date, stock_code in frame[["trade_date", "stock_code"]].itertuples(index=False, name=None):
        date_key = _normalize_key_date(trade_date)
        symbol_key = _normalize_symbol_key(stock_code)
        if date_key and symbol_key:
            records.append((date_key, symbol_key))
    return tuple(sorted(set(records), key=lambda item: (item[0], item[1])))


def _normalize_key_date(value: object) -> str:
    if value is None:
        return ""
    try:
        timestamp = pd.Timestamp(value)
    except Exception:
        return str(value or "").strip()
    if pd.isna(timestamp):
        return ""
    return timestamp.strftime("%Y-%m-%d")


def _normalize_symbol_key(value: object) -> str:
    return str(value or "").strip().upper()


def _cfg_with_fast_pipeline(cfg: object) -> object:
    run_cfg = getattr(cfg, "run", None)
    if run_cfg is None or bool(getattr(run_cfg, "fast_pipeline", False)):
        return cfg
    return replace(cfg, run=replace(run_cfg, fast_pipeline=True))


def _intents_to_head(intents: tuple[object, ...], *, limit: int = 20) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for intent in intents[: max(0, int(limit))]:
        side = getattr(intent, "side", None)
        rows.append(
            {
                "trade_date": str(getattr(intent, "trade_date", "") or ""),
                "stock_code": str(getattr(intent, "symbol", "") or ""),
                "side": str(getattr(side, "value", side) or ""),
                "score": _optional_float(getattr(intent, "score", None)),
                "strength": _optional_float(getattr(intent, "strength", None)),
                "target_weight": _optional_float(getattr(intent, "target_weight", None)),
            }
        )
    return rows


def _intent_side_counts(intents: tuple[object, ...]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for intent in intents:
        side = getattr(intent, "side", None)
        key = str(getattr(side, "value", side) or "unknown")
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: item[0].casefold()))


def _rejection_reason_counts(rejections: tuple[object, ...]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for rejection in rejections:
        key = str(getattr(rejection, "reason_code", "") or "unknown")
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: item[0].casefold()))


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        out = float(value)
    except Exception:
        return None
    if pd.isna(out):
        return None
    return out


def _filled_quantity_by_order(fills: tuple[object, ...]) -> dict[str, float]:
    out: dict[str, float] = {}
    for fill in fills:
        order_id = str(getattr(fill, "order_id", "") or "")
        if not order_id:
            continue
        out[order_id] = out.get(order_id, 0.0) + float(getattr(fill, "quantity", 0.0) or 0.0)
    return out


def _order_status(
    order: object,
    *,
    filled_qty_by_order: Mapping[str, float],
    rejected_order_ids: set[str],
) -> str:
    order_id = str(getattr(order, "order_id", "") or "")
    filled_qty = float(filled_qty_by_order.get(order_id, 0.0))
    requested_qty = float(getattr(order, "quantity", 0.0) or 0.0)
    if order_id in rejected_order_ids:
        if filled_qty > 0:
            return "partial_filled_rejected"
        return "rejected"
    if filled_qty > 0:
        return "filled"
    if requested_qty <= 0:
        return "cancelled"
    return "skipped"


def _fill_cash_delta(fill: object) -> float:
    gross_amount = float(getattr(fill, "gross_amount", 0.0) or 0.0)
    total_cost = float(getattr(fill, "total_cost", 0.0) or 0.0)
    side = str(getattr(getattr(fill, "side", None), "value", "") or "").strip().lower()
    if side in {"buy", "buy_to_cover"}:
        return -float(gross_amount + total_cost)
    return float(gross_amount - total_cost)


def _metadata_text(metadata: object, key: str, *, default: str = "") -> str:
    if not isinstance(metadata, Mapping):
        return default
    value = metadata.get(key, default)
    if value is None:
        return default
    text = str(value).strip()
    return text or default


def _metadata_float(metadata: object, key: str) -> float | None:
    if not isinstance(metadata, Mapping) or key not in metadata:
        return None
    try:
        value = float(metadata[key])
    except Exception:
        return None
    if pd.isna(value):
        return None
    return value


def _metadata_bool(metadata: object, key: str) -> bool | None:
    if not isinstance(metadata, Mapping) or key not in metadata:
        return None
    value = metadata[key]
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y", "on"}:
        return True
    if text in {"0", "false", "no", "n", "off"}:
        return False
    return None


def _metadata_float_first(metadata: object, keys: tuple[str, ...]) -> float | None:
    for key in keys:
        value = _metadata_float(metadata, key)
        if value is not None:
            return value
    return None


def _metadata_joined(metadata: object, key: str) -> str:
    if not isinstance(metadata, Mapping) or key not in metadata:
        return ""
    value = metadata.get(key)
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return ",".join(str(item) for item in value)
    return str(value)


def _order_note(order: object) -> str:
    metadata = getattr(order, "metadata", None)
    parts = [
        f"tif={getattr(getattr(order, 'tif', None), 'value', '')}",
        f"source={_metadata_text(metadata, 'source', default='strategy')}",
    ]
    if isinstance(metadata, Mapping) and metadata.get("target_weight") is not None:
        parts.append(f"target_weight={metadata['target_weight']}")
    return "; ".join(part for part in parts if part and not part.endswith("="))


def _fill_note(fill: object) -> str:
    metadata = getattr(fill, "metadata", None)
    parts = [
        f"source={_metadata_text(metadata, 'source', default='strategy')}",
    ]
    if isinstance(metadata, Mapping) and metadata.get("partial_fill") is not None:
        parts.append(f"partial_fill={metadata['partial_fill']}")
    return "; ".join(parts)


def _sorted_frame(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    if df.empty:
        return df
    sort_cols = [col for col in columns if col in df.columns]
    if "trade_date" in df.columns:
        df = df.copy()
        df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce")
    if sort_cols:
        return df.sort_values(sort_cols, kind="mergesort").reset_index(drop=True)
    return df.reset_index(drop=True)


def _normalize_date(value: object) -> str:
    text = str(value).strip()
    if "-" in text:
        return pd.Timestamp(text).strftime("%Y-%m-%d")
    return pd.to_datetime(text, format="%Y%m%d").strftime("%Y-%m-%d")


def _require_next_open_policy(execution_policy: object) -> None:
    buy_timing = str(getattr(execution_policy, "buy_timing", "") or "").strip().lower()
    if buy_timing != "next_open":
        raise ConfigurationError("Engine V2 root mapper currently supports only exec_buy_timing=next_open.")


def _enabled_commission_rate(cfg: object) -> float:
    if not bool(getattr(cfg.transaction_cost, "enable", False)):
        return 0.0
    return float(getattr(cfg.transaction_cost, "commission_rate", 0.0) or 0.0)


def _enabled_stamp_duty_rate(cfg: object) -> float:
    if not bool(getattr(cfg.transaction_cost, "enable", False)):
        return 0.0
    return float(getattr(cfg.transaction_cost, "stamp_duty_rate", 0.0) or 0.0)


def _enabled_slippage_bps(cfg: object) -> float:
    if not bool(getattr(cfg.transaction_cost, "enable", False)):
        return 0.0
    return float(getattr(cfg.transaction_cost, "slippage_bps", 0.0) or 0.0)


__all__ = [
    "V2RootRuntimeResult",
    "V2PriceFrameLoadResult",
    "build_v2_runtime_request",
    "load_v2_price_frame_result",
    "load_v2_price_frames",
    "prepare_v2_price_frame",
    "project_v2_runtime_result",
    "resolve_v2_runner_mode",
    "resolve_v2_trade_dates",
    "resolve_v2_universe",
    "run_v2_session",
]
