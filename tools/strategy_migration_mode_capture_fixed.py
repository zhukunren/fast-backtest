"""Fixed-rebalance branch for the S8 mode-specific capture tool."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

import pandas as pd

from backtest.orchestration import run_backtest
from backtest.signal.inputs import get_trade_days
from config import apply_config_overrides, get_config
from core.execution_policy import get_execution_policy
from strategies.api import load_strategy_descriptor
from tools.benchmark_v1_panel_native import financial_stages_from_result
from tools.strategy_migration_capture_support import (
    DEFAULT_PANEL,
    DEFAULT_STOCK_BASIC,
    DEFAULT_TRADE_CALENDAR,
    _canonical_hash,
    _records,
    _relative_path,
    _sha256,
    _source_info,
)
from tools.strategy_migration_mode_capture import (
    CONFIG_PATH,
    DEFAULT_END,
    DEFAULT_START,
    _capture_environment,
    _record_capture,
    _with_positions,
)


def _quote_path(quote_dir: Path, code: str) -> Path | None:
    from data.local_source import _resolve_local_price_path

    return _resolve_local_price_path(quote_dir.resolve(), code)


def _quote_identity(quote_dir: Path, codes: list[str]) -> dict[str, Any]:
    files: list[dict[str, Any]] = []
    for code in sorted(codes, key=str.casefold):
        path = _quote_path(quote_dir, code)
        if path is None:
            raise ValueError(
                f"blocked: fixed_rebalance quote missing for {code}; "
                "provide explicit real ETF CSV files with --quote-dir"
            )
        frame = pd.read_csv(path)
        files.append(
            {
                "code": code,
                "path": _relative_path(path),
                "sha256": _sha256(path),
                "rows": len(frame),
            }
        )
    return {
        "quote_dir": _relative_path(quote_dir),
        "files": files,
        "manifest_sha256": _canonical_hash(files),
    }


def capture_fixed_rebalance(
    output_dir: Path,
    *,
    module: str,
    quote_dir: Path | None,
    panel_path: Path = DEFAULT_PANEL,
    stock_basic_path: Path = DEFAULT_STOCK_BASIC,
    trade_calendar_path: Path = DEFAULT_TRADE_CALENDAR,
    source_path: Path | None = None,
    owner_name: str | None = None,
    config_path: Path = CONFIG_PATH,
    start: str = DEFAULT_START,
    end: str = DEFAULT_END,
) -> dict[str, Any]:
    if quote_dir is None:
        raise ValueError(
            "blocked: fixed_rebalance requires an explicit real ETF quote directory; "
            "the stock panel cannot stand in for ETF data"
        )
    quote_dir = quote_dir.resolve()
    if not quote_dir.is_dir():
        raise ValueError(f"blocked: fixed_rebalance quote directory does not exist: {quote_dir}")
    owner, resolved_source_path, load_target = _source_info(
        module,
        source_path=source_path,
        owner_name=owner_name,
    )
    source_hash = _sha256(resolved_source_path)
    resolved_config_path = config_path.resolve()
    config_hash = _sha256(resolved_config_path)
    with _capture_environment(
        data_dir=quote_dir,
        stock_basic_path=stock_basic_path,
        trade_calendar_path=trade_calendar_path,
        panel_path=panel_path,
        module=load_target,
        start=start,
        end=end,
        engine="fixed_rebalance",
    ):
        base_cfg = get_config(reload=True)
        descriptor = load_strategy_descriptor(load_target, reload_module=True)
        meta = getattr(descriptor.strategy, "STRATEGY_META", {})
        if str(meta.get("execution_mode", "panel")).casefold() != "fixed_rebalance":
            raise ValueError(f"mode mismatch: {owner} is not a fixed-rebalance strategy")
        weights = meta.get("target_weights")
        if not isinstance(weights, Mapping) or not weights:
            raise ValueError("fixed-rebalance strategy has no target_weights mapping")
        normalized_weights = {
            str(code).strip().upper(): float(weight)
            for code, weight in weights.items()
        }
        quote_identity = _quote_identity(quote_dir, list(normalized_weights))
        overrides = {
            "portfolio.engine": "fixed_rebalance",
            "fixed_rebalance.target_weights": json.dumps(
                normalized_weights,
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
            ),
            "fixed_rebalance.symbol_type": "etf",
            "fixed_rebalance.rebalance_frequency": str(meta.get("rebalance_frequency", "month_start")),
            "run.quiet": True,
            "run.plot_net_value": False,
            "run.clear_outputs": False,
        }
        cfg = apply_config_overrides(base_cfg, overrides)
        trade_days = get_trade_days(start, end, exchange=cfg.tushare.exchange or "", cfg=cfg)
        from backtest.fixed_rebalance_runner import build_target_weight_decision

        decision = build_target_weight_decision(
            cfg=cfg,
            start_time=start,
            end_time=end,
            trade_days=trade_days,
        )
        result = run_backtest(
            start,
            end,
            cfg=cfg,
            spec=None,
            execution_policy=get_execution_policy(cfg),
            risk_cfg=descriptor.risk_control,
            artifact_policy="none",
        )
        quotes = decision.quote_store.to_frame(
            columns=["trade_date", "stock_code", "open", "high", "low", "close", "volume"]
        )
        ordered_codes = sorted(normalized_weights, key=str.casefold)
        target_rows = pd.DataFrame(
            {
                "row_position": range(len(ordered_codes)),
                "stock_code": ordered_codes,
                "target_weight": [normalized_weights[code] for code in ordered_codes],
                "decision_contract": "fixed_rebalance_target_weight",
            }
        )
        first_code = ordered_codes[0]
        identity = {
            "strategy_name": owner.removesuffix(".py").replace("/", "."),
            "source_sha256": source_hash,
            "config_sha256": config_hash,
            "data_identity": {
                "quote_inputs": quote_identity,
                "calendar_sha256": _sha256(trade_calendar_path),
            },
            "window": {"start": start, "end": end},
            "calendar_identity": _sha256(trade_calendar_path),
            "universe_identity": {
                "stock_codes": ordered_codes,
                "target_weights_sha256": _canonical_hash(normalized_weights),
            },
            "sort_spec": [
                f"-{column}" if not ascending else str(column)
                for column, ascending in getattr(descriptor.spec, "sort_spec", (("fixed_rebalance", False),))
            ],
            "thresholds": {
                "target_count": len(ordered_codes),
                "rebalance_frequency": str(cfg.fixed_rebalance.rebalance_frequency),
            },
            "signal_timing": "target_weight_rebalance",
            "engine": "fixed_rebalance",
            "execution_mode": "fixed_rebalance",
            "resolved_config_overrides": overrides,
        }
        snapshot = {
            "schema_version": 1,
            "stages": {
                "features": _records(target_rows),
                "market": _records(_with_positions(quotes)),
                "raw_signal": [
                    {
                        "row_position": 0,
                        "stock_code": first_code,
                        "stage_status": "not_applicable",
                        "signal_contract": "fixed_rebalance_no_raw_signal",
                    }
                ],
                "topn": [
                    {
                        "row_position": 0,
                        "stock_code": first_code,
                        "stage_status": "not_applicable",
                        "selection_contract": "fixed_rebalance_no_topn",
                    }
                ],
            },
        }
        financial_stages = financial_stages_from_result(result)
    return _record_capture(
        output_dir,
        owner=owner,
        config_path=resolved_config_path,
        source_hash=source_hash,
        config_hash=config_hash,
        identity=identity,
        snapshot=snapshot,
        financial_stages=financial_stages,
    ) | {"data_profile": "explicit_etf_quotes_fixed_rebalance"}


__all__ = ["_quote_identity", "capture_fixed_rebalance"]
