"""Capture S8 evidence for the V1 single and fixed-rebalance contracts."""
from __future__ import annotations

import argparse
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.engine_one_stock import backtest_one_stock
from config import get_config
from core.execution_policy import get_execution_policy
from runtime_lifecycle.reset import reset_runtime_state
from strategies.api import load_strategy_descriptor
from tools.benchmark_v1_financial_digest import write_financial_snapshot
from tools.strategy_migration_digest import freeze_snapshot
from tools.strategy_migration_capture_support import (
    DEFAULT_PANEL,
    DEFAULT_STOCK_BASIC,
    DEFAULT_TRADE_CALENDAR,
    _canonical_hash,
    _load_manifest,
    _records,
    _relative_path,
    _sha256,
    _source_info,
)
from tools.strategy_migration_matrix import _write_json
from tools.strategy_migration_evidence import record_evidence


CONFIG_PATH = ROOT / "config" / "config.ini"
DEFAULT_START = "20250102"
DEFAULT_END = "20250331"
_ENV_KEYS = (
    "LOCAL_DATA_DIR",
    "SAMPLE_DATA_DIR",
    "STOCK_BASIC_PATH",
    "TRADE_CALENDAR_PATH",
    "PRICE_PANEL_PATH",
    "PRICE_PANEL_SOURCE",
    "STRATEGY_MODULE",
    "START_TIME",
    "END_TIME",
    "PORTFOLIO_ENGINE",
    "OFFSET_DAYS",
    "RUN_QUIET",
    "CLEAR_OUTPUTS",
    "CLEAR_ALL_TABLES",
    "PLOT_NET_VALUE",
)


def _with_positions(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.reset_index(drop=True).copy()
    out.insert(0, "row_position", range(len(out)))
    return out


def _read_single_panel(
    panel_path: Path,
    *,
    stock_code: str,
    start: str,
    end: str,
) -> pd.DataFrame:
    read_start = (pd.to_datetime(start, format="%Y%m%d") - pd.Timedelta(days=900)).strftime("%Y%m%d")
    frame = pd.read_parquet(
        panel_path,
        columns=["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
        filters=[
            ("trade_date", ">=", pd.to_datetime(read_start, format="%Y%m%d")),
            ("trade_date", "<=", pd.to_datetime(end, format="%Y%m%d")),
            ("stock_code", "in", [stock_code]),
        ],
    )
    if frame.empty:
        raise ValueError(f"single capture panel slice is empty: {stock_code}")
    frame["stock_code"] = frame["stock_code"].astype(str).str.strip().str.upper()
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="raise").dt.normalize()
    frame = frame.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    if frame.duplicated(["stock_code", "trade_date"]).any():
        raise ValueError("single capture panel slice contains duplicate keys")
    required = ["open", "high", "low", "close", "volume"]
    missing = [column for column in required if frame[column].isna().any()]
    if missing:
        raise ValueError(f"single capture panel slice has missing fields: {missing}")
    return frame


def _single_identity(
    *,
    owner: str,
    source_hash: str,
    config_hash: str,
    panel_path: Path,
    stock_basic_path: Path,
    trade_calendar_path: Path,
    stock_code: str,
    start: str,
    end: str,
    descriptor: object,
    read_frame: pd.DataFrame,
    execution_policy: object,
) -> dict[str, Any]:
    manifest = _load_manifest(panel_path)
    return {
        "strategy_name": owner.removesuffix(".py").replace("/", "."),
        "source_sha256": source_hash,
        "config_sha256": config_hash,
        "data_identity": {
            "dataset_id": manifest["dataset_id"],
            "panel_sha256": manifest["file_sha256"],
            "manifest_sha256": manifest["canonical_manifest_sha256"],
        },
        "window": {
            "start": start,
            "end": end,
            "read_start": pd.Timestamp(read_frame["trade_date"].min()).strftime("%Y%m%d"),
            "read_end": pd.Timestamp(read_frame["trade_date"].max()).strftime("%Y%m%d"),
        },
        "calendar_identity": _sha256(trade_calendar_path),
        "universe_identity": {
            "stock_basic_sha256": _sha256(stock_basic_path),
            "stock_codes": [stock_code],
            "stock_code_list_sha256": _canonical_hash([stock_code]),
        },
        "sort_spec": [
            f"-{column}" if not ascending else str(column)
            for column, ascending in getattr(descriptor.spec, "sort_spec", (("score", False),))
        ],
        "thresholds": {
            "top_n": int(getattr(descriptor.spec, "top_n", 0)),
            "portfolio_num_j": int(getattr(descriptor.spec, "portfolio_num_j", 0)),
            "portfolio_num_i": int(getattr(descriptor.spec, "portfolio_num_i", 0)),
        },
        "signal_timing": (
            f"single:{getattr(execution_policy, 'buy_timing', '')}/"
            f"{getattr(execution_policy, 'sell_timing', '')}"
        ),
        "engine": "single",
        "execution_mode": "single",
    }


def _single_snapshot(frame: pd.DataFrame, built: pd.DataFrame) -> dict[str, Any]:
    raw_columns = [
        "trade_date",
        "stock_code",
        "buy_signal_raw",
        "sell_signal_raw",
        "buy_signal",
        "sell_signal",
        "direction",
        "signal",
        "position",
        "score",
    ]
    raw_columns = [column for column in raw_columns if column in built.columns]
    feature_columns = [
        column
        for column in built.columns
        if column not in {
            "buy_signal_raw",
            "sell_signal_raw",
            "buy_signal",
            "sell_signal",
            "direction",
            "signal",
            "position",
        }
    ]
    topn_marker = {
        "row_position": 0,
        "stock_code": str(frame["stock_code"].iloc[0]),
        "stage_status": "not_applicable",
        "selection_contract": "single_stock_no_topn",
    }
    return {
        "schema_version": 1,
        "stages": {
            "features": _records(_with_positions(built.loc[:, feature_columns])),
            "market": _records(_with_positions(frame)),
            "raw_signal": _records(_with_positions(built.loc[:, raw_columns])),
            "topn": [topn_marker],
        },
    }


def _stable_single_result(payload: object) -> dict[str, object]:
    if not isinstance(payload, dict):
        return {"result": payload}
    stable: dict[str, object] = {}
    for key, value in payload.items():
        if str(key).startswith("_t"):
            continue
        if key == "summary" and isinstance(value, dict):
            stable["summary"] = {
                name: item
                for name, item in value.items()
                if not str(name).startswith("_t")
            }
        else:
            stable[str(key)] = value
    return stable


@contextmanager
def _capture_environment(
    *,
    data_dir: Path,
    stock_basic_path: Path,
    trade_calendar_path: Path,
    panel_path: Path,
    module: str,
    start: str,
    end: str,
    engine: str,
) -> Iterator[None]:
    previous = {key: os.environ.get(key) for key in _ENV_KEYS}
    values = {
        "LOCAL_DATA_DIR": str(data_dir.resolve()),
        "SAMPLE_DATA_DIR": str(data_dir.resolve()),
        "STOCK_BASIC_PATH": str(stock_basic_path.resolve()),
        "TRADE_CALENDAR_PATH": str(trade_calendar_path.resolve()),
        "PRICE_PANEL_PATH": str(panel_path.resolve()),
        "PRICE_PANEL_SOURCE": "parquet",
        "STRATEGY_MODULE": module,
        "START_TIME": start,
        "END_TIME": end,
        "PORTFOLIO_ENGINE": engine,
        "OFFSET_DAYS": "250",
        "RUN_QUIET": "1",
        "CLEAR_OUTPUTS": "0",
        "CLEAR_ALL_TABLES": "0",
        "PLOT_NET_VALUE": "0",
    }
    for key, value in values.items():
        os.environ[key] = value
    try:
        yield
    finally:
        reset_runtime_state(clear_strategy_cache=True)
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        get_config(reload=True)


def _write_owner_matrix(
    output_dir: Path,
    *,
    owner: str,
    config_path: Path,
    source_hash: str,
    config_hash: str,
    identity: dict[str, Any],
) -> Path:
    matrix_path = output_dir / "owner_matrix.json"
    _write_json(
        matrix_path,
        {
            "schema_version": 1,
            "kind": "strategy_migration_matrix",
            "run_identity": {"scope": "per_owner"},
            "owners": [
                {
                    "owner": owner,
                    "source_path": owner,
                    "config_path": _relative_path(config_path),
                    "source_sha256": source_hash,
                    "config_sha256": config_hash,
                    "run_identity": identity,
                    "migration_status": "pending",
                    "stage_digest": None,
                    "financial_digest": None,
                }
            ],
        },
    )
    return matrix_path


def _record_capture(
    output_dir: Path,
    *,
    owner: str,
    config_path: Path,
    source_hash: str,
    config_hash: str,
    identity: dict[str, Any],
    snapshot: dict[str, Any],
    financial_stages: dict[str, object],
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    snapshot_path = output_dir / "stage_snapshot.json"
    _write_json(snapshot_path, {**snapshot, "identity": identity})
    stage_dir = output_dir / "stage_evidence"
    stage_manifest = freeze_snapshot(snapshot_path, stage_dir)
    financial_dir = output_dir / "financial_evidence"
    financial_manifest = write_financial_snapshot(financial_stages, financial_dir)
    matrix_path = _write_owner_matrix(
        output_dir,
        owner=owner,
        config_path=config_path,
        source_hash=source_hash,
        config_hash=config_hash,
        identity=identity,
    )
    captured_matrix = output_dir / "captured_matrix.json"
    captured = record_evidence(
        matrix_path,
        owner_name=owner,
        stage_manifest_path=stage_dir / "manifest.json",
        financial_manifest_path=financial_dir / "manifest.json",
        output_path=captured_matrix,
    )
    return {
        "owner": owner,
        "status": next(item for item in captured["owners"] if item["owner"] == owner)["migration_status"],
        "stage_overall_digest": stage_manifest["overall_digest"],
        "financial_digest": financial_manifest["digest"],
        "captured_matrix": str(captured_matrix),
        "equivalent": False,
    }


def capture_single_stock(
    output_dir: Path,
    *,
    module: str,
    stock_code: str,
    panel_path: Path = DEFAULT_PANEL,
    stock_basic_path: Path = DEFAULT_STOCK_BASIC,
    trade_calendar_path: Path = DEFAULT_TRADE_CALENDAR,
    source_path: Path | None = None,
    owner_name: str | None = None,
    config_path: Path = CONFIG_PATH,
    start: str = DEFAULT_START,
    end: str = DEFAULT_END,
) -> dict[str, Any]:
    output_dir = output_dir.resolve()
    panel_path = panel_path.resolve()
    stock_basic_path = stock_basic_path.resolve()
    trade_calendar_path = trade_calendar_path.resolve()
    owner, resolved_source_path, load_target = _source_info(
        module,
        source_path=source_path,
        owner_name=owner_name,
    )
    frame = _read_single_panel(
        panel_path,
        stock_code=str(stock_code).strip().upper(),
        start=start,
        end=end,
    )
    source_hash = _sha256(resolved_source_path)
    resolved_config_path = config_path.resolve()
    config_hash = _sha256(resolved_config_path)
    with _capture_environment(
        data_dir=panel_path.parent,
        stock_basic_path=stock_basic_path,
        trade_calendar_path=trade_calendar_path,
        panel_path=panel_path,
        module=load_target,
        start=start,
        end=end,
        engine="legacy",
    ):
        cfg = get_config(reload=True)
        descriptor = load_strategy_descriptor(load_target, reload_module=True)
        if str(getattr(descriptor.strategy, "STRATEGY_META", {}).get("execution_mode", "panel")).casefold() != "single":
            raise ValueError(f"mode mismatch: {owner} is not a single strategy")
        execution_policy = get_execution_policy(cfg)
        built = descriptor.strategy.build_single_signals(frame.copy())
        if not isinstance(built, pd.DataFrame) or len(built) != len(frame):
            raise ValueError("single strategy output must preserve the complete input row space")
        built["trade_date"] = pd.to_datetime(built["trade_date"], errors="raise").dt.normalize()
        built["stock_code"] = built["stock_code"].astype(str).str.strip().str.upper()
        built = built.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        payload = backtest_one_stock(
            str(stock_code).strip().upper(),
            start,
            end,
            strategy=descriptor.strategy,
            compute_metrics=True,
            return_payload=True,
            return_status=True,
            execution_policy=execution_policy,
            strategy_module_name=load_target,
            cfg=cfg,
            spec=descriptor.spec,
            price_cache={str(stock_code).strip().upper(): frame.copy()},
            include_detail_outputs=True,
            write_outputs=False,
        )
        identity = _single_identity(
            owner=owner,
            source_hash=source_hash,
            config_hash=config_hash,
            panel_path=panel_path,
            stock_basic_path=stock_basic_path,
            trade_calendar_path=trade_calendar_path,
            stock_code=str(stock_code).strip().upper(),
            start=start,
            end=end,
            descriptor=descriptor,
            read_frame=frame,
            execution_policy=execution_policy,
        )
        snapshot = _single_snapshot(frame, built)
        financial_stages = {
            "mode": "single",
            "result": _stable_single_result(payload),
            "input_price": frame,
        }
    return _record_capture(
        output_dir,
        owner=owner,
        config_path=resolved_config_path,
        source_hash=source_hash,
        config_hash=config_hash,
        identity=identity,
        snapshot=snapshot,
        financial_stages=financial_stages,
    ) | {"data_profile": "local_panel_single"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture mode-specific S8 evidence for V1 owners.")
    parser.add_argument("--mode", required=True, choices=("single", "fixed_rebalance"))
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--module", required=True)
    parser.add_argument("--stock-code")
    parser.add_argument("--quote-dir", type=Path)
    parser.add_argument("--source-path", type=Path)
    parser.add_argument("--owner")
    parser.add_argument("--config-path", type=Path, default=CONFIG_PATH)
    parser.add_argument("--panel-path", type=Path, default=DEFAULT_PANEL)
    parser.add_argument("--stock-basic", type=Path, default=DEFAULT_STOCK_BASIC)
    parser.add_argument("--trade-calendar", type=Path, default=DEFAULT_TRADE_CALENDAR)
    parser.add_argument("--start", default=DEFAULT_START)
    parser.add_argument("--end", default=DEFAULT_END)
    args = parser.parse_args(argv)
    try:
        if args.mode == "single":
            if not args.stock_code:
                raise ValueError("--stock-code is required for single capture")
            result = capture_single_stock(
                args.output_dir,
                module=args.module,
                stock_code=args.stock_code,
                panel_path=args.panel_path,
                stock_basic_path=args.stock_basic,
                trade_calendar_path=args.trade_calendar,
                source_path=args.source_path,
                owner_name=args.owner,
                config_path=args.config_path,
                start=args.start,
                end=args.end,
            )
        else:
            from tools.strategy_migration_mode_capture_fixed import capture_fixed_rebalance

            result = capture_fixed_rebalance(
                args.output_dir,
                module=args.module,
                quote_dir=args.quote_dir,
                panel_path=args.panel_path,
                stock_basic_path=args.stock_basic,
                trade_calendar_path=args.trade_calendar,
                source_path=args.source_path,
                owner_name=args.owner,
                config_path=args.config_path,
                start=args.start,
                end=args.end,
            )
        print(json.dumps(result, ensure_ascii=True, sort_keys=True, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["capture_single_stock", "main"]
