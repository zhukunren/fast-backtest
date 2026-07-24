from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_AGENT_RUNS_DIR = ROOT / "output" / "agent_runs"


def _json_safe(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def _write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_json_safe(payload), ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    return path


def _resolve_pack_run_dir(*, backtest_result: dict[str, Any], output_root: str | Path | None = None) -> Path:
    root = Path(output_root) if output_root is not None else DEFAULT_AGENT_RUNS_DIR
    run_id = str(backtest_result.get("run_id") or "").strip()
    if not run_id:
        run_id = f"manual_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    return root / run_id


def build_summary_payload(
    *,
    backtest_result: dict[str, Any],
    validation_result: dict[str, Any] | None = None,
    request: dict[str, Any] | None = None,
) -> dict[str, Any]:
    validation_result = validation_result if isinstance(validation_result, dict) else {}
    request = request if isinstance(request, dict) else {}
    return {
        "ok": bool(backtest_result.get("ok")),
        "module": backtest_result.get("module"),
        "run_id": backtest_result.get("run_id"),
        "status": backtest_result.get("status"),
        "reason": backtest_result.get("reason", ""),
        "final_net_value": backtest_result.get("final_net_value"),
        "max_drawdown": backtest_result.get("max_drawdown"),
        "signal_stock_count": backtest_result.get("signal_stock_count"),
        "trade_date_start": backtest_result.get("trade_date_start"),
        "trade_date_end": backtest_result.get("trade_date_end"),
        "stage_timings_sec": backtest_result.get("stage_timings_sec", {}),
        "validation_decision": validation_result.get("decision"),
        "request": request,
    }


def build_metrics_payload(*, backtest_result: dict[str, Any]) -> dict[str, Any]:
    return {
        "final_net_value": backtest_result.get("final_net_value"),
        "max_drawdown": backtest_result.get("max_drawdown"),
        "signal_stock_count": backtest_result.get("signal_stock_count"),
        "duration_sec": backtest_result.get("duration_sec"),
        "net_value_rows": backtest_result.get("net_value_rows"),
        "stage_timings_sec": backtest_result.get("stage_timings_sec", {}),
    }


def build_diagnostics_payload(
    *,
    backtest_result: dict[str, Any],
    validation_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    validation_result = validation_result if isinstance(validation_result, dict) else {}
    return {
        "status": backtest_result.get("status"),
        "reason": backtest_result.get("reason", ""),
        "summary_preview": backtest_result.get("summary_preview", []),
        "net_value_preview": backtest_result.get("net_value_preview", []),
        "validation_summary": validation_result.get("summary", {}),
    }


def build_validation_summary_payload(
    *,
    validation_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    validation_result = validation_result if isinstance(validation_result, dict) else {}
    return {
        "ok": bool(validation_result.get("ok")),
        "decision": validation_result.get("decision"),
        "module": validation_result.get("module"),
        "output_root": validation_result.get("output_root", ""),
        "json_report": validation_result.get("json_report", ""),
        "markdown_report": validation_result.get("markdown_report", ""),
        "summary": validation_result.get("summary", {}),
        "preflight": validation_result.get("preflight", {}),
        "identity": validation_result.get("identity", {}),
        "research_governance": validation_result.get("research_governance", {}),
    }


def build_artifacts_index_payload(
    *,
    run_dir: Path,
    backtest_result: dict[str, Any],
    validation_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    validation_result = validation_result if isinstance(validation_result, dict) else {}
    return {
        "run_dir": str(run_dir),
        "run_id": backtest_result.get("run_id"),
        "artifacts": {
            "summary_json": str(run_dir / "summary.json"),
            "metrics_json": str(run_dir / "metrics.json"),
            "diagnostics_json": str(run_dir / "diagnostics.json"),
            "validation_summary_json": str(run_dir / "validation_summary.json"),
            "artifacts_index_json": str(run_dir / "artifacts_index.json"),
            "request_json": str(run_dir / "request.json"),
            "log_path": str(backtest_result.get("log_path") or ""),
            "run_meta_dir": str(backtest_result.get("run_meta_dir") or ""),
            "validation_json_report": str(validation_result.get("json_report") or ""),
            "validation_markdown_report": str(validation_result.get("markdown_report") or ""),
        },
    }


def pack_run_result(
    *,
    backtest_result: dict[str, Any],
    validation_result: dict[str, Any] | None = None,
    request: dict[str, Any] | None = None,
    output_root: str | Path | None = None,
) -> dict[str, Any]:
    run_dir = _resolve_pack_run_dir(backtest_result=backtest_result, output_root=output_root)
    summary_payload = build_summary_payload(
        backtest_result=backtest_result,
        validation_result=validation_result,
        request=request,
    )
    metrics_payload = build_metrics_payload(backtest_result=backtest_result)
    diagnostics_payload = build_diagnostics_payload(
        backtest_result=backtest_result,
        validation_result=validation_result,
    )
    validation_payload = build_validation_summary_payload(validation_result=validation_result)
    artifacts_payload = build_artifacts_index_payload(
        run_dir=run_dir,
        backtest_result=backtest_result,
        validation_result=validation_result,
    )
    request_payload = request if isinstance(request, dict) else {}

    _write_json(run_dir / "summary.json", summary_payload)
    _write_json(run_dir / "metrics.json", metrics_payload)
    _write_json(run_dir / "diagnostics.json", diagnostics_payload)
    _write_json(run_dir / "validation_summary.json", validation_payload)
    _write_json(run_dir / "request.json", request_payload)
    _write_json(run_dir / "artifacts_index.json", artifacts_payload)

    return {
        "ok": True,
        "run_dir": str(run_dir),
        "summary_json": str(run_dir / "summary.json"),
        "metrics_json": str(run_dir / "metrics.json"),
        "diagnostics_json": str(run_dir / "diagnostics.json"),
        "validation_summary_json": str(run_dir / "validation_summary.json"),
        "request_json": str(run_dir / "request.json"),
        "artifacts_index_json": str(run_dir / "artifacts_index.json"),
    }


__all__ = [
    "DEFAULT_AGENT_RUNS_DIR",
    "build_artifacts_index_payload",
    "build_diagnostics_payload",
    "build_metrics_payload",
    "build_summary_payload",
    "build_validation_summary_payload",
    "pack_run_result",
]
