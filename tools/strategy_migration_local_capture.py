"""Capture a stock-local owner against an explicit real Parquet panel slice."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.context import create_backtest_context
from backtest.engine_batch import run_backtest_all_stocks
from backtest.orchestration import run_backtest
from backtest.panel_native import build_selection
from backtest.panel_native.filters import resolve_index_timing_mask
from config import get_config
from core.execution_policy import get_execution_policy
from runtime_lifecycle.reset import reset_runtime_state
from strategies.api import load_strategy_descriptor
from data.timing_readers import create_board_member_cache
from tools.benchmark_v1_financial_digest import write_financial_snapshot
from tools.benchmark_v1_panel_native import financial_stages_from_result
from tools.strategy_migration_capture_support import (
    AVAILABLE_PANEL_FIELDS,
    DEFAULT_PANEL,
    DEFAULT_STOCK_BASIC,
    DEFAULT_TRADE_CALENDAR,
    ROOT,
    _canonical_hash,
    _config_setting,
    _load_manifest,
    _market_output_names,
    _prepare_auxiliary_data,
    _read_trade_days,
    _records,
    _sha256,
    _source_info,
    _unsupported_spec,
    _validate_slice,
)
from tools.strategy_migration_capture_support import _module_info as _module_info_impl
from tools.strategy_migration_digest import freeze_snapshot
from tools.strategy_migration_evidence import record_evidence
from tools.strategy_migration_matrix import _write_json


_module_info = _module_info_impl


def _prepare_panel_inputs(
    descriptor: object,
    *,
    module: str,
    panel_path: Path,
    stock_codes: tuple[str, ...],
    stock_basic_path: Path,
    trade_calendar_path: Path,
    auxiliary_data_dir: Path | None,
    board_member_path: Path | None,
    allow_index: bool,
    start: str,
    end: str,
) -> tuple[tuple[str, ...], pd.DatetimeIndex, object | None, dict[str, Any] | None]:
    if allow_index and auxiliary_data_dir is None:
        raise ValueError("allow_index requires auxiliary_data_dir")
    board_member_cache = None
    board_member_identity: dict[str, Any] | None = None
    if board_member_path is not None:
        board_member_path = board_member_path.resolve()
        if not board_member_path.is_file():
            raise ValueError(f"board member snapshot does not exist: {board_member_path}")
        member_payload = json.loads(board_member_path.read_text(encoding="utf-8"))
        if not isinstance(member_payload, dict) or not member_payload:
            raise ValueError("board member snapshot must be a non-empty JSON object")
        board_member_cache = create_board_member_cache(member_path=board_member_path)
        board_member_identity = {
            "sha256": _sha256(board_member_path),
            "content_sha256": _canonical_hash(member_payload),
            "board_count": len(member_payload),
        }
    unsupported = _unsupported_spec(
        descriptor,
        allow_index=allow_index,
        board_member_path=board_member_path,
    )
    required = tuple(getattr(descriptor.spec, "price_columns", ()))
    missing_fields = sorted(set(required) - AVAILABLE_PANEL_FIELDS, key=str.casefold)
    if missing_fields:
        unsupported.append(f"required_fields:{missing_fields}")
    if unsupported:
        raise ValueError(f"unsupported_on_local_panel: {module}: {unsupported}")
    _validate_slice(
        panel_path,
        stock_codes=stock_codes,
        start=start,
        end=end,
        required_fields=required,
    )
    trade_days = _read_trade_days(trade_calendar_path, start, end)
    if trade_days.empty:
        raise ValueError("local trade calendar slice is empty")
    return required, trade_days, board_member_cache, board_member_identity


def _apply_timing_filters(batch: object, *, descriptor: object, context: object, cfg: object) -> object | None:
    if bool(getattr(descriptor.spec, "use_index_timing", False)):
        timing_mask = resolve_index_timing_mask(
            batch.price_panel,
            batch.column_store,
            strategy=descriptor.strategy,
            cfg=cfg,
            timing_cache=context.timing_cache,
        )
        if "time_ok" not in batch.column_store.names:
            batch.column_store.register("time_ok", timing_mask, owner="framework_timing")
    if not bool(
        getattr(descriptor.spec, "use_board_timing", False)
        or getattr(descriptor.spec, "require_board_member", False)
    ):
        return None
    from backtest.panel_native.filters import resolve_board_keep_mask

    return resolve_board_keep_mask(
        batch.price_panel,
        batch.column_store,
        spec=descriptor.spec,
        strategy=descriptor.strategy,
        cfg=cfg,
        board_time_cache=context.board_time_cache,
        board_member_cache=context.board_member_cache,
    )


def capture_local_panel(
    output_dir: Path,
    *,
    module: str,
    panel_path: Path = DEFAULT_PANEL,
    stock_basic_path: Path = DEFAULT_STOCK_BASIC,
    trade_calendar_path: Path = DEFAULT_TRADE_CALENDAR,
    auxiliary_data_dir: Path | None = None,
    allow_index: bool = False,
    board_member_path: Path | None = None,
    source_path: Path | None = None,
    owner_name: str | None = None,
    config_path: Path | None = None,
    stock_codes: tuple[str, ...],
    start: str,
    end: str,
) -> dict[str, Any]:
    output_dir = output_dir.resolve()
    panel_path = panel_path.resolve()
    stock_basic_path = stock_basic_path.resolve()
    trade_calendar_path = trade_calendar_path.resolve()
    auxiliary_data_dir = _prepare_auxiliary_data(
        auxiliary_data_dir,
        stock_basic_path=stock_basic_path,
        trade_calendar_path=trade_calendar_path,
    )
    owner, resolved_source_path, load_target = _source_info(
        module,
        source_path=source_path,
        owner_name=owner_name,
    )
    resolved_config_path = (config_path or (ROOT / "config" / "config.ini")).resolve()
    manifest = _load_manifest(panel_path)
    previous = {key: os.environ.get(key) for key in (
        "LOCAL_DATA_DIR", "SAMPLE_DATA_DIR", "STOCK_BASIC_PATH", "TRADE_CALENDAR_PATH", "PRICE_PANEL_PATH",
        "PRICE_PANEL_SOURCE", "STRATEGY_MODULE", "START_TIME", "END_TIME", "PORTFOLIO_ENGINE",
        "OFFSET_DAYS", "RUN_QUIET", "CLEAR_OUTPUTS", "CLEAR_ALL_TABLES", "PLOT_NET_VALUE",
    )}
    env = {
        "LOCAL_DATA_DIR": str((auxiliary_data_dir or panel_path.parent).resolve()),
        "SAMPLE_DATA_DIR": str((auxiliary_data_dir or panel_path.parent).resolve()),
        "STOCK_BASIC_PATH": str(stock_basic_path),
        "TRADE_CALENDAR_PATH": str(trade_calendar_path),
        "PRICE_PANEL_PATH": str(panel_path),
        "PRICE_PANEL_SOURCE": "parquet",
        "STRATEGY_MODULE": load_target,
        "START_TIME": start,
        "END_TIME": end,
        "PORTFOLIO_ENGINE": _config_setting(resolved_config_path, "portfolio", "engine", "legacy"),
        "OFFSET_DAYS": "0",
        "RUN_QUIET": "1",
        "CLEAR_OUTPUTS": "0",
        "CLEAR_ALL_TABLES": "0",
        "PLOT_NET_VALUE": "0",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    for key, value in env.items():
        os.environ[key] = value
    try:
        cfg = get_config(reload=True)
        descriptor = load_strategy_descriptor(load_target, reload_module=True)
        required, trade_days, board_member_cache, board_member_identity = _prepare_panel_inputs(
            descriptor,
            module=module,
            panel_path=panel_path,
            stock_codes=stock_codes,
            stock_basic_path=stock_basic_path,
            trade_calendar_path=trade_calendar_path,
            auxiliary_data_dir=auxiliary_data_dir,
            board_member_path=board_member_path,
            allow_index=allow_index,
            start=start,
            end=end,
        )
        source_hash = _sha256(resolved_source_path)
        config_hash = _sha256(resolved_config_path)
        execution_policy = get_execution_policy(cfg)
        context = create_backtest_context(
            cfg=cfg,
            spec=descriptor.spec,
            execution_policy=execution_policy,
            risk_cfg=descriptor.risk_control,
            artifact_policy="none",
            stock_code_list=stock_codes,
            strategy=descriptor.strategy,
            strategy_descriptor=descriptor,
            board_member_cache=board_member_cache,
        )
        batch = run_backtest_all_stocks(
            start,
            end,
            execution_policy=execution_policy,
            compute_metrics_override=False,
            ctx=context,
        )
        board_keep_mask = _apply_timing_filters(
            batch,
            descriptor=descriptor,
            context=context,
            cfg=cfg,
        )
        quotes = batch.price_panel.quote_store(batch.column_store.columns)
        market_names = _market_output_names(descriptor.spec)
        if bool(getattr(descriptor.spec, "use_index_timing", False)):
            market_names.add("time_ok")
        feature_names = [name for name in batch.column_store.names if name not in market_names]
        feature_columns = ["trade_date", "stock_code", *feature_names]
        feature_frame = quotes.to_frame(columns=feature_columns)
        raw_frame = quotes.to_frame(columns=["trade_date", "stock_code", *batch.column_store.names])
        raw_frame["buy_raw"] = batch.buy_raw
        raw_frame["sell_raw"] = batch.sell_raw
        selection = build_selection(
            batch.price_panel,
            batch.column_store,
            buy_raw=batch.buy_raw,
            sell_raw=batch.sell_raw,
            spec=descriptor.spec,
            cfg=cfg,
            execution_policy=execution_policy,
            start_eval=pd.to_datetime(start, format="%Y%m%d"),
            end_eval=pd.to_datetime(end, format="%Y%m%d"),
            trade_days=trade_days,
            board_keep_mask=board_keep_mask,
        )
        top_columns = ["trade_date", "stock_code"] + [column for column, _ in descriptor.spec.sort_spec]
        top_columns = list(dict.fromkeys(top_columns))
        top_frame = quotes.to_frame(rows=selection.candidate_rows, columns=top_columns)
        candidate_rows = set(int(value) for value in selection.candidate_rows.tolist())
        selected_rows = set(int(value) for value in selection.selected_rows.tolist())
        top_frame["row_position"] = selection.candidate_rows
        top_frame["candidate"] = [int(value) in candidate_rows for value in selection.candidate_rows.tolist()]
        top_frame["selected"] = [int(value) in selected_rows for value in selection.candidate_rows.tolist()]
        auxiliary_identity: dict[str, Any] | None = None
        if auxiliary_data_dir is not None:
            auxiliary_manifest_path = auxiliary_data_dir.resolve() / "index_manifest.json"
            if not auxiliary_manifest_path.is_file():
                raise ValueError(f"auxiliary index manifest missing: {auxiliary_manifest_path}")
            auxiliary_identity = {
                "manifest_sha256": _sha256(auxiliary_manifest_path),
                "manifest": json.loads(auxiliary_manifest_path.read_text(encoding="utf-8")),
            }
        identity = {
            "strategy_name": owner.removesuffix(".py").replace("/", "."),
            "source_sha256": source_hash,
            "config_sha256": config_hash,
            "data_identity": {
                "dataset_id": manifest["dataset_id"],
                "panel_sha256": manifest["file_sha256"],
                "manifest_sha256": manifest["canonical_manifest_sha256"],
            },
            "window": {"start": start, "end": end},
            "calendar_identity": _sha256(trade_calendar_path),
            "universe_identity": {
                "stock_basic_sha256": _sha256(stock_basic_path),
                "stock_codes": list(stock_codes),
                "stock_code_list_sha256": _canonical_hash(list(stock_codes)),
            },
            "sort_spec": [
                (f"-{column}" if not ascending else str(column))
                for column, ascending in descriptor.spec.sort_spec
            ],
            "thresholds": {
                "top_n": int(descriptor.spec.top_n),
                "portfolio_num_j": int(descriptor.spec.portfolio_num_j),
                "portfolio_num_i": int(descriptor.spec.portfolio_num_i),
            },
            "signal_timing": "after_close_next_open",
            "engine": "legacy",
        }
        if auxiliary_identity is not None:
            identity["data_identity"]["auxiliary_index"] = auxiliary_identity
        if board_member_identity is not None:
            identity["data_identity"]["board_member_snapshot"] = board_member_identity
        snapshot_path = output_dir / "stage_snapshot.json"
        _write_json(
            snapshot_path,
            {
                "schema_version": 1,
                "identity": identity,
                "stages": {
                    "features": _records(feature_frame),
                    "market": _records(
                        quotes.to_frame(columns=["trade_date", "stock_code", *sorted(market_names, key=str.casefold)])
                    ),
                    "raw_signal": _records(raw_frame),
                    "topn": _records(top_frame),
                },
            },
        )
        reset_runtime_state(clear_strategy_cache=True)
        result = run_backtest(
            start,
            end,
            cfg=cfg,
            spec=descriptor.spec,
            execution_policy=execution_policy,
            risk_cfg=descriptor.risk_control,
            artifact_policy="full",
            stock_code_list=stock_codes,
            strategy=descriptor.strategy,
            strategy_descriptor=descriptor,
            board_member_cache=board_member_cache,
        )
        stage_dir = output_dir / "stage_evidence"
        stage_manifest = freeze_snapshot(snapshot_path, stage_dir)
        financial_dir = output_dir / "financial_evidence"
        financial_manifest = write_financial_snapshot(financial_stages_from_result(result), financial_dir)
        owner_matrix = output_dir / "owner_matrix.json"
        _write_json(
            owner_matrix,
            {
                "schema_version": 1,
                "kind": "strategy_migration_matrix",
                "run_identity": {"scope": "per_owner"},
                "owners": [{
                    "owner": owner,
                    "source_path": owner,
                    "config_path": str(resolved_config_path.relative_to(ROOT)).replace("\\", "/"),
                    "source_sha256": source_hash,
                    "config_sha256": config_hash,
                    "run_identity": identity,
                    "migration_status": "pending",
                    "stage_digest": None,
                    "financial_digest": None,
                }],
            },
        )
        captured_matrix = output_dir / "captured_matrix.json"
        captured = record_evidence(
            owner_matrix,
            owner_name=owner,
            stage_manifest_path=stage_dir / "manifest.json",
            financial_manifest_path=financial_dir / "manifest.json",
            output_path=captured_matrix,
        )
        return {
            "owner": owner,
            "status": captured["owners"][0]["migration_status"],
            "stage_overall_digest": stage_manifest["overall_digest"],
            "financial_digest": financial_manifest["digest"],
            "captured_matrix": str(captured_matrix),
            "equivalent": False,
            "data_profile": "local_panel",
        }
    finally:
        reset_runtime_state(clear_strategy_cache=True)
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        get_config(reload=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture one stock-local owner against a real Parquet panel slice.")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--module", required=True)
    parser.add_argument("--source-path", type=Path)
    parser.add_argument("--owner")
    parser.add_argument("--config-path", type=Path)
    parser.add_argument("--panel-path", type=Path, default=DEFAULT_PANEL)
    parser.add_argument("--stock-basic", type=Path, default=DEFAULT_STOCK_BASIC)
    parser.add_argument("--trade-calendar", type=Path, default=DEFAULT_TRADE_CALENDAR)
    parser.add_argument("--auxiliary-data-dir", type=Path)
    parser.add_argument("--allow-index", action="store_true")
    parser.add_argument("--board-member-path", type=Path)
    parser.add_argument("--stock-codes", required=True, help="Comma-separated explicit stock codes.")
    parser.add_argument("--start", default="20250102")
    parser.add_argument("--end", default="20250331")
    args = parser.parse_args(argv)
    try:
        codes = tuple(sorted({item.strip().upper() for item in args.stock_codes.split(",") if item.strip()}, key=str.casefold))
        if not codes:
            raise ValueError("stock-codes must be non-empty")
        print(json.dumps(capture_local_panel(
            args.output_dir,
            module=args.module,
            panel_path=args.panel_path,
            stock_basic_path=args.stock_basic,
            trade_calendar_path=args.trade_calendar,
            auxiliary_data_dir=args.auxiliary_data_dir,
            allow_index=args.allow_index,
            board_member_path=args.board_member_path,
            source_path=args.source_path,
            owner_name=args.owner,
            config_path=args.config_path,
            stock_codes=codes,
            start=args.start,
            end=args.end,
        ), ensure_ascii=True, sort_keys=True, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["capture_local_panel", "main"]
