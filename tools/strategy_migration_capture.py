"""Capture one offline V1 owner bundle for S8 evidence diagnostics."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.offline_smoke_service import (
    OFFLINE_SMOKE_STOCK_CODE,
    build_offline_smoke_panel,
    materialize_offline_smoke_data,
    offline_smoke_environment,
)
from backtest.context import create_backtest_context
from backtest.engine_batch import run_backtest_all_stocks
from backtest.orchestration import run_backtest
from backtest.panel_native import build_selection
from config import get_config
from core.execution_policy import get_execution_policy
from core.market_timing import BoardMemberCache
from runtime_lifecycle.reset import reset_runtime_state
from strategies.api import load_strategy_descriptor
from tools.benchmark_v1_panel_native import financial_stages_from_result
from tools.benchmark_v1_financial_digest import write_financial_snapshot
from tools.strategy_migration_digest import freeze_snapshot
from tools.strategy_migration_evidence import record_evidence
from tools.strategy_migration_matrix import _write_json


CONFIG_PATH = Path("config/config.ini")
START_TIME = "20250102"
END_TIME = "20250331"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical_manifest_hash(manifest: dict[str, Any]) -> str:
    stable = {
        key: value
        for key, value in manifest.items()
        if key not in {"created_at_utc", "output"}
    }
    return hashlib.sha256(
        json.dumps(stable, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    payload = json.loads(
        frame.to_json(orient="records", date_format="iso", double_precision=15)
    )
    if not isinstance(payload, list):
        raise ValueError("capture frame did not serialize to a list")
    return payload


def _identity(
    panel_path: Path,
    fixture_dir: Path,
    *,
    owner: str,
    source_sha256: str,
    config_sha256: str,
    spec: object,
) -> dict[str, Any]:
    manifest_path = panel_path.with_suffix(".manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    panel_sha256 = str(manifest["file_sha256"])
    manifest_sha256 = _canonical_manifest_hash(manifest)
    calendar_path = fixture_dir / "trade_calendar.csv"
    stock_basic_path = fixture_dir / "stock_basic.csv"
    return {
        "strategy_name": owner.removesuffix(".py").replace("/", "."),
        "source_sha256": source_sha256,
        "config_sha256": config_sha256,
        "data_identity": {
            "dataset_id": str(manifest.get("dataset_id") or f"offline_smoke:{panel_sha256}"),
            "panel_sha256": panel_sha256,
            "manifest_sha256": str(manifest.get("canonical_manifest_sha256") or manifest_sha256),
        },
        "window": {"start": START_TIME, "end": END_TIME},
        "calendar_identity": _sha256(calendar_path),
        "universe_identity": {
            "stock_basic_sha256": _sha256(stock_basic_path),
            "stock_codes": [OFFLINE_SMOKE_STOCK_CODE],
        },
        "sort_spec": [
            (f"-{column}" if not ascending else str(column))
            for column, ascending in getattr(spec, "sort_spec", (("score", False),))
        ],
        "thresholds": {
            "top_n": int(getattr(spec, "top_n", 0)),
            "portfolio_num_j": int(getattr(spec, "portfolio_num_j", 0)),
            "portfolio_num_i": int(getattr(spec, "portfolio_num_i", 0)),
        },
        "signal_timing": "after_close_next_open",
        "engine": "legacy",
    }


def capture_strategy_on_offline_smoke(
    output_dir: Path,
    *,
    module: str = "strategy_library.builtin.offline_smoke",
) -> dict[str, Any]:
    output_dir = output_dir.resolve()
    module = str(module).strip()
    module_path = Path(*module.split(".")).with_suffix(".py")
    if not module.startswith("strategy_library.") or not (ROOT / module_path).is_file():
        raise ValueError(f"offline capture requires a local strategy_library module: {module}")
    owner = module_path.as_posix()
    source_path = ROOT / module_path
    fixture_dir = output_dir / "fixture"
    panel_path = fixture_dir / "panel.parquet"
    runtime_output = output_dir / "runtime_output"
    output_dir.mkdir(parents=True, exist_ok=True)
    materialize_offline_smoke_data(fixture_dir)
    build_offline_smoke_panel(fixture_dir, panel_path)

    source_sha256 = _sha256(source_path)
    config_sha256 = _sha256(CONFIG_PATH)
    with offline_smoke_environment(
        fixture_dir,
        panel_path=panel_path,
        output_root=runtime_output,
    ):
        os.environ["STRATEGY_MODULE"] = module
        cfg = get_config(reload=True)
        descriptor = load_strategy_descriptor(cfg.strategy.module, reload_module=True)
        spec = descriptor.spec
        advanced = getattr(descriptor, "advanced", None)
        strategy_meta = getattr(descriptor.strategy, "STRATEGY_META", {})
        unsupported = [
            name
            for name, enabled in (
                ("execution_mode", str(strategy_meta.get("execution_mode", "panel")).casefold() != "panel"),
                (
                    "required_fields",
                    bool(
                        set(getattr(spec, "price_columns", ()))
                        - {"trade_date", "stock_code", "open", "high", "low", "close", "volume"}
                    ),
                ),
            )
            if enabled
        ]
        unsupported.extend(
            name
            for name, enabled in (
                ("use_index_timing", bool(getattr(spec, "use_index_timing", False))),
                ("use_board_timing", bool(getattr(spec, "use_board_timing", False))),
                ("require_board_member", bool(getattr(spec, "require_board_member", False))),
                ("use_market_features", bool(getattr(spec, "use_market_features", False))),
                (
                    "advanced_data_inputs",
                    bool(
                        advanced is not None
                        and (
                            getattr(advanced, "auxiliary_data", ())
                            or getattr(advanced, "reference_series", ())
                            or getattr(advanced, "cross_section_transforms", ())
                        )
                    ),
                ),
            )
            if enabled
        )
        if unsupported:
            raise ValueError(f"unsupported_on_fixture: {module}: {unsupported}")
        execution_policy = get_execution_policy(cfg)
        context = create_backtest_context(
            cfg=cfg,
            spec=descriptor.spec,
            execution_policy=execution_policy,
            risk_cfg=descriptor.risk_control,
            artifact_policy="none",
            stock_code_list=(OFFLINE_SMOKE_STOCK_CODE,),
            strategy=descriptor.strategy,
            strategy_descriptor=descriptor,
        )
        batch = run_backtest_all_stocks(
            START_TIME,
            END_TIME,
            execution_policy=execution_policy,
            compute_metrics_override=False,
            ctx=context,
        )
        quote_store = batch.price_panel.quote_store(batch.column_store.columns)
        base_columns = ["trade_date", "stock_code", "open", "high", "low", "close", "volume"]
        feature_frame = quote_store.to_frame(columns=[*base_columns, *batch.column_store.names])
        raw_frame = quote_store.to_frame(columns=["trade_date", "stock_code", "close", *batch.column_store.names])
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
            start_eval=pd.Timestamp(START_TIME),
            end_eval=pd.Timestamp(END_TIME),
            trade_days=pd.DatetimeIndex(batch.price_panel.index.unique_trade_dates),
        )
        positions = selection.candidate_rows
        topn_frame = quote_store.to_frame(rows=positions, columns=["trade_date", "stock_code", "close", "score"])
        candidate_set = set(int(row) for row in selection.candidate_rows.tolist())
        selected_set = set(int(row) for row in selection.selected_rows.tolist())
        topn_frame["row_position"] = positions
        topn_frame["candidate"] = [int(row) in candidate_set for row in positions.tolist()]
        topn_frame["selected"] = [int(row) in selected_set for row in positions.tolist()]

        snapshot = {
            "schema_version": 1,
            "identity": _identity(
                panel_path,
                fixture_dir,
                owner=owner,
                source_sha256=source_sha256,
                config_sha256=config_sha256,
                spec=descriptor.spec,
            ),
            "stages": {
                "features": _records(feature_frame),
                "market": _records(quote_store.to_frame(columns=["trade_date", "stock_code"])),
                "raw_signal": _records(raw_frame),
                "topn": _records(topn_frame),
            },
        }
        snapshot_path = output_dir / "stage_snapshot.json"
        _write_json(snapshot_path, snapshot)

        reset_runtime_state(clear_strategy_cache=True)
        run_result = run_backtest(
            START_TIME,
            END_TIME,
            cfg=cfg,
            spec=descriptor.spec,
            execution_policy=execution_policy,
            risk_cfg=descriptor.risk_control,
            artifact_policy="full",
            stock_code_list=(OFFLINE_SMOKE_STOCK_CODE,),
            strategy=descriptor.strategy,
            strategy_descriptor=descriptor,
            board_member_cache=BoardMemberCache({}),
        )

    stage_dir = output_dir / "stage_evidence"
    stage_manifest = freeze_snapshot(snapshot_path, stage_dir)
    financial_dir = output_dir / "financial_evidence"
    financial_manifest = write_financial_snapshot(
        financial_stages_from_result(run_result),
        financial_dir,
    )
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
                    "config_path": str(CONFIG_PATH).replace("\\", "/"),
                    "source_sha256": source_sha256,
                    "config_sha256": config_sha256,
                    "run_identity": snapshot["identity"],
                    "migration_status": "pending",
                    "stage_digest": None,
                    "financial_digest": None,
                }
            ],
        },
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


def capture_offline_smoke(output_dir: Path) -> dict[str, Any]:
    return capture_strategy_on_offline_smoke(output_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture one offline V1 owner bundle for S8 diagnostics.")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--module", default="strategy_library.builtin.offline_smoke")
    args = parser.parse_args(argv)
    try:
        print(
            json.dumps(
                capture_strategy_on_offline_smoke(args.output_dir, module=args.module),
                ensure_ascii=True,
                sort_keys=True,
                indent=2,
            )
        )
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["capture_offline_smoke", "capture_strategy_on_offline_smoke", "main"]
