"""用途:
- 按预先整理好的分组运行回归测试，减少每次手写长串 `pytest` 命令的成本。
- 当前支持 `unit`、`integration`、`e2e` 和 `all` 组合。

用法:
- 跑全部 curated 回归：`python tools/run_curated_regression.py --group all`
- 仅查看底层 pytest 命令：`python tools/run_curated_regression.py --group integration --dry-run`"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
GROUP_ORDER = ("unit", "integration", "e2e")
CURATED_GROUPS: dict[str, tuple[str, ...]] = {
    "unit": (
        "tests/test_ai_client_factory.py",
        "tests/test_application_assess_summary.py",
        "tests/test_config_validation.py",
        "tests/test_tool_entrypoints.py",
        "tests/test_web_execution.py",
        "tests/test_state_machine.py",
        "tests/test_signal_precheck.py",
        "tests/test_signal_payload_extra_columns.py",
        "tests/test_segment_contracts.py",
        "tests/test_segment_order.py",
        "tests/test_trade_return_consistency.py",
        "tests/test_net_value_positions_next_open.py",
        "tests/test_net_value_positions_close_jit.py",
        "tests/test_broker_portfolio_allocator.py",
        "tests/test_broker_slippage_cost.py",
        "tests/test_engine_metrics_summary_only.py",
        "tests/test_engine_one_stock.py",
        "tests/test_engine_helpers_copy_on_write.py",
    ),
    "integration": (
        "tests/test_strategy_validation_service.py",
        "tests/test_web_exporter.py",
        "web/tests/test_library_regressions.py",
        "tests/test_import_boundaries.py",
        "tests/test_runtime_cache_boundaries.py",
        "tests/test_application_diagnostics.py",
        "tests/test_backtest_executor_diagnostics.py",
        "tests/test_web_session_exports.py",
        "tests/test_signal_processor_topn.py",
        "tests/test_no_signals.py",
        "tests/test_trading_allocator_basic.py",
        "tests/test_topn_signal_segments.py",
        "tests/test_net_value_merge.py",
        "tests/test_broker_plan.py",
        "tests/test_broker_weighting_merge.py",
        "tests/test_broker_same_day_rebuy.py",
        "tests/test_broker_edge_regressions.py",
        "tests/test_topn_trade_segments_summary.py",
    ),
    "e2e": (
        "tests/test_offline_smoke.py",
        "tests/test_e2e_smoke_single_mode.py",
    ),
}


def _selected_groups(group: str) -> tuple[str, ...]:
    if group == "all":
        return GROUP_ORDER
    return (group,)


def build_pytest_command(group: str) -> list[str]:
    return [sys.executable, "-m", "pytest", *CURATED_GROUPS[group], "-m", group, "-q"]


def format_pytest_command(group: str) -> str:
    args = ["python", "-m", "pytest", *CURATED_GROUPS[group], "-m", group, "-q"]
    return " ".join(args)


def _write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    return path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="按预设分组运行固定快速回归测试。",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog=(
            "示例:\n"
            "  python tools/run_curated_regression.py --group all\n"
            "  python tools/run_curated_regression.py --group integration --dry-run"
        ),
    )
    parser.add_argument(
        "--group",
        choices=(*GROUP_ORDER, "all"),
        default="all",
        help="要运行的回归分组。",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只打印底层 pytest 命令，不实际执行。",
    )
    parser.add_argument(
        "--json-out",
        default=None,
        help="可选：把结构化回归结果写到一个 JSON 文件。",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    groups = _selected_groups(args.group)
    report: dict[str, Any] = {
        "ok": False,
        "status": "pending",
        "selected_group": args.group,
        "groups": [],
    }
    json_out = getattr(args, "json_out", None)

    if args.dry_run:
        for name in groups:
            print(format_pytest_command(name))
            report["groups"].append(
                {
                    "name": name,
                    "command": format_pytest_command(name),
                    "returncode": None,
                    "ok": None,
                    "dry_run": True,
                }
            )
        report["ok"] = True
        report["status"] = "dry_run"
        if json_out:
            _write_json(Path(json_out), report)
        return 0

    for name in groups:
        command = build_pytest_command(name)
        completed = subprocess.run(command, cwd=str(ROOT), check=False)
        report["groups"].append(
            {
                "name": name,
                "command": format_pytest_command(name),
                "returncode": int(completed.returncode),
                "ok": completed.returncode == 0,
                "dry_run": False,
            }
        )
        if completed.returncode != 0:
            report["ok"] = False
            report["status"] = "failed"
            report["failed_group"] = name
            if json_out:
                _write_json(Path(json_out), report)
            return int(completed.returncode)
    report["ok"] = True
    report["status"] = "completed"
    if json_out:
        _write_json(Path(json_out), report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
