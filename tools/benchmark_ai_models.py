"""用途:
- 对多个 AI 模型跑同一组策略生成 case，比较成功率、耗时和核心回测指标。
- 输出 `benchmark_results.json`、`benchmark_summary.csv` 和 `benchmark_summary.md`，便于横向对比模型表现。

用法:
- 使用内置配置或单模型：`python tools/benchmark_ai_models.py --max-iters 2 --candidate-count 3`
- 指定模型与 case：`python tools/benchmark_ai_models.py --model-spec qwen,qwen3-max,https://dashscope.aliyuncs.com/compatible-mode/v1,AI_API_KEY --cases-file tools/benchmark_cases.sample.jsonl --output-dir output/ai_runs/benchmarks/manual`"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import statistics
import sys
import time
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai.client_factory import build_llm_client
from ai.constraint_parser import ConstraintParser
from ai.iteration_engine import IterationEngine
from config import AIConfig, get_config


DEFAULT_CASES = [
    {
        "name": "ma_trend",
        "request": "构建A股中短线趋势策略，结合均线与成交量变化，尽量减少大回撤。",
        "constraints": "累计收益率 > 5%, 最大回撤 < 25%, 夏普比率 > 0.3",
    },
    {
        "name": "momentum_risk_control",
        "request": "设计动量与风险控制结合的策略，优先保证稳定性并兼顾收益。",
        "constraints": "累计收益率 > 4%, 最大回撤 < 22%, 胜率 > 45%",
    },
    {
        "name": "reversal_balance",
        "request": "设计偏均值回归策略，控制交易频率，避免极端波动时过度交易。",
        "constraints": "累计收益率 > 3%, 最大回撤 < 20%, 夏普比率 > 0.2",
    },
]


@dataclass(frozen=True)
class ModelSpec:
    provider: str
    model: str
    base_url: str
    api_key_env: str

    @property
    def tag(self) -> str:
        raw = f"{self.provider}_{self.model}"
        return re.sub(r"[^a-zA-Z0-9._-]+", "_", raw).strip("_") or "model"


def _default_base_url(provider: str) -> str:
    p = provider.strip().lower()
    if p in {"openai", "codex"}:
        return "https://api.openai.com/v1"
    return "https://dashscope.aliyuncs.com/compatible-mode/v1"


def _default_key_env(provider: str) -> str:
    p = provider.strip().lower()
    if p in {"openai", "codex"}:
        return "OPENAI_API_KEY"
    return "QWEN_API_KEY"


def _parse_model_spec(spec: str) -> ModelSpec:
    # Format: provider,model[,base_url[,api_key_env]]
    parts = [x.strip() for x in str(spec or "").split(",")]
    if len(parts) < 2 or not parts[0] or not parts[1]:
        raise ValueError(
            f"非法 --model-spec: {spec!r}; 期望格式 provider,model[,base_url[,api_key_env]]"
        )
    provider = parts[0]
    model = parts[1]
    base_url = parts[2] if len(parts) >= 3 and parts[2] else _default_base_url(provider)
    api_key_env = parts[3] if len(parts) >= 4 and parts[3] else _default_key_env(provider)
    return ModelSpec(provider=provider, model=model, base_url=base_url, api_key_env=api_key_env)


def _load_cases(cases_file: Path | None, limit_cases: int | None) -> list[dict[str, str]]:
    cases: list[dict[str, str]] = []
    if cases_file is None:
        cases = [dict(x) for x in DEFAULT_CASES]
    else:
        if not cases_file.exists():
            raise FileNotFoundError(f"cases 文件不存在: {cases_file}")
        raw = cases_file.read_text(encoding="utf-8").strip()
        if not raw:
            raise ValueError(f"cases 文件为空: {cases_file}")
        if cases_file.suffix.lower() == ".json":
            payload = json.loads(raw)
            if not isinstance(payload, list):
                raise ValueError("JSON cases 必须是数组")
            for item in payload:
                if isinstance(item, dict):
                    cases.append(item)
        else:
            for line in raw.splitlines():
                s = line.strip()
                if not s:
                    continue
                cases.append(json.loads(s))

    out: list[dict[str, str]] = []
    for idx, item in enumerate(cases, start=1):
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or f"case_{idx:03d}").strip()
        request = str(item.get("request") or "").strip()
        constraints = str(item.get("constraints") or "").strip()
        if not request or not constraints:
            continue
        out.append(
            {
                "name": name,
                "request": request,
                "constraints": constraints,
            }
        )

    if not out:
        raise ValueError("未读取到有效 benchmark cases（需包含 request 与 constraints）")

    if limit_cases is not None and limit_cases > 0:
        out = out[:limit_cases]
    return out


def _candidate_stats(iterations: list[dict[str, Any]]) -> dict[str, int]:
    total = 0
    gen_ok = 0
    val_ok = 0
    bt_ok = 0
    met_cnt = 0
    for iteration in iterations:
        candidates = iteration.get("candidates") or []
        if not isinstance(candidates, list):
            continue
        for c in candidates:
            if not isinstance(c, dict):
                continue
            total += 1
            status = str(c.get("status") or "")
            if status != "generation_error":
                gen_ok += 1
            if status not in {"generation_error", "validation_error"}:
                val_ok += 1
            if status == "ok":
                bt_ok += 1
                if bool(c.get("constraints_met")):
                    met_cnt += 1
    return {
        "total_candidates": total,
        "gen_ok": gen_ok,
        "val_ok": val_ok,
        "bt_ok": bt_ok,
        "met_cnt": met_cnt,
    }


def _safe_float(x: Any) -> float | None:
    try:
        return float(x)
    except Exception:
        return None


def _build_model_ai_cfg(base_ai: AIConfig, spec: ModelSpec) -> AIConfig:
    api_key = os.environ.get(spec.api_key_env, "").strip()
    if not api_key:
        api_key = base_ai.api_key
    return replace(
        base_ai,
        provider=spec.provider,
        model=spec.model,
        base_url=spec.base_url,
        api_key=api_key,
    )


def _write_summary_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    cols = [
        "model_tag",
        "provider",
        "model",
        "cases_total",
        "cases_success",
        "success_rate",
        "avg_runtime_sec",
        "generation_success_rate",
        "validation_success_rate",
        "backtest_success_rate",
        "constraints_met_rate",
        "avg_cum_return",
        "avg_max_drawdown",
        "avg_sharpe_ratio",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k) for k in cols})


def _write_summary_md(path: Path, rows: list[dict[str, Any]], details_json: Path) -> None:
    lines = [
        "# AI Model Benchmark Report",
        "",
        f"- Generated at: {datetime.now().isoformat(timespec='seconds')}",
        f"- Detail JSON: `{details_json}`",
        "",
        "| model_tag | success_rate | avg_runtime_sec | gen_ok | val_ok | bt_ok | met_rate | avg_return | avg_drawdown | avg_sharpe |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            "| {model_tag} | {success_rate:.2%} | {avg_runtime_sec:.2f} | {generation_success_rate:.2%} | "
            "{validation_success_rate:.2%} | {backtest_success_rate:.2%} | {constraints_met_rate:.2%} | "
            "{avg_cum_return:.4f} | {avg_max_drawdown:.4f} | {avg_sharpe_ratio:.4f} |".format(
                **row
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="对多个 AI 模型跑同一批策略生成 case，并输出汇总对比结果。",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog=(
            "示例:\n"
            "  python tools/benchmark_ai_models.py --max-iters 2 --candidate-count 3\n"
            "  python tools/benchmark_ai_models.py --model-spec qwen,qwen3-max,https://dashscope.aliyuncs.com/compatible-mode/v1,AI_API_KEY --cases-file tools/benchmark_cases.sample.jsonl"
        ),
    )
    parser.add_argument(
        "--model-spec",
        action="append",
        default=[],
        help="模型规格：provider,model[,base_url[,api_key_env]]；可重复传多个。",
    )
    parser.add_argument("--cases-file", help="可选：JSON/JSONL benchmark case 文件。")
    parser.add_argument("--limit-cases", type=int, help="只运行前 N 条 case。")
    parser.add_argument("--max-iters", type=int, default=2, help="每个 case 的最大迭代次数。")
    parser.add_argument("--candidate-count", type=int, default=1, help="每轮生成的候选策略数量。")
    parser.add_argument("--candidate-gen-workers", type=int, default=0, help="候选并发生成线程数；0 表示使用默认策略。")
    parser.add_argument("--start-time", help="回测开始日期，格式 `YYYYMMDD`。")
    parser.add_argument("--end-time", help="回测结束日期，格式 `YYYYMMDD`。")
    parser.add_argument("--name-prefix", default="bench", help="运行名的前缀。")
    parser.add_argument("--output-dir", help="结果输出目录。")
    args = parser.parse_args()

    cfg = get_config()
    start_time = args.start_time or cfg.backtest.start_time
    end_time = args.end_time or cfg.backtest.end_time
    run_fast_pipeline = bool(cfg.run.fast_pipeline)

    if args.model_spec:
        model_specs = [_parse_model_spec(x) for x in args.model_spec]
    else:
        model_specs = [
            ModelSpec(
                provider=cfg.ai.provider,
                model=cfg.ai.model,
                base_url=cfg.ai.base_url,
                api_key_env="AI_API_KEY",
            )
        ]

    cases_file = Path(args.cases_file).resolve() if args.cases_file else None
    cases = _load_cases(cases_file, args.limit_cases)
    constraint_parser = ConstraintParser()

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_root = Path(args.output_dir).resolve() if args.output_dir else Path(cfg.ai.output_dir) / "benchmarks" / stamp
    output_root.mkdir(parents=True, exist_ok=True)

    detailed_records: list[dict[str, Any]] = []
    summary_rows: list[dict[str, Any]] = []

    for spec in model_specs:
        ai_cfg = _build_model_ai_cfg(cfg.ai, spec)
        print(f"\n[MODEL] {spec.tag} provider={spec.provider} model={spec.model}")

        if not ai_cfg.api_key:
            print(f"[WARN] 缺少 API key，跳过模型: {spec.tag} (env: {spec.api_key_env})")
            summary_rows.append(
                {
                    "model_tag": spec.tag,
                    "provider": spec.provider,
                    "model": spec.model,
                    "cases_total": len(cases),
                    "cases_success": 0,
                    "success_rate": 0.0,
                    "avg_runtime_sec": 0.0,
                    "generation_success_rate": 0.0,
                    "validation_success_rate": 0.0,
                    "backtest_success_rate": 0.0,
                    "constraints_met_rate": 0.0,
                    "avg_cum_return": 0.0,
                    "avg_max_drawdown": 0.0,
                    "avg_sharpe_ratio": 0.0,
                }
            )
            continue

        client = build_llm_client(ai_cfg)
        model_run_root = output_root / spec.tag / "runs"
        model_run_root.mkdir(parents=True, exist_ok=True)
        engine = IterationEngine(
            client,
            Path("strategies/templates/template.py"),
            model_run_root,
            temperature=ai_cfg.temperature,
            max_tokens=ai_cfg.max_tokens,
        )

        model_case_records: list[dict[str, Any]] = []
        for case_idx, case in enumerate(cases, start=1):
            case_name = case["name"]
            print(f"[CASE] {spec.tag} {case_idx}/{len(cases)} {case_name}")
            case_start = time.perf_counter()
            case_record: dict[str, Any] = {
                "model_tag": spec.tag,
                "provider": spec.provider,
                "model": spec.model,
                "case_name": case_name,
                "request": case["request"],
                "constraints_text": case["constraints"],
                "success": False,
                "error": "",
                "runtime_sec": 0.0,
                "best_iteration": -1,
                "best_metrics": {},
                "candidate_stats": {},
            }
            try:
                constraints = constraint_parser.parse(case["constraints"])
                result = engine.run(
                    request=case["request"],
                    constraints=constraints,
                    max_iters=max(1, int(args.max_iters)),
                    start_time=start_time,
                    end_time=end_time,
                    name_hint=f"{args.name_prefix}_{case_name}_{spec.tag}",
                    candidate_count=max(1, int(args.candidate_count)),
                    candidate_gen_workers=max(0, int(args.candidate_gen_workers)),
                )
                case_record["success"] = bool(result.success)
                case_record["best_iteration"] = int(result.best_iteration)
                case_record["best_metrics"] = result.best_metrics or {}
                case_record["run_dir"] = str(result.run_dir) if result.run_dir else ""
                case_record["candidate_stats"] = _candidate_stats(result.iterations or [])
            except Exception as e:
                case_record["error"] = str(e)
            case_record["runtime_sec"] = round(time.perf_counter() - case_start, 4)
            model_case_records.append(case_record)
            detailed_records.append(case_record)

        total_cases = len(model_case_records)
        success_cases = sum(1 for r in model_case_records if r.get("success"))
        runtimes = [float(r.get("runtime_sec") or 0.0) for r in model_case_records]
        cand_stats = [r.get("candidate_stats") or {} for r in model_case_records]
        total_candidates = sum(int(s.get("total_candidates") or 0) for s in cand_stats)
        gen_ok = sum(int(s.get("gen_ok") or 0) for s in cand_stats)
        val_ok = sum(int(s.get("val_ok") or 0) for s in cand_stats)
        bt_ok = sum(int(s.get("bt_ok") or 0) for s in cand_stats)
        met_cnt = sum(int(s.get("met_cnt") or 0) for s in cand_stats)

        returns = []
        drawdowns = []
        sharpes = []
        for rec in model_case_records:
            m = rec.get("best_metrics") or {}
            cr = _safe_float(m.get("cum_return"))
            md = _safe_float(m.get("max_drawdown"))
            sp = _safe_float(m.get("sharpe_ratio"))
            if cr is not None:
                returns.append(cr)
            if md is not None:
                drawdowns.append(md)
            if sp is not None:
                sharpes.append(sp)

        row = {
            "model_tag": spec.tag,
            "provider": spec.provider,
            "model": spec.model,
            "cases_total": total_cases,
            "cases_success": success_cases,
            "success_rate": (success_cases / total_cases) if total_cases else 0.0,
            "avg_runtime_sec": statistics.mean(runtimes) if runtimes else 0.0,
            "generation_success_rate": (gen_ok / total_candidates) if total_candidates else 0.0,
            "validation_success_rate": (val_ok / total_candidates) if total_candidates else 0.0,
            "backtest_success_rate": (bt_ok / total_candidates) if total_candidates else 0.0,
            "constraints_met_rate": (met_cnt / total_candidates) if total_candidates else 0.0,
            "avg_cum_return": statistics.mean(returns) if returns else 0.0,
            "avg_max_drawdown": statistics.mean(drawdowns) if drawdowns else 0.0,
            "avg_sharpe_ratio": statistics.mean(sharpes) if sharpes else 0.0,
        }
        summary_rows.append(row)

    summary_rows.sort(key=lambda x: x.get("success_rate", 0.0), reverse=True)

    detail_path = output_root / "benchmark_results.json"
    detail_path.write_text(
        json.dumps(
            {
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "config": {
                    "max_iters": int(args.max_iters),
                    "candidate_count": int(args.candidate_count),
                    "candidate_gen_workers": int(args.candidate_gen_workers),
                    "start_time": start_time,
                    "end_time": end_time,
                    "fast_pipeline": run_fast_pipeline,
                    "cases_total": len(cases),
                },
                "model_specs": [asdict(x) for x in model_specs],
                "summary": summary_rows,
                "details": detailed_records,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    csv_path = output_root / "benchmark_summary.csv"
    _write_summary_csv(csv_path, summary_rows)
    md_path = output_root / "benchmark_summary.md"
    _write_summary_md(md_path, summary_rows, detail_path)

    print("\n[OK] benchmark completed")
    print(f"[OUT] {detail_path}")
    print(f"[OUT] {csv_path}")
    print(f"[OUT] {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
