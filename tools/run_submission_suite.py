from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class SuiteCase:
    engine: str
    transaction_cost_enabled: bool
    tag: str
    output_dir: Path


def _parse_csv_tokens(raw: str, *, default: Iterable[str]) -> list[str]:
    text = str(raw or "").strip()
    if not text:
        values = list(default)
    else:
        values = [item.strip() for item in text.split(",") if item.strip()]
    return sorted(dict.fromkeys(values), key=str.casefold)


def _parse_cost_modes(raw: str) -> list[bool]:
    text = str(raw or "").strip()
    raw_tokens = [item.strip() for item in text.split(",") if item.strip()] if text else ["off", "on"]
    tokens: list[str] = []
    seen: set[str] = set()
    for token in raw_tokens:
        lowered = token.casefold()
        if lowered in seen:
            continue
        seen.add(lowered)
        tokens.append(token)
    out: list[bool] = []
    for token in tokens:
        lowered = token.casefold()
        if lowered in {"1", "on", "true", "yes", "enabled"}:
            out.append(True)
        elif lowered in {"0", "off", "false", "no", "disabled"}:
            out.append(False)
        else:
            raise ValueError(f"非法 cost mode: {token!r}")
    return out


def _case_tag(engine: str, transaction_cost_enabled: bool) -> str:
    return f"{engine}_cost_{'on' if transaction_cost_enabled else 'off'}"


def _expand_suite_cases(
    *,
    output_root: Path,
    engines: list[str],
    cost_modes: list[bool],
) -> list[SuiteCase]:
    cases: list[SuiteCase] = []
    for engine in engines:
        for cost_enabled in cost_modes:
            tag = _case_tag(engine, cost_enabled)
            cases.append(
                SuiteCase(
                    engine=engine,
                    transaction_cost_enabled=cost_enabled,
                    tag=tag,
                    output_dir=output_root / "experiments" / tag,
                )
            )
    return cases


def _read_summary_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        return [dict(row) for row in csv.DictReader(fh)]


def _build_batch_command(
    *,
    python_executable: str,
    output_dir: Path,
    strategy_dir: Path | None,
    targets: list[str],
) -> list[str]:
    cmd = [
        python_executable,
        str(ROOT / "tools" / "multi_strategy_backtest.py"),
        "--output-dir",
        str(output_dir),
        "--keep-artifacts",
    ]
    if strategy_dir is not None:
        cmd.extend(["--dir", str(strategy_dir)])
    cmd.extend(targets)
    return cmd


def _write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def _write_suite_markdown(path: Path, *, cases: list[dict[str, Any]], matrix_rows: list[dict[str, Any]]) -> None:
    lines = [
        "# Submission Suite",
        "",
        f"- Generated at: {datetime.now().isoformat(timespec='seconds')}",
        f"- Suite cases: {len(cases)}",
        f"- Experiment rows: {len(matrix_rows)}",
        "",
        "## Cases",
        "",
        "| case | engine | cost | returncode | rows | summary |",
        "| --- | --- | --- | ---: | ---: | --- |",
    ]
    for case in cases:
        lines.append(
            "| {tag} | {engine} | {transaction_cost_enabled} | {returncode} | {row_count} | {summary_csv} |".format(
                **case
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _run_command(
    cmd: list[str],
    *,
    env: dict[str, str],
    cwd: Path,
    stdout_path: Path,
    stderr_path: Path,
) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    stdout_path.write_text(completed.stdout or "", encoding="utf-8")
    stderr_path.write_text(completed.stderr or "", encoding="utf-8")
    return completed


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a submission-ready experiment suite.")
    parser.add_argument("--output-dir", help="Default: output/submission_suite/<timestamp>")
    parser.add_argument("--engines", default="legacy,slot,broker")
    parser.add_argument("--cost-modes", default="off,on")
    parser.add_argument("--strategy-dir", help="Strategy directory for batch backtest")
    parser.add_argument("--build-evidence", dest="build_evidence", action="store_true", default=True)
    parser.add_argument("--no-build-evidence", dest="build_evidence", action="store_false")
    parser.add_argument("--run-checks", action="store_true", help="Forwarded to build_submission_evidence.py")
    parser.add_argument("--run-benchmark", action="store_true")
    parser.add_argument("--model-spec", action="append", default=[])
    parser.add_argument("--cases-file")
    parser.add_argument("--limit-cases", type=int)
    parser.add_argument("--max-iters", type=int, default=2)
    parser.add_argument("--candidate-count", type=int, default=1)
    parser.add_argument("--candidate-gen-workers", type=int, default=0)
    parser.add_argument("targets", nargs="*")
    args = parser.parse_args()

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    suite_root = Path(args.output_dir).resolve() if args.output_dir else ROOT / "output" / "submission_suite" / stamp
    suite_root.mkdir(parents=True, exist_ok=True)

    engines = _parse_csv_tokens(args.engines, default=("legacy", "slot", "broker"))
    cost_modes = _parse_cost_modes(args.cost_modes)
    strategy_dir = Path(args.strategy_dir).resolve() if args.strategy_dir else None
    suite_cases = _expand_suite_cases(output_root=suite_root, engines=engines, cost_modes=cost_modes)

    python_executable = sys.executable
    matrix_rows: list[dict[str, Any]] = []
    case_records: list[dict[str, Any]] = []
    env_base = dict(os.environ)

    for case in suite_cases:
        cmd = _build_batch_command(
            python_executable=python_executable,
            output_dir=case.output_dir,
            strategy_dir=strategy_dir,
            targets=list(args.targets),
        )
        env = dict(env_base)
        env.update(
            {
                "PORTFOLIO_ENGINE": case.engine,
                "TC_ENABLE": "1" if case.transaction_cost_enabled else "0",
                "RUN_META_GIT": "1",
                "MULTI_STRATEGY_KEEP_ARTIFACTS": "1",
                "EXPERIMENT_NAME": "submission_suite",
                "EXPERIMENT_TAG": case.tag,
                "SUBMISSION_SUITE_CASE": case.tag,
            }
        )

        stdout_path = suite_root / "logs" / f"{case.tag}.stdout.txt"
        stderr_path = suite_root / "logs" / f"{case.tag}.stderr.txt"
        completed = _run_command(
            cmd,
            env=env,
            cwd=ROOT,
            stdout_path=stdout_path,
            stderr_path=stderr_path,
        )

        summary_csv = case.output_dir / "summary.csv"
        case_rows = _read_summary_rows(summary_csv)
        for row in case_rows:
            row["suite_case"] = case.tag
            row["suite_engine"] = case.engine
            row["suite_transaction_cost_enabled"] = int(case.transaction_cost_enabled)
            row["suite_output_dir"] = str(case.output_dir)
            matrix_rows.append(row)

        case_records.append(
            {
                "tag": case.tag,
                "engine": case.engine,
                "transaction_cost_enabled": int(case.transaction_cost_enabled),
                "command": cmd,
                "returncode": int(completed.returncode),
                "row_count": len(case_rows),
                "summary_csv": str(summary_csv),
                "stdout_path": str(stdout_path),
                "stderr_path": str(stderr_path),
            }
        )

    matrix_fieldnames = [
        "suite_case",
        "suite_engine",
        "suite_transaction_cost_enabled",
        "suite_output_dir",
        "module",
        "status",
        "duration_sec",
        "engine",
        "transaction_cost_enabled",
        "cum_return",
        "max_drawdown",
        "final_net_value",
        "trade_count",
        "win_rate",
        "git_commit",
        "git_dirty",
        "run_id",
        "run_meta_path",
        "output_dir",
        "error",
    ]
    matrix_path = suite_root / "experiment_matrix.csv"
    _write_csv(matrix_path, matrix_rows, matrix_fieldnames)

    benchmark_record: dict[str, Any] | None = None
    if args.run_benchmark:
        bench_output = ROOT / "ai" / "output" / "ai_runs" / "benchmarks" / f"submission_suite_{stamp}"
        bench_cmd = [
            python_executable,
            str(ROOT / "tools" / "benchmark_ai_models.py"),
            "--output-dir",
            str(bench_output),
            "--max-iters",
            str(max(1, int(args.max_iters))),
            "--candidate-count",
            str(max(1, int(args.candidate_count))),
            "--candidate-gen-workers",
            str(max(0, int(args.candidate_gen_workers))),
        ]
        if args.cases_file:
            bench_cmd.extend(["--cases-file", str(Path(args.cases_file).resolve())])
        if args.limit_cases:
            bench_cmd.extend(["--limit-cases", str(int(args.limit_cases))])
        for item in args.model_spec:
            bench_cmd.extend(["--model-spec", item])

        completed = _run_command(
            bench_cmd,
            env=env_base,
            cwd=ROOT,
            stdout_path=suite_root / "logs" / "benchmark.stdout.txt",
            stderr_path=suite_root / "logs" / "benchmark.stderr.txt",
        )
        benchmark_record = {
            "command": bench_cmd,
            "returncode": int(completed.returncode),
            "output_dir": str(bench_output),
        }

    evidence_record: dict[str, Any] | None = None
    if args.build_evidence:
        evidence_dir = suite_root / "submission_evidence"
        evidence_cmd = [
            python_executable,
            str(ROOT / "tools" / "build_submission_evidence.py"),
            "--output-dir",
            str(evidence_dir),
        ]
        if args.run_checks:
            evidence_cmd.append("--run-checks")

        completed = _run_command(
            evidence_cmd,
            env=env_base,
            cwd=ROOT,
            stdout_path=suite_root / "logs" / "submission_evidence.stdout.txt",
            stderr_path=suite_root / "logs" / "submission_evidence.stderr.txt",
        )
        evidence_record = {
            "command": evidence_cmd,
            "returncode": int(completed.returncode),
            "output_dir": str(evidence_dir),
        }

    manifest = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "suite_root": str(suite_root),
        "strategy_dir": str(strategy_dir) if strategy_dir is not None else "",
        "targets": list(args.targets),
        "cases": [asdict(case) | {"output_dir": str(case.output_dir)} for case in suite_cases],
        "case_results": case_records,
        "experiment_matrix_path": str(matrix_path),
        "benchmark": benchmark_record,
        "submission_evidence": evidence_record,
    }
    manifest_path = suite_root / "suite_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_suite_markdown(suite_root / "submission_suite_summary.md", cases=case_records, matrix_rows=matrix_rows)

    print(f"[OK] submission suite written to {suite_root}")
    print(f"[OUT] {matrix_path}")
    if evidence_record is not None:
        print(f"[OUT] {evidence_record['output_dir']}")
    return 0 if all(int(item["returncode"]) == 0 for item in case_records) else 1


if __name__ == "__main__":
    raise SystemExit(main())
