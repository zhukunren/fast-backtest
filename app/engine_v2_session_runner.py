from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import pandas as pd

from core.exceptions import ConfigurationError, DataSourceError
from core.price_data_errors import is_expected_missing_price_data_error
from data import (
    PANEL_SOURCE_AUTO,
    PANEL_SOURCE_OFF,
    get_all_stocks,
    get_trade_days_cached,
    panel_batch_codes_from_env,
    panel_path_from_env,
    panel_source_from_env,
    read_ohlcv_from_mysql,
    read_price_panel,
    split_panel_by_stock,
    summary_table_from_env,
)

from .runtime import RuntimeContext


@dataclass(frozen=True, slots=True)
class EngineV2SessionResult:
    """Root-facing holder for a native Engine V2 run result.

    This intentionally does not mimic ``backtest.results.PortfolioRunResult``.
    Consumers that need V1 artifacts must use the V1 engine path.
    """

    run_result: Any
    duration_sec: float
    stage_timings_sec: Mapping[str, float]

    @property
    def run_id(self) -> str:
        return str(getattr(self.run_result, "run_id", "") or "")

    @property
    def diagnostics(self) -> Mapping[str, Any]:
        diagnostics = getattr(self.run_result, "diagnostics", {}) or {}
        return diagnostics if isinstance(diagnostics, Mapping) else {}

    @property
    def final_net_value(self) -> float | None:
        assess = self.diagnostics.get("assess")
        if not isinstance(assess, Mapping):
            return None
        total_return = assess.get("total_return")
        if total_return is None:
            return None
        return float(total_return) + 1.0

    @property
    def max_drawdown(self) -> float | None:
        assess = self.diagnostics.get("assess")
        if not isinstance(assess, Mapping):
            return None
        value = assess.get("max_drawdown")
        return float(value) if value is not None else None

    def stage_timings_or_empty(self) -> dict[str, float]:
        return dict(self.stage_timings_sec or {})


@dataclass(frozen=True, slots=True)
class V2PriceFrameLoadResult:
    frames: Mapping[str, pd.DataFrame]
    requested_universe: tuple[str, ...]
    loaded_universe: tuple[str, ...]
    skipped: tuple[Mapping[str, str], ...] = ()
    source: str = "mysql_per_symbol"
    fallback_reason: str = ""
    panel_rows: int = 0
    panel: pd.DataFrame | None = None

    def diagnostics(self) -> dict[str, Any]:
        payload = {
            "v2_native_price_frame_source": self.source,
            "v2_native_price_frame_requested_count": len(self.requested_universe),
            "v2_native_price_frame_loaded_count": len(self.loaded_universe),
            "v2_native_price_frame_skipped_count": len(self.skipped),
            "v2_native_price_frame_skipped": [dict(item) for item in self.skipped],
        }
        if self.fallback_reason:
            payload["v2_native_price_frame_fallback_reason"] = self.fallback_reason
        if self.panel_rows:
            payload["v2_native_price_frame_panel_rows"] = int(self.panel_rows)
        return payload


@dataclass(frozen=True, slots=True)
class _EngineV2RuleBundle:
    module_name: str
    profile: Any
    compiled: Any


def run_engine_v2_session(
    ctx: RuntimeContext,
    strategy: object,
    *,
    spec: object,
    execution_policy: object,
    risk_cfg: object,
) -> EngineV2SessionResult:
    del risk_cfg

    started_at = time.perf_counter()
    timings: dict[str, float] = {}

    stage_started = time.perf_counter()
    runtime = _load_engine_v2_runtime(ctx.cfg.paths.repo_root)
    _record_stage_timing(timings, "v2_native_load_runtime_sec", stage_started)

    stage_started = time.perf_counter()
    rule_bundle = _resolve_engine_v2_rule_bundle(ctx.cfg, runtime)
    _record_stage_timing(timings, "v2_native_load_rule_profile_sec", stage_started)

    stage_started = time.perf_counter()
    requested_universe = resolve_engine_v2_universe(ctx.cfg)
    _record_stage_timing(timings, "v2_native_resolve_universe_sec", stage_started)

    stage_started = time.perf_counter()
    price_frame_result = load_engine_v2_price_frames(
        ctx.cfg,
        requested_universe,
        spec=spec,
        rule_profile=None if rule_bundle is None else rule_bundle.profile,
    )
    price_frames = dict(price_frame_result.frames)
    universe = price_frame_result.loaded_universe
    _record_stage_timing(timings, "v2_native_load_price_frames_sec", stage_started)

    stage_started = time.perf_counter()
    trade_dates = resolve_engine_v2_trade_dates(ctx.cfg, price_frames)
    _record_stage_timing(timings, "v2_native_resolve_trade_dates_sec", stage_started)

    stage_started = time.perf_counter()
    run_spec = runtime.RunSpec(**_engine_v2_run_spec_kwargs(ctx.cfg, runtime, universe, rule_bundle=rule_bundle))
    _record_stage_timing(timings, "v2_native_build_run_spec_sec", stage_started)

    stage_started = time.perf_counter()
    universe_metadata = {
        "source": "engine_v2_native_session_runner",
        "root_run_id": ctx.run_id,
        **price_frame_result.diagnostics(),
    }
    if price_frame_result.panel is not None:
        universe_metadata["price_panel"] = price_frame_result.panel

    market_data = runtime.MarketDataBundle(
        prices=runtime.PricePanel(frames=price_frames),
        calendar=runtime.TradingCalendar(trade_dates=trade_dates),
        universe_info=runtime.UniverseInfo(
            symbols=universe,
            metadata=universe_metadata,
        ),
    )
    _record_stage_timing(timings, "v2_native_build_market_data_sec", stage_started)

    stage_started = time.perf_counter()
    v2_strategy = _resolve_engine_v2_strategy(
        runtime,
        strategy,
        execution_policy=execution_policy,
    )
    engine_rule_metadata = _engine_v2_rule_metadata(rule_bundle)
    engine_request = runtime.EngineRequest(
        run_spec=run_spec,
        strategy=v2_strategy,
        market_data=market_data,
        portfolio_policy=_engine_v2_portfolio_policy(ctx.cfg, runtime, spec, rule_bundle=rule_bundle),
        execution_policy=_engine_v2_execution_policy(ctx.cfg, runtime, rule_bundle=rule_bundle),
        accounting_policy=_engine_v2_accounting_policy(runtime, rule_bundle=rule_bundle),
        analytics_policy=runtime.DefaultAnalyticsPolicy(
            extra_metadata={
                "root_engine": "v2",
                "engine_v2_session_mode": "native",
                "root_run_id": ctx.run_id,
                "root_strategy_module": str(getattr(ctx.cfg.strategy, "module", "")),
                "root_v2_runner_mode": _resolve_engine_v2_runner_mode(ctx.cfg, runtime),
                **price_frame_result.diagnostics(),
                **engine_rule_metadata,
            }
        ),
        metadata={
            "root_engine": "v2",
            "engine_v2_session_mode": "native",
            "root_run_id": ctx.run_id,
            "root_v2_runner_mode": _resolve_engine_v2_runner_mode(ctx.cfg, runtime),
            **price_frame_result.diagnostics(),
            **engine_rule_metadata,
        },
    )
    _record_stage_timing(timings, "v2_native_build_engine_request_sec", stage_started)

    stage_started = time.perf_counter()
    runner_mode = _resolve_engine_v2_runner_mode(ctx.cfg, runtime)
    if runner_mode == runtime.PRODUCTION_RUNNER_MODE_BATCH:
        run_result = runtime.run_backtest_v2(engine_request)
    else:
        run_result = runtime.run_backtest_v2_interleaved(engine_request)
    _record_stage_timing(timings, "v2_native_run_engine_sec", stage_started)

    timings["v2_native_total_sec"] = time.perf_counter() - started_at
    return EngineV2SessionResult(
        run_result=run_result,
        duration_sec=timings["v2_native_total_sec"],
        stage_timings_sec=dict(sorted(timings.items(), key=lambda item: item[0])),
    )


def resolve_engine_v2_universe(cfg: object) -> tuple[str, ...]:
    local_codes = _resolve_local_price_universe()
    if local_codes:
        return local_codes

    try:
        stocks = get_all_stocks(cfg=cfg)
    except Exception:
        fallback = str(getattr(cfg.backtest, "default_stock_code", "") or "").strip()
        if fallback:
            return (fallback,)
        raise

    if not isinstance(stocks, pd.DataFrame) or stocks.empty:
        fallback = str(getattr(cfg.backtest, "default_stock_code", "") or "").strip()
        if fallback:
            return (fallback,)
        raise DataSourceError("Engine V2 could not resolve a non-empty universe.")

    code_col = "stock_code" if "stock_code" in stocks.columns else "ts_code" if "ts_code" in stocks.columns else ""
    if not code_col:
        raise DataSourceError("Engine V2 universe source missing stock_code/ts_code column.")

    work = stocks.copy()
    codes = work[code_col].fillna("").astype(str).str.strip()
    mask = codes.ne("")
    prefixes = tuple(str(item).strip() for item in getattr(cfg.backtest, "universe_prefixes", ()) or () if str(item).strip())
    if prefixes:
        mask &= codes.map(lambda code: code.split(".", 1)[0].startswith(prefixes))
    if bool(getattr(cfg.backtest, "exclude_bj", False)):
        mask &= ~codes.map(_is_bj_code)
    if bool(getattr(cfg.backtest, "exclude_st", False)):
        name_col = "stock_name" if "stock_name" in work.columns else "name" if "name" in work.columns else ""
        if name_col:
            names = work[name_col].fillna("").astype(str).str.upper()
            mask &= ~names.str.contains("ST", regex=False)

    resolved = tuple(sorted({str(code).strip() for code in codes[mask] if str(code).strip()}, key=str.casefold))
    if resolved:
        return resolved
    fallback = str(getattr(cfg.backtest, "default_stock_code", "") or "").strip()
    if fallback:
        return (fallback,)
    raise DataSourceError("Engine V2 universe filters produced an empty universe.")


def load_engine_v2_price_frames(
    cfg: object,
    universe: tuple[str, ...],
    *,
    spec: object | None = None,
    rule_profile: object | None = None,
) -> V2PriceFrameLoadResult:
    read_start, read_end = _resolve_engine_v2_price_read_window(cfg)
    read_cfg = _with_engine_v2_required_daily_fields(cfg, spec=spec, rule_profile=rule_profile)
    panel_source = panel_source_from_env(cfg)
    requested_universe = tuple(sorted((_normalize_engine_v2_symbol(code) for code in universe if str(code or "").strip()), key=str.casefold))

    if panel_source == PANEL_SOURCE_AUTO and _engine_v2_local_price_env_enabled():
        return _load_engine_v2_price_frames_from_mysql(
            read_cfg,
            requested_universe,
            read_start=read_start,
            read_end=read_end,
            fallback_reason="panel_auto_skipped_for_local_price_source",
        )

    if panel_source != PANEL_SOURCE_OFF:
        try:
            panel_result = _load_engine_v2_price_frames_from_panel(
                read_cfg,
                requested_universe,
                read_start=read_start,
                read_end=read_end,
                spec=spec,
                rule_profile=rule_profile,
                panel_source=panel_source,
            )
        except Exception as exc:
            if panel_source != PANEL_SOURCE_AUTO:
                raise
            fallback_reason = f"panel_error: {exc}"
        else:
            if panel_result.frames:
                return panel_result
            if panel_source != PANEL_SOURCE_AUTO:
                raise DataSourceError(f"PRICE_PANEL_SOURCE={panel_source} did not load any Engine V2 price frames.")
            fallback_reason = "panel_empty"

        return _load_engine_v2_price_frames_from_mysql(
            read_cfg,
            requested_universe,
            read_start=read_start,
            read_end=read_end,
            fallback_reason=fallback_reason,
        )

    return _load_engine_v2_price_frames_from_mysql(
        read_cfg,
        requested_universe,
        read_start=read_start,
        read_end=read_end,
    )


def _load_engine_v2_price_frames_from_mysql(
    cfg: object,
    universe: tuple[str, ...],
    *,
    read_start: str,
    read_end: str,
    fallback_reason: str = "",
) -> V2PriceFrameLoadResult:
    frames: dict[str, pd.DataFrame] = {}
    skipped: list[Mapping[str, str]] = []

    for symbol in tuple(sorted(universe, key=str.casefold)):
        try:
            raw = read_ohlcv_from_mysql(
                symbol,
                start_date=read_start,
                end_date=read_end,
                cfg=cfg,
            )
            prepared = prepare_engine_v2_price_frame(symbol=symbol, frame=raw)
        except Exception as exc:
            if is_expected_missing_price_data_error(exc):
                skipped.append({"symbol": symbol, "reason": "missing_price", "error": str(exc)})
                continue
            raise
        if prepared.empty:
            skipped.append({"symbol": symbol, "reason": "empty_price_frame"})
            continue
        frames[symbol] = prepared

    if not frames:
        raise DataSourceError("Engine V2 loaded no non-empty price frames.")
    loaded_universe = tuple(sorted(frames, key=str.casefold))
    return V2PriceFrameLoadResult(
        frames=frames,
        requested_universe=tuple(sorted(universe, key=str.casefold)),
        loaded_universe=loaded_universe,
        skipped=tuple(skipped),
        source="mysql_per_symbol",
        fallback_reason=fallback_reason,
    )


def _load_engine_v2_price_frames_from_panel(
    cfg: object,
    universe: tuple[str, ...],
    *,
    read_start: str,
    read_end: str,
    spec: object | None,
    rule_profile: object | None,
    panel_source: str,
) -> V2PriceFrameLoadResult:
    if not universe:
        raise DataSourceError("Engine V2 cannot load panel prices for an empty universe.")

    panel = read_price_panel(
        universe,
        source=panel_source,
        start_date=read_start,
        end_date=read_end,
        columns=_engine_v2_required_price_daily_fields(spec=spec, rule_profile=rule_profile),
        table_name=summary_table_from_env(cfg=cfg),
        path=panel_path_from_env(cfg=cfg),
        batch_codes=panel_batch_codes_from_env(cfg=cfg),
        cfg=cfg,
    )
    if panel.empty:
        return V2PriceFrameLoadResult(
            frames={},
            requested_universe=tuple(sorted(universe, key=str.casefold)),
            loaded_universe=(),
            skipped=tuple({"symbol": symbol, "reason": "missing_price"} for symbol in sorted(universe, key=str.casefold)),
            source=f"panel:{panel_source}",
        )

    frames: dict[str, pd.DataFrame] = {}
    skipped: list[Mapping[str, str]] = []
    requested = {symbol.casefold(): symbol for symbol in sorted(universe, key=str.casefold)}
    panel_frames = split_panel_by_stock(panel)
    skipped_symbols: set[str] = set()

    for panel_symbol, raw in sorted(panel_frames.items(), key=lambda item: str(item[0]).casefold()):
        symbol = requested.get(str(panel_symbol).casefold(), _normalize_engine_v2_symbol(panel_symbol))
        if str(symbol).casefold() not in requested:
            continue
        prepared = prepare_engine_v2_price_frame(symbol=symbol, frame=raw)
        if prepared.empty:
            skipped.append({"symbol": symbol, "reason": "empty_price_frame"})
            skipped_symbols.add(symbol)
            continue
        frames[symbol] = prepared

    for symbol in sorted(universe, key=str.casefold):
        if symbol not in frames and symbol not in skipped_symbols:
            skipped.append({"symbol": symbol, "reason": "missing_price"})

    loaded_universe = tuple(sorted(frames, key=str.casefold))
    prepared_panel = prepare_engine_v2_panel_frame(panel=panel, universe=loaded_universe)
    return V2PriceFrameLoadResult(
        frames=frames,
        requested_universe=tuple(sorted(universe, key=str.casefold)),
        loaded_universe=loaded_universe,
        skipped=tuple(skipped),
        source=f"panel:{panel_source}",
        panel_rows=int(len(panel)),
        panel=prepared_panel,
    )


def prepare_engine_v2_panel_frame(*, panel: pd.DataFrame, universe: tuple[str, ...]) -> pd.DataFrame:
    if panel.empty:
        return pd.DataFrame(columns=["trade_date", "stock_code"])
    missing = sorted({"trade_date", "stock_code"} - set(panel.columns), key=str.casefold)
    if missing:
        raise DataSourceError(f"Engine V2 price panel missing columns: {missing}")

    requested = {symbol.casefold(): symbol for symbol in sorted(universe, key=str.casefold)}
    prepared = panel.copy()
    prepared["trade_date"] = pd.to_datetime(prepared["trade_date"], errors="raise")
    codes = prepared["stock_code"].fillna("").astype(str).str.strip()
    casefolded = codes.str.casefold()
    prepared = prepared.loc[casefolded.isin(requested)].copy()
    if prepared.empty:
        return pd.DataFrame(columns=list(panel.columns))
    prepared["stock_code"] = casefolded.loc[prepared.index].map(requested)
    return prepared.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)


def prepare_engine_v2_price_frame(*, symbol: str, frame: pd.DataFrame) -> pd.DataFrame:
    required = {"trade_date", "open", "close", "volume"}
    missing = sorted(required - set(frame.columns), key=str.casefold)
    if missing:
        raise DataSourceError(f"Engine V2 price frame for {symbol} missing columns: {missing}")

    prepared = frame.copy()
    prepared["trade_date"] = pd.to_datetime(prepared["trade_date"], errors="raise")
    prepared = prepared.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    if "stock_code" not in prepared.columns:
        prepared["stock_code"] = symbol
    else:
        codes = prepared["stock_code"].fillna("").astype(str).str.strip()
        prepared["stock_code"] = codes.mask(codes.eq(""), symbol)
    if "direction" not in prepared.columns:
        prepared["direction"] = ""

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


def resolve_engine_v2_trade_dates(cfg: object, price_frames: Mapping[str, pd.DataFrame]) -> tuple[str, ...]:
    try:
        days = get_trade_days_cached(
            str(cfg.backtest.start_time),
            _resolve_engine_v2_runtime_calendar_end(cfg),
            cfg=cfg,
        )
        trade_dates = tuple(pd.Timestamp(day).strftime("%Y-%m-%d") for day in days)
    except Exception:
        trade_dates = ()
    if trade_dates:
        return trade_dates
    return _trade_dates_from_price_frames(price_frames)


def _ensure_engine_v2_importable(repo_root: Path) -> None:
    src_path = Path(repo_root).resolve() / "projects" / "engine_v2" / "src"
    if not src_path.is_dir():
        raise ConfigurationError(f"Engine V2 source path does not exist: {src_path}")
    src_text = str(src_path)
    if not any(Path(path).resolve() == src_path for path in sys.path if path):
        sys.path.insert(0, src_text)


def _load_engine_v2_runtime(repo_root: Path):
    _ensure_engine_v2_importable(repo_root)
    from engine_v2 import EngineRequest, RunSpec, run_backtest_v2, run_backtest_v2_interleaved
    from engine_v2.accounting import LongOnlyAccountingPolicy
    from engine_v2.analytics import DefaultAnalyticsPolicy
    from engine_v2.api.models import ShortBorrowRateTier
    from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar, UniverseInfo
    from engine_v2.domain.enums import ExecutionTiming, Frequency
    from engine_v2.execution import LongOnlyNextOpenExecutionPolicy
    from engine_v2.portfolio import TopNEqualWeightPortfolioPolicy
    from engine_v2.rules import compile_rule_profile
    from engine_v2.strategy import LegacySignalAdapter, PanelSignalAdapter, supports_native_panel_signals
    from engine_v2.adapters.production.runtime import (
        PRODUCTION_RUNNER_MODE_BATCH,
        PRODUCTION_RUNNER_MODE_INTERLEAVED,
        PRODUCTION_RUNNER_MODES,
    )

    return _EngineV2Runtime(
        DefaultAnalyticsPolicy=DefaultAnalyticsPolicy,
        EngineRequest=EngineRequest,
        ExecutionTiming=ExecutionTiming,
        Frequency=Frequency,
        LegacySignalAdapter=LegacySignalAdapter,
        LongOnlyAccountingPolicy=LongOnlyAccountingPolicy,
        LongOnlyNextOpenExecutionPolicy=LongOnlyNextOpenExecutionPolicy,
        MarketDataBundle=MarketDataBundle,
        PRODUCTION_RUNNER_MODE_BATCH=PRODUCTION_RUNNER_MODE_BATCH,
        PRODUCTION_RUNNER_MODE_INTERLEAVED=PRODUCTION_RUNNER_MODE_INTERLEAVED,
        PRODUCTION_RUNNER_MODES=PRODUCTION_RUNNER_MODES,
        PanelSignalAdapter=PanelSignalAdapter,
        PricePanel=PricePanel,
        RunSpec=RunSpec,
        ShortBorrowRateTier=ShortBorrowRateTier,
        TopNEqualWeightPortfolioPolicy=TopNEqualWeightPortfolioPolicy,
        TradingCalendar=TradingCalendar,
        UniverseInfo=UniverseInfo,
        compile_rule_profile=compile_rule_profile,
        run_backtest_v2=run_backtest_v2,
        run_backtest_v2_interleaved=run_backtest_v2_interleaved,
        supports_native_panel_signals=supports_native_panel_signals,
    )


@dataclass(frozen=True, slots=True)
class _EngineV2Runtime:
    DefaultAnalyticsPolicy: Any
    EngineRequest: Any
    ExecutionTiming: Any
    Frequency: Any
    LegacySignalAdapter: Any
    LongOnlyAccountingPolicy: Any
    LongOnlyNextOpenExecutionPolicy: Any
    MarketDataBundle: Any
    PRODUCTION_RUNNER_MODE_BATCH: str
    PRODUCTION_RUNNER_MODE_INTERLEAVED: str
    PRODUCTION_RUNNER_MODES: tuple[str, ...]
    PanelSignalAdapter: Any
    PricePanel: Any
    RunSpec: Any
    ShortBorrowRateTier: Any
    TopNEqualWeightPortfolioPolicy: Any
    TradingCalendar: Any
    UniverseInfo: Any
    compile_rule_profile: Any
    run_backtest_v2: Any
    run_backtest_v2_interleaved: Any
    supports_native_panel_signals: Any


def _resolve_engine_v2_rule_bundle(cfg: object, runtime: _EngineV2Runtime) -> _EngineV2RuleBundle | None:
    module_name = _resolve_engine_v2_rule_module(cfg)
    if not module_name:
        return None

    from .engine_v2_rule_loader import load_engine_v2_rule_profile

    profile = load_engine_v2_rule_profile(module_name, repo_root=Path(cfg.paths.repo_root))
    runtime_mode = str(getattr(profile.metadata, "runtime_scope", "long_only") or "long_only").strip()
    compiled = runtime.compile_rule_profile(profile, runtime_mode=runtime_mode)
    if compiled.portfolio_policy is None:
        raise ConfigurationError(
            "V2 rule template runtime_scope='long_short' compiled without a portfolio_policy. "
            "Long/short portfolio policy is not productized on the root native runner yet."
        )
    return _EngineV2RuleBundle(module_name=module_name, profile=profile, compiled=compiled)


def _resolve_engine_v2_rule_module(cfg: object) -> str:
    return str(getattr(getattr(cfg, "run", None), "v2_rule_module", "") or "").strip()


def _engine_v2_run_spec_kwargs(
    cfg: object,
    runtime: _EngineV2Runtime,
    universe: tuple[str, ...],
    *,
    rule_bundle: _EngineV2RuleBundle | None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "start_date": _normalize_date(cfg.backtest.start_time),
        "end_date": _normalize_date(cfg.backtest.end_time),
        "universe": universe,
        "benchmark": str(getattr(cfg.backtest, "benchmark_code", "") or "") or None,
        "frequency": runtime.Frequency.DAILY,
        "execution_timing": runtime.ExecutionTiming.NEXT_OPEN,
        "initial_cash": float(cfg.portfolio.initial_capital),
    }
    if rule_bundle is None:
        return payload

    valid_fields = set(getattr(runtime.RunSpec, "__dataclass_fields__", {}))
    for key, value in dict(getattr(rule_bundle.compiled, "run_spec_overrides", {}) or {}).items():
        if key in valid_fields:
            payload[key] = value
    market = dict(getattr(rule_bundle.profile, "market", {}) or {})
    currency = str(market.get("currency", "") or "").strip()
    if currency and "base_currency" in valid_fields:
        payload["base_currency"] = currency
    return payload


def _engine_v2_portfolio_policy(
    cfg: object,
    runtime: _EngineV2Runtime,
    spec: object,
    *,
    rule_bundle: _EngineV2RuleBundle | None,
) -> object:
    if rule_bundle is not None:
        return rule_bundle.compiled.portfolio_policy
    return runtime.TopNEqualWeightPortfolioPolicy(
        top_n=int(getattr(spec, "top_n", 1)),
        sizing_denominator=int(getattr(spec, "top_n", 1)),
        lot_size=int(cfg.portfolio.lot_size),
        commission_rate=_enabled_commission_rate(cfg),
        min_commission=_enabled_min_commission(cfg),
        stamp_duty_rate=_enabled_stamp_duty_rate(cfg),
        slippage_bps=_enabled_slippage_bps(cfg),
        buy_timing="next_open",
        sell_timing=_normalize_v2_sell_timing(getattr(cfg.run, "exec_sell_timing", "next_open")),
    )


def _engine_v2_execution_policy(
    cfg: object,
    runtime: _EngineV2Runtime,
    *,
    rule_bundle: _EngineV2RuleBundle | None,
) -> object:
    if rule_bundle is not None:
        return rule_bundle.compiled.execution_policy
    return runtime.LongOnlyNextOpenExecutionPolicy(
        commission_rate=_enabled_commission_rate(cfg),
        min_commission=_enabled_min_commission(cfg),
        stamp_duty_rate=_enabled_stamp_duty_rate(cfg),
        slippage_bps=_enabled_slippage_bps(cfg),
        lot_size=int(cfg.portfolio.lot_size),
        sell_timing=_normalize_v2_sell_timing(getattr(cfg.run, "exec_sell_timing", "next_open")),
        volume_limit_enabled=bool(getattr(cfg.trade_constraints, "enable_volume_limit", True)),
        max_volume_fraction=float(getattr(cfg.trade_constraints, "max_participation_rate", 1.0) or 1.0),
        sell_settlement_lag=1,
    )


def _engine_v2_accounting_policy(
    runtime: _EngineV2Runtime,
    *,
    rule_bundle: _EngineV2RuleBundle | None,
) -> object:
    if rule_bundle is not None:
        return rule_bundle.compiled.accounting_policy
    return runtime.LongOnlyAccountingPolicy(sell_settlement_lag=1)


def _engine_v2_rule_metadata(rule_bundle: _EngineV2RuleBundle | None) -> dict[str, Any]:
    if rule_bundle is None:
        return {"root_v2_rule_module": ""}
    metadata = rule_bundle.compiled.template_metadata
    return {
        "root_v2_rule_module": rule_bundle.module_name,
        "rules_entry_surface": "compiled_rule_runtime_bundle",
        "compiled_rule_template_id": getattr(metadata, "template_id", None),
        "compiled_rule_template_version": getattr(metadata, "template_version", None),
        "compiled_rule_runtime_scope": getattr(metadata, "runtime_scope", None),
        "compiled_rule_audit_manifest": dict(getattr(rule_bundle.compiled, "audit_manifest", {}) or {}),
    }


def _resolve_engine_v2_runner_mode(cfg: object, runtime: _EngineV2Runtime) -> str:
    runner_mode = str(getattr(getattr(cfg, "run", None), "v2_runner_mode", "") or "").strip().lower()
    if not runner_mode:
        runner_mode = runtime.PRODUCTION_RUNNER_MODE_INTERLEAVED
    if runner_mode not in runtime.PRODUCTION_RUNNER_MODES:
        allowed = ", ".join(runtime.PRODUCTION_RUNNER_MODES)
        raise ConfigurationError(f"run.v2_runner_mode must be one of: {allowed}")
    return runner_mode


def _resolve_engine_v2_strategy(runtime: _EngineV2Runtime, strategy: object, *, execution_policy: object) -> object:
    generate_intents = getattr(strategy, "generate_intents", None)
    if callable(generate_intents):
        return strategy
    supports_panel_signals = getattr(runtime, "supports_native_panel_signals", None)
    if callable(supports_panel_signals) and supports_panel_signals(strategy):
        return runtime.PanelSignalAdapter(strategy=strategy)
    return runtime.LegacySignalAdapter(
        legacy_strategy=strategy,
        shift_t1_sell=bool(getattr(execution_policy, "shift_t1_sell", False)),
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


def _is_bj_code(code: str) -> bool:
    text = str(code or "").strip()
    stem = text.split(".", 1)[0]
    suffix = text.split(".", 1)[1].upper() if "." in text else ""
    return suffix == "BJ" or stem.startswith(("8", "4"))


def _resolve_engine_v2_price_read_window(cfg: object) -> tuple[str, str]:
    start_time = str(cfg.backtest.start_time)
    end_time = _resolve_engine_v2_runtime_calendar_end(cfg)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    if offset_days <= 0:
        return start_time, end_time
    try:
        read_start = _resolve_engine_v2_warmup_start(
            cfg,
            start_time=start_time,
            offset_days=offset_days,
        )
    except Exception as exc:
        raise ConfigurationError(f"Engine V2 failed to resolve warmup read window: {exc}") from exc
    return read_start, end_time


def _resolve_engine_v2_warmup_start(cfg: object, *, start_time: str, offset_days: int) -> str:
    start_ts = pd.to_datetime(start_time, errors="raise").normalize()
    buffer_days = max(30, int(offset_days) * 2 + 30)
    calendar_start = (start_ts - pd.Timedelta(days=buffer_days)).strftime("%Y%m%d")
    calendar_end = (start_ts + pd.Timedelta(days=7)).strftime("%Y%m%d")
    days = tuple(
        sorted(
            (pd.Timestamp(day).normalize() for day in get_trade_days_cached(calendar_start, calendar_end, cfg=cfg)),
            key=lambda item: item,
        )
    )
    if not days:
        return start_ts.strftime("%Y%m%d")
    start_idx = 0
    for index, day in enumerate(days):
        if day >= start_ts:
            start_idx = index
            break
    else:
        start_idx = len(days) - 1
    target_idx = max(0, start_idx - int(offset_days))
    return pd.Timestamp(days[target_idx]).strftime("%Y%m%d")


def _resolve_engine_v2_runtime_calendar_end(cfg: object) -> str:
    end_time = str(cfg.backtest.end_time)
    extension_days = 1
    trade_dates = _resolve_engine_v2_runtime_calendar_days(cfg, extension_days=extension_days)
    if not trade_dates:
        return end_time
    end_ts = pd.to_datetime(end_time, errors="raise").normalize()
    future_dates = [day for day in trade_dates if day > end_ts]
    if not future_dates:
        return end_ts.strftime("%Y%m%d")
    index = min(extension_days - 1, len(future_dates) - 1)
    return pd.Timestamp(future_dates[index]).strftime("%Y%m%d")


def _resolve_engine_v2_runtime_calendar_days(
    cfg: object,
    *,
    extension_days: int,
) -> tuple[pd.Timestamp, ...]:
    end_ts = pd.to_datetime(str(cfg.backtest.end_time), errors="raise").normalize()
    calendar_span_days = max(30, int(extension_days) * 3 + 30)
    calendar_end = (end_ts + pd.Timedelta(days=calendar_span_days)).strftime("%Y%m%d")
    try:
        days = get_trade_days_cached(
            str(cfg.backtest.end_time),
            calendar_end,
            cfg=cfg,
        )
    except Exception as exc:
        raise ConfigurationError(f"Engine V2 failed to resolve execution calendar end: {exc}") from exc
    return tuple(pd.Timestamp(day).normalize() for day in days)


def _with_engine_v2_required_daily_fields(
    cfg: object,
    *,
    spec: object | None = None,
    rule_profile: object | None = None,
) -> object:
    from dataclasses import replace

    required_fields = _engine_v2_required_price_daily_fields(spec=spec, rule_profile=rule_profile)
    current = tuple(getattr(getattr(cfg, "mysql", None), "daily_fields", ()) or ())
    merged = tuple(dict.fromkeys((*current, *required_fields)))
    if merged == current:
        return cfg
    return replace(cfg, mysql=replace(cfg.mysql, daily_fields=merged))


def _engine_v2_required_price_daily_fields(
    *,
    spec: object | None,
    rule_profile: object | None = None,
) -> tuple[str, ...]:
    default_columns = ("trade_date", "stock_code", "open", "high", "low", "close", "volume")
    price_columns = tuple(getattr(spec, "price_columns", ()) or default_columns)
    compatibility = dict(getattr(rule_profile, "compatibility", {}) or {})
    rule_price_columns = tuple(compatibility.get("required_price_columns", ()) or ())
    base = {"trade_date", "stock_code", "open", "high", "low", "close"}
    required: list[str] = []
    seen: set[str] = set()
    for raw in (*price_columns, *rule_price_columns, "volume"):
        col = str(raw).strip()
        if not col:
            continue
        normalized = "volume" if col.lower() in {"volume", "vol"} else col
        key = normalized.lower()
        if key in base or key in seen:
            continue
        seen.add(key)
        required.append(normalized)
    return tuple(required)


def _trade_dates_from_price_frames(price_frames: Mapping[str, pd.DataFrame]) -> tuple[str, ...]:
    dates: set[str] = set()
    for _, frame in sorted(price_frames.items(), key=lambda item: str(item[0]).casefold()):
        if "trade_date" not in frame.columns:
            continue
        trade_dates = pd.to_datetime(frame["trade_date"], errors="raise")
        dates.update(pd.Timestamp(value).strftime("%Y-%m-%d") for value in trade_dates)
    if not dates:
        raise DataSourceError("Engine V2 could not resolve non-empty trade dates.")
    return tuple(sorted(dates, key=str.casefold))


def _normalize_engine_v2_symbol(value: object) -> str:
    return str(value or "").strip().upper()


def _engine_v2_local_price_env_enabled() -> bool:
    return bool(str(os.environ.get("LOCAL_DATA_DIR") or os.environ.get("SAMPLE_DATA_DIR") or "").strip())


def _normalize_date(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        raise ConfigurationError("Engine V2 date value must be non-empty.")
    if text.isdigit() and len(text) == 8:
        return pd.Timestamp(pd.to_datetime(text, format="%Y%m%d", errors="raise")).strftime("%Y-%m-%d")
    return pd.Timestamp(text).strftime("%Y-%m-%d")


def _normalize_v2_sell_timing(value: object) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in {"next_open", "signal_close"}:
        return normalized
    return "next_open"


def _enabled_commission_rate(cfg: object) -> float:
    if not bool(getattr(cfg.transaction_cost, "enable", False)):
        return 0.0
    return float(getattr(cfg.transaction_cost, "commission_rate", 0.0) or 0.0)


def _enabled_min_commission(cfg: object) -> float:
    if not bool(getattr(cfg.transaction_cost, "enable", False)):
        return 0.0
    return float(getattr(cfg.transaction_cost, "min_commission", 0.0) or 0.0)


def _enabled_stamp_duty_rate(cfg: object) -> float:
    if not bool(getattr(cfg.transaction_cost, "enable", False)):
        return 0.0
    return float(getattr(cfg.transaction_cost, "stamp_duty_rate", 0.0) or 0.0)


def _enabled_slippage_bps(cfg: object) -> float:
    if not bool(getattr(cfg.transaction_cost, "enable", False)):
        return 0.0
    return float(getattr(cfg.transaction_cost, "slippage_bps", 0.0) or 0.0)


def _record_stage_timing(timings: dict[str, float], key: str, started_at: float) -> None:
    timings[key] = time.perf_counter() - started_at


__all__ = [
    "EngineV2SessionResult",
    "V2PriceFrameLoadResult",
    "load_engine_v2_price_frames",
    "prepare_engine_v2_price_frame",
    "resolve_engine_v2_trade_dates",
    "resolve_engine_v2_universe",
    "run_engine_v2_session",
]
