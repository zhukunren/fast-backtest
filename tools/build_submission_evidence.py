from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class CheckCommand:
    name: str
    command: tuple[str, ...]


def _safe_float(value: Any) -> float | None:
    try:
        if value in {"", None}:
            return None
        return float(value)
    except Exception:
        return None


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    return data


def _sorted_paths(paths: Iterable[Path]) -> list[Path]:
    return sorted((p for p in paths if p.exists()), key=lambda p: str(p).casefold())


def _module_slug(module: str, *, fallback: str = "") -> str:
    raw = str(module or "").strip()
    if raw:
        return raw.split(".")[-1]
    return fallback


def _path_strategy_slug(path: Path) -> str:
    parts = list(path.parts)
    lower_parts = [part.casefold() for part in parts]
    if "library" in lower_parts:
        idx = lower_parts.index("library")
        if idx + 1 < len(parts):
            return parts[idx + 1]
    return ""


def _discover_run_meta_files(root: Path) -> list[Path]:
    files: dict[str, Path] = {}
    for path in (root / "output" / "run_meta").glob("*.json"):
        files[str(path)] = path
    for path in (root / "output" / "library").glob("*/run_meta/*.json"):
        files[str(path)] = path
    for path in (root / "output" / "submission_suite").glob("**/run_meta/*.json"):
        files[str(path)] = path
    return _sorted_paths(files.values())


def _discover_files(root: Path, *patterns: str) -> list[Path]:
    files: list[Path] = []
    for pattern in patterns:
        files.extend(root.glob(pattern))
    return _sorted_paths(files)


def _format_bool(value: Any) -> str:
    if value is None:
        return ""
    return "yes" if bool(value) else "no"


def _format_float(value: Any, *, precision: int = 4) -> str:
    val = _safe_float(value)
    if val is None:
        return ""
    return f"{val:.{precision}f}"


def _format_pct(value: Any, *, precision: int = 2) -> str:
    val = _safe_float(value)
    if val is None:
        return ""
    return f"{val * 100:.{precision}f}%"


def _parse_run_meta_row(path: Path) -> dict[str, Any] | None:
    payload = _read_json(path)
    if payload is None:
        return None

    config = payload.get("config") or {}
    result = payload.get("result") or {}
    git = payload.get("git") or {}
    backtest_cfg = payload.get("backtest") or {}
    trade_constraints = config.get("trade_constraints") or {}
    portfolio_cfg = config.get("portfolio") or {}
    run_cfg = config.get("run") or {}
    ai_cfg = config.get("ai") or {}

    strategy_module = str(payload.get("strategy_module") or "")
    fallback_slug = _path_strategy_slug(path)
    strategy_slug = _module_slug(strategy_module, fallback=fallback_slug or path.stem)
    timestamp = str(payload.get("timestamp") or payload.get("run_id") or path.stem)

    row = {
        "strategy_slug": strategy_slug,
        "strategy_module": strategy_module,
        "run_id": str(payload.get("run_id") or path.stem),
        "timestamp": timestamp,
        "sort_key": timestamp,
        "run_scope": "library" if fallback_slug else "root",
        "run_meta_path": str(path),
        "start_time": str(backtest_cfg.get("start_time") or ""),
        "end_time": str(backtest_cfg.get("end_time") or ""),
        "offset_days": backtest_cfg.get("offset_days"),
        "universe_prefixes": ",".join(str(x) for x in (config.get("backtest") or {}).get("universe_prefixes") or []),
        "engine": str(portfolio_cfg.get("engine") or ""),
        "fast_pipeline": bool(backtest_cfg.get("fast_pipeline")),
        "transaction_cost_enabled": bool((config.get("transaction_cost") or {}).get("enable")),
        "require_next_bar": bool(trade_constraints.get("require_next_bar")),
        "compute_metrics": bool(run_cfg.get("compute_metrics")),
        "quiet": bool(run_cfg.get("quiet")),
        "ai_provider": str(ai_cfg.get("provider") or ""),
        "ai_model": str(ai_cfg.get("model") or ""),
        "cum_return": _safe_float(result.get("cum_return")),
        "max_drawdown": _safe_float(result.get("max_drawdown")),
        "win_rate": _safe_float(result.get("actual_segment_win_rate", result.get("win_rate"))),
        "trade_count": result.get("actual_segment_trade_count", result.get("trade_count")),
        "avg_trade_return": _safe_float(result.get("actual_segment_avg_trade_return")),
        "duration_sec": _safe_float(payload.get("duration_sec")),
        "git_commit": str(git.get("commit") or "") if isinstance(git, dict) else "",
        "git_branch": str(git.get("branch") or "") if isinstance(git, dict) else "",
        "git_dirty": git.get("dirty") if isinstance(git, dict) else None,
    }
    return row


def collect_run_meta_rows(root: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in _discover_run_meta_files(root):
        row = _parse_run_meta_row(path)
        if row is not None:
            rows.append(row)
    return rows


def select_latest_strategy_runs(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for row in sorted(rows, key=lambda item: (str(item.get("strategy_slug", "")).casefold(), str(item.get("sort_key", "")))):
        slug = str(row.get("strategy_slug") or "").strip()
        if not slug:
            continue
        latest[slug] = row
    return sorted(latest.values(), key=lambda item: str(item.get("strategy_slug", "")).casefold())


def _load_summary_csv(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            rows.append(dict(row))
    return rows


def _write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def _compact_counter(values: Iterable[str]) -> str:
    counter = Counter(str(v or "") for v in values if str(v or "").strip())
    if not counter:
        return ""
    items = sorted(counter.items(), key=lambda item: item[0].casefold())
    return ", ".join(f"{name}:{count}" for name, count in items)


def build_readiness_summary(
    *,
    run_meta_rows: list[dict[str, Any]],
    latest_rows: list[dict[str, Any]],
    multi_strategy_rows: list[dict[str, Any]],
    benchmark_summaries: list[Path],
    ai_run_requests: list[Path],
    perf_smoke_rows: list[dict[str, Any]],
    check_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    latest_engine_values = [str(row.get("engine") or "") for row in latest_rows]
    latest_cost_enabled = sum(1 for row in latest_rows if bool(row.get("transaction_cost_enabled")))
    latest_require_next_bar = sum(1 for row in latest_rows if bool(row.get("require_next_bar")))
    latest_dirty = sum(1 for row in latest_rows if row.get("git_dirty") is True)
    latest_missing_git = sum(1 for row in latest_rows if not str(row.get("git_commit") or "").strip())
    checks_failed = sum(1 for row in check_rows if int(row.get("returncode", 0) or 0) != 0)

    gaps: list[str] = []
    if not run_meta_rows:
        gaps.append("缺少 output/run_meta 或 output/library/*/run_meta 的实验元数据。")
    if not multi_strategy_rows:
        gaps.append("缺少 output/multi_strategy/summary.csv，无法形成批量策略对照表。")
    if not benchmark_summaries:
        gaps.append("缺少 AI benchmark 汇总（benchmark_summary.csv），无法支撑模型对照章节。")
    if not ai_run_requests:
        gaps.append("缺少 ai/output/ai_runs 迭代档案，无法给出 AI 生成与反馈闭环证据链。")
    if not perf_smoke_rows:
        gaps.append("缺少 perf_smoke 记录，性能章节缺少可追溯基线。")
    if latest_rows and latest_cost_enabled == 0:
        gaps.append("当前最新策略运行均未开启 transaction_cost，论文实证应至少补一组含成本结果。")
    if latest_rows and all(engine == "legacy" for engine in latest_engine_values if engine):
        gaps.append("当前最新策略运行均为 legacy 引擎，缺少更真实的 slot/broker 对照结果。")
    if latest_rows and latest_missing_git > 0:
        gaps.append("部分最新运行缺少 Git commit 快照，复现性证据不足。")
    if latest_rows and latest_dirty > 0:
        gaps.append("部分最新运行来自 dirty worktree，建议补一组干净提交下的正式实验结果。")
    if check_rows and checks_failed > 0:
        gaps.append("自动检查存在失败项，提交前需要先清零。")
    if not check_rows:
        gaps.append("尚未运行投稿检查命令，缺少当前版本的自动验证记录。")

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "run_meta_count": len(run_meta_rows),
        "latest_strategy_count": len(latest_rows),
        "multi_strategy_row_count": len(multi_strategy_rows),
        "benchmark_summary_count": len(benchmark_summaries),
        "ai_run_archive_count": len(ai_run_requests),
        "perf_smoke_count": len(perf_smoke_rows),
        "check_count": len(check_rows),
        "check_failed_count": checks_failed,
        "latest_engine_breakdown": _compact_counter(latest_engine_values),
        "latest_cost_enabled_count": latest_cost_enabled,
        "latest_require_next_bar_count": latest_require_next_bar,
        "latest_git_dirty_count": latest_dirty,
        "latest_missing_git_count": latest_missing_git,
        "gaps": gaps,
    }


def _table(headers: list[str], rows: list[list[str]]) -> str:
    if not rows:
        return "_无_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def _latest_runs_table(rows: list[dict[str, Any]]) -> str:
    table_rows: list[list[str]] = []
    for row in rows:
        table_rows.append(
            [
                str(row.get("strategy_slug") or ""),
                str(row.get("engine") or ""),
                _format_bool(row.get("transaction_cost_enabled")),
                _format_pct(row.get("cum_return")),
                _format_pct(row.get("max_drawdown")),
                _format_pct(row.get("win_rate")),
                str(row.get("trade_count") or ""),
                _format_float(row.get("duration_sec"), precision=2),
                str(row.get("timestamp") or ""),
            ]
        )
    return _table(
        ["strategy", "engine", "cost", "cum_return", "max_drawdown", "win_rate", "trades", "duration_sec", "timestamp"],
        table_rows,
    )


def _multi_strategy_table(rows: list[dict[str, Any]], *, limit: int = 10) -> str:
    sortable = sorted(
        rows,
        key=lambda item: (
            -(_safe_float(item.get("cum_return")) if _safe_float(item.get("cum_return")) is not None else float("-inf")),
            str(item.get("module") or "").casefold(),
        ),
    )
    table_rows: list[list[str]] = []
    for row in sortable[:limit]:
        table_rows.append(
            [
                str(row.get("module") or ""),
                str(row.get("status") or ""),
                _format_pct(row.get("cum_return")),
                _format_pct(row.get("max_drawdown")),
                _format_pct(row.get("win_rate")),
                _format_float(row.get("duration_sec"), precision=2),
                str(row.get("error") or ""),
            ]
        )
    return _table(
        ["module", "status", "cum_return", "max_drawdown", "win_rate", "duration_sec", "error"],
        table_rows,
    )


def _checks_table(rows: list[dict[str, Any]]) -> str:
    table_rows: list[list[str]] = []
    for row in rows:
        table_rows.append(
            [
                str(row.get("name") or ""),
                "pass" if int(row.get("returncode", 0) or 0) == 0 else "fail",
                _format_float(row.get("elapsed_sec"), precision=2),
                str(row.get("command") or ""),
            ]
        )
    return _table(["check", "status", "elapsed_sec", "command"], table_rows)


def _render_markdown(
    *,
    summary: dict[str, Any],
    latest_rows: list[dict[str, Any]],
    multi_strategy_rows: list[dict[str, Any]],
    benchmark_summaries: list[Path],
    ai_run_requests: list[Path],
    perf_smoke_rows: list[dict[str, Any]],
    check_rows: list[dict[str, Any]],
) -> str:
    lines = [
        "# 投稿证据汇总",
        "",
        f"- 生成时间：{summary['generated_at']}",
        f"- run_meta 数量：{summary['run_meta_count']}",
        f"- 最新策略条数：{summary['latest_strategy_count']}",
        f"- 批量策略汇总行数：{summary['multi_strategy_row_count']}",
        f"- benchmark 汇总数量：{summary['benchmark_summary_count']}",
        f"- AI 迭代档案数量：{summary['ai_run_archive_count']}",
        f"- perf_smoke 记录数量：{summary['perf_smoke_count']}",
        f"- 自动检查：{summary['check_count']} 项，失败 {summary['check_failed_count']} 项",
        "",
        "## 当前可用证据",
        "",
        f"- 最新运行引擎分布：{summary['latest_engine_breakdown'] or '无'}",
        f"- 最新运行中开启交易成本：{summary['latest_cost_enabled_count']}",
        f"- 最新运行中启用 require_next_bar：{summary['latest_require_next_bar_count']}",
        f"- 最新运行缺少 Git 快照：{summary['latest_missing_git_count']}",
        f"- 最新运行 dirty worktree：{summary['latest_git_dirty_count']}",
        "",
        "## 最新策略运行",
        "",
        _latest_runs_table(latest_rows),
        "",
        "## 批量策略结果预览",
        "",
        _multi_strategy_table(multi_strategy_rows),
        "",
        "## 自动检查",
        "",
        _checks_table(check_rows),
        "",
        "## 现有文件线索",
        "",
        f"- benchmark 汇总文件：{len(benchmark_summaries)}",
        f"- AI 迭代 request.txt：{len(ai_run_requests)}",
        f"- perf_smoke 结果：{len(perf_smoke_rows)}",
        "",
        "## 投稿前仍需补齐",
        "",
    ]
    gaps = summary.get("gaps") or []
    if gaps:
        for item in gaps:
            lines.append(f"- {item}")
    else:
        lines.append("- 未发现明显硬缺口，可转入论文正文整理。")
    lines.append("")
    return "\n".join(lines)


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _run_check(cmd: CheckCommand, *, root: Path, output_dir: Path) -> dict[str, Any]:
    env = os.environ.copy()
    env["OFFLINE_SMOKE_TMP_ROOT"] = str((output_dir / "_tmp" / "offline_smoke").resolve())
    t0 = time.perf_counter()
    result = subprocess.run(
        list(cmd.command),
        cwd=str(root),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    elapsed = time.perf_counter() - t0
    stdout_path = output_dir / f"{cmd.name}.stdout.txt"
    stderr_path = output_dir / f"{cmd.name}.stderr.txt"
    _write_text(stdout_path, result.stdout or "")
    _write_text(stderr_path, result.stderr or "")
    return {
        "name": cmd.name,
        "command": " ".join(cmd.command),
        "returncode": result.returncode,
        "elapsed_sec": elapsed,
        "stdout_path": str(stdout_path),
        "stderr_path": str(stderr_path),
    }


def _default_checks() -> list[CheckCommand]:
    return [
        CheckCommand(name="pytest_full", command=(sys.executable, "-m", "pytest", "-q")),
        CheckCommand(name="offline_smoke", command=(sys.executable, "tests/test_offline_smoke.py")),
        CheckCommand(name="end_to_end_consistency", command=(sys.executable, "tests/test_end_to_end_consistency.py")),
        CheckCommand(name="perf_smoke", command=(sys.executable, "tools/perf_smoke.py")),
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a submission evidence package from current outputs.")
    parser.add_argument(
        "--output-dir",
        help="Output directory. Default: output/submission_package/<timestamp>",
    )
    parser.add_argument(
        "--run-checks",
        action="store_true",
        help="Run validation commands and record their outputs into the package.",
    )
    args = parser.parse_args()

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = Path(args.output_dir).resolve() if args.output_dir else ROOT / "output" / "submission_package" / stamp
    output_dir.mkdir(parents=True, exist_ok=True)

    run_meta_rows = collect_run_meta_rows(ROOT)
    latest_rows = select_latest_strategy_runs(run_meta_rows)
    multi_strategy_rows = _load_summary_csv(ROOT / "output" / "multi_strategy" / "summary.csv")
    benchmark_summaries = _discover_files(ROOT, "ai/output/ai_runs/benchmarks/**/benchmark_summary.csv")
    ai_run_requests = _discover_files(ROOT, "ai/output/ai_runs/**/request.txt")
    perf_smoke_paths = _discover_files(ROOT, "output/perf_smoke/perf_smoke_*.json")
    perf_smoke_rows = [row for row in (_read_json(path) for path in perf_smoke_paths) if row is not None]

    check_rows: list[dict[str, Any]] = []
    if args.run_checks:
        checks_dir = output_dir / "checks"
        checks_dir.mkdir(parents=True, exist_ok=True)
        for cmd in _default_checks():
            check_rows.append(_run_check(cmd, root=ROOT, output_dir=checks_dir))

    summary = build_readiness_summary(
        run_meta_rows=run_meta_rows,
        latest_rows=latest_rows,
        multi_strategy_rows=multi_strategy_rows,
        benchmark_summaries=benchmark_summaries,
        ai_run_requests=ai_run_requests,
        perf_smoke_rows=perf_smoke_rows,
        check_rows=check_rows,
    )

    all_run_meta_fields = [
        "strategy_slug",
        "strategy_module",
        "run_id",
        "timestamp",
        "run_scope",
        "start_time",
        "end_time",
        "offset_days",
        "universe_prefixes",
        "engine",
        "fast_pipeline",
        "transaction_cost_enabled",
        "require_next_bar",
        "compute_metrics",
        "quiet",
        "ai_provider",
        "ai_model",
        "cum_return",
        "max_drawdown",
        "win_rate",
        "trade_count",
        "avg_trade_return",
        "duration_sec",
        "git_commit",
        "git_branch",
        "git_dirty",
        "run_meta_path",
    ]
    _write_csv(output_dir / "run_meta_summary.csv", run_meta_rows, all_run_meta_fields)
    _write_csv(output_dir / "latest_strategy_runs.csv", latest_rows, all_run_meta_fields)
    _write_text(
        output_dir / "submission_evidence.md",
        _render_markdown(
            summary=summary,
            latest_rows=latest_rows,
            multi_strategy_rows=multi_strategy_rows,
            benchmark_summaries=benchmark_summaries,
            ai_run_requests=ai_run_requests,
            perf_smoke_rows=perf_smoke_rows,
            check_rows=check_rows,
        ),
    )
    _write_text(output_dir / "readiness_summary.json", json.dumps(summary, ensure_ascii=False, indent=2))
    if check_rows:
        _write_text(output_dir / "check_results.json", json.dumps(check_rows, ensure_ascii=False, indent=2))

    print(f"[OK] submission package written to {output_dir}")
    print(f"[OK] latest_strategy_count={summary['latest_strategy_count']} gaps={len(summary['gaps'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
