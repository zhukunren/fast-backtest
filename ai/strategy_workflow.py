from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.portfolio import compute_max_drawdown, run_portfolio_backtest
from config import get_config
from core import clear_memory_outputs, set_strategy_module
from strategies import load_strategy

from .qwen_client import QwenClient


TEMPLATE_PATH = ROOT / "strategies" / "templates" / "template.py"


@dataclass(frozen=True)
class Constraint:
    metric: str
    op: str
    value: float
    raw: str


def _slugify(text: str, default: str = "ai_strategy") -> str:
    text = re.sub(r"[^a-zA-Z0-9_]+", "_", text.strip())
    text = text.strip("_")
    return text or default


def _read_request(args: argparse.Namespace) -> str:
    if args.request:
        return args.request.strip()
    if args.request_file:
        return Path(args.request_file).read_text(encoding="utf-8").strip()
    if not sys.stdin.isatty():
        return sys.stdin.read().strip()
    raise ValueError("Missing request text. Use --request or --request-file.")


def _extract_code(text: str) -> str:
    fence = re.search(r"```(?:python)?\s*(.*?)```", text, re.S | re.I)
    if fence:
        return fence.group(1).strip()
    idx = text.find("from __future__ import")
    if idx >= 0:
        return text[idx:].strip()
    idx = text.find("import numpy")
    if idx >= 0:
        return text[idx:].strip()
    return text.strip()


def _extract_json(text: str) -> str:
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S | re.I)
    if fence:
        return fence.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        return text[start : end + 1].strip()
    return text.strip()


def _parse_number(raw: str) -> float:
    s = raw.strip()
    if s.endswith("%"):
        return float(s[:-1].strip()) / 100.0
    val = float(s)
    if val > 1 and float(int(val)) == val and val <= 100:
        return val / 100.0
    return val


def _normalize_op(raw: str) -> str:
    mapping = {
        ">": ">",
        ">=": ">=",
        "<": "<",
        "<=": "<=",
        "不低于": ">=",
        "至少": ">=",
        "不少于": ">=",
        "大于": ">",
        "超过": ">",
        "不超过": "<=",
        "小于": "<",
        "低于": "<",
    }
    return mapping.get(raw, raw)


def _heuristic_constraints(text: str) -> List[Constraint]:
    rules = [
        (r"(累计收益率|累计收益|总收益率|总收益|收益率)\s*(>=|<=|>|<|不少于|不低于|至少|不超过|低于|小于|大于|超过)\s*([0-9]+(?:\\.[0-9]+)?%?)", "cum_return"),
        (r"(最大回撤|回撤)\s*(>=|<=|>|<|不少于|不低于|至少|不超过|低于|小于|大于|超过)\s*([0-9]+(?:\\.[0-9]+)?%?)", "max_drawdown"),
    ]
    out: List[Constraint] = []
    for pattern, metric in rules:
        for m in re.finditer(pattern, text):
            raw_op = m.group(2)
            raw_val = m.group(3)
            op = _normalize_op(raw_op)
            val = _parse_number(raw_val)
            out.append(Constraint(metric=metric, op=op, value=val, raw=m.group(0)))
    return out


def _llm_parse_constraints(client: QwenClient, text: str) -> List[Constraint]:
    sys_prompt = (
        "You extract trading strategy optimization constraints and return JSON only. "
        "Return a JSON object with a 'constraints' array, each item has: "
        "metric (cum_return or max_drawdown), op (>=, <=, >, <), value (decimal). "
        "Use decimal values, e.g. 1.0 means 100%, 0.1 means 10%."
    )
    user_prompt = f"Request: {text}\nReturn JSON only."
    content = client.chat(
        [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.0,
        max_tokens=400,
    )
    payload = json.loads(_extract_json(content))
    constraints = []
    for item in payload.get("constraints", []):
        metric = str(item.get("metric", "")).strip()
        op = str(item.get("op", "")).strip()
        value = float(item.get("value"))
        if metric and op:
            constraints.append(Constraint(metric=metric, op=op, value=value, raw=json.dumps(item, ensure_ascii=False)))
    return constraints


def _format_constraints(constraints: List[Constraint]) -> str:
    return "\n".join([f"- {c.metric} {c.op} {c.value}" for c in constraints]) or "(none)"


def _check_constraints(metrics: Dict[str, float], constraints: List[Constraint]) -> Tuple[bool, List[str]]:
    failures: List[str] = []
    for c in constraints:
        value = metrics.get(c.metric)
        if value is None:
            failures.append(f"{c.metric} missing (constraint {c.op} {c.value})")
            continue
        ok = False
        if c.op == ">=":
            ok = value >= c.value
        elif c.op == ">":
            ok = value > c.value
        elif c.op == "<=":
            ok = value <= c.value
        elif c.op == "<":
            ok = value < c.value
        else:
            failures.append(f"unsupported op {c.op} for {c.metric}")
            continue
        if not ok:
            failures.append(f"{c.metric}={value:.4f} not {c.op} {c.value}")
    return (len(failures) == 0), failures


def _compute_metrics(merged_df) -> Dict[str, float]:
    if merged_df is None or merged_df.empty:
        raise ValueError("merged_df is empty; no portfolio net value")
    series = merged_df["sum_net_value"].astype(float)
    if series.empty:
        raise ValueError("sum_net_value is empty")
    final_net = float(series.iloc[-1])
    start_net = float(series.iloc[0])
    cum_return = final_net / start_net - 1 if start_net else 0.0
    max_dd = float(compute_max_drawdown(series))
    return {
        "cum_return": cum_return,
        "max_drawdown": max_dd,
        "final_net_value": final_net,
    }


def _load_template() -> str:
    if not TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"Template not found: {TEMPLATE_PATH}")
    return TEMPLATE_PATH.read_text(encoding="utf-8")


def _build_strategy_prompt(
    request_text: str,
    constraints: List[Constraint],
    template: str,
    *,
    prev_metrics: Optional[Dict[str, float]] = None,
    failures: Optional[List[str]] = None,
    prev_code: Optional[str] = None,
) -> str:
    constraint_block = _format_constraints(constraints)
    metrics_block = json.dumps(prev_metrics or {}, ensure_ascii=False, indent=2)
    failure_block = "\n".join(failures or [])
    prompt = (
        "You are generating a trading strategy Python file.\n"
        "Output ONLY the complete .py file content, no explanation.\n\n"
        "Rules:\n"
        "1) Keep the template structure. Only edit <editable> blocks, STRATEGY_META, USE_INDEX_TIMING.\n"
        "2) Do not change the signal generation block.\n"
        "3) Do not use future data. Always sort by trade_date before rolling/shift.\n"
        "4) sort_spec columns must exist and be numeric.\n"
        "5) Keep imports as in the template; use strategies.strategy_utils helpers.\n"
        "6) Output must be a complete, syntactically valid Python file (no truncation).\n\n"
        f"User request:\n{request_text}\n\n"
        f"Constraints:\n{constraint_block}\n\n"
        f"Previous metrics:\n{metrics_block}\n\n"
        f"Failed constraints:\n{failure_block}\n\n"
        "Template:\n"
        "```python\n"
        f"{template}\n"
        "```\n\n"
    )
    if prev_code:
        prompt += "Previous strategy (for revision):\n```python\n" + prev_code + "\n```\n"
    return prompt


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _run_backtest(trade_func, start_time: str, end_time: str, fast_pipeline: bool) -> Dict[str, float]:
    clear_memory_outputs()
    merged_df = run_portfolio_backtest(
        start_time=start_time,
        end_time=end_time,
        trade_func=trade_func,
        fast_pipeline=fast_pipeline,
    )
    return _compute_metrics(merged_df)


def _promote_strategy(src_path: Path, name: str) -> Path:
    target_name = _slugify(name)
    target_path = ROOT / "strategies" / "builtin" / f"{target_name}.py"
    target_path.write_text(src_path.read_text(encoding="utf-8"), encoding="utf-8")
    return target_path


def _update_config_strategy(module_path: str) -> None:
    cfg_path = ROOT / "config" / "config.ini"
    text = cfg_path.read_text(encoding="utf-8")
    lines = text.splitlines()
    out = []
    in_strategy = False
    replaced = False
    for line in lines:
        if line.strip().startswith("[") and line.strip().endswith("]"):
            in_strategy = line.strip().lower() == "[strategy]"
        if in_strategy and line.strip().startswith("module"):
            out.append(f"module = {module_path}")
            replaced = True
        else:
            out.append(line)
    if not replaced:
        out.append("")
        out.append("[strategy]")
        out.append(f"module = {module_path}")
    cfg_path.write_text("\n".join(out) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="AI strategy workflow (Qwen)")
    parser.add_argument("--request", help="Natural language request text")
    parser.add_argument("--request-file", help="Path to request text file")
    parser.add_argument("--name", help="Strategy name hint")
    parser.add_argument("--max-iters", type=int, help="Max iteration count")
    parser.add_argument("--start-time", help="Backtest start (YYYYMMDD)")
    parser.add_argument("--end-time", help="Backtest end (YYYYMMDD)")
    parser.add_argument("--fast-pipeline", action="store_true", help="Force FAST_PIPELINE=1 for this run")
    parser.add_argument("--clear-outputs", action="store_true", help="Force CLEAR_OUTPUTS=1 for this run")
    parser.add_argument("--promote", action="store_true", help="Copy success strategy into strategies/builtin")
    parser.add_argument("--update-config", action="store_true", help="Update config.ini strategy.module on success")
    args = parser.parse_args()

    if args.fast_pipeline:
        os.environ["FAST_PIPELINE"] = "1"
    if args.clear_outputs:
        os.environ["CLEAR_OUTPUTS"] = "1"
    os.environ.setdefault("PLOT_NET_VALUE", "0")

    cfg = get_config(reload=True)
    ai_cfg = cfg.ai
    if ai_cfg.provider.lower() != "qwen":
        raise ValueError(f"Unsupported ai.provider={ai_cfg.provider!r}; only 'qwen' is supported.")
    print(f"[AI] API key loaded: {'yes' if ai_cfg.api_key else 'no'}")

    client = QwenClient(
        api_key=ai_cfg.api_key,
        model=ai_cfg.model,
        base_url=ai_cfg.base_url,
        timeout_sec=ai_cfg.timeout_sec,
    )

    request_text = _read_request(args)
    constraints = _heuristic_constraints(request_text)
    if not constraints:
        constraints = _llm_parse_constraints(client, request_text)
    if not constraints:
        raise ValueError("No constraints found. Please include explicit targets like 累计收益率>100%。")

    max_iters = args.max_iters or ai_cfg.max_iters
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    name_hint = _slugify(args.name or "ai_strategy")

    print("[AI] Constraints:")
    for line in _format_constraints(constraints).splitlines():
        print(f"  {line}")

    run_dir = Path(ai_cfg.output_dir) / f"{run_id}_{name_hint}"
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f"[AI] Run directory: {run_dir}")
    (run_dir / "iterations").mkdir(parents=True, exist_ok=True)
    (run_dir / "request.txt").write_text(request_text, encoding="utf-8")
    _write_json(run_dir / "constraints.json", {"constraints": [c.__dict__ for c in constraints]})

    template = _load_template()
    prev_code = None
    prev_metrics = None
    failures = None

    start_time = args.start_time or cfg.backtest.start_time
    end_time = args.end_time or cfg.backtest.end_time
    fast_pipeline = bool(cfg.run.fast_pipeline)

    for i in range(1, max_iters + 1):
        iter_dir = run_dir / "iterations" / f"iter_{i:03d}"
        iter_dir.mkdir(parents=True, exist_ok=True)
        print(f"[AI] Iteration {i}/{max_iters}...")

        prompt = _build_strategy_prompt(
            request_text,
            constraints,
            template,
            prev_metrics=prev_metrics,
            failures=failures,
            prev_code=prev_code,
        )
        response = client.chat(
            [
                {"role": "system", "content": "You output code only."},
                {"role": "user", "content": prompt},
            ],
            temperature=ai_cfg.temperature,
            max_tokens=ai_cfg.max_tokens,
        )
        (iter_dir / "raw_response.txt").write_text(response, encoding="utf-8")
        code = _extract_code(response)
        if "class Strategy" not in code:
            raise ValueError("Generated code missing class Strategy.")
        try:
            compile(code, "<strategy>", "exec")
        except Exception as e:
            (iter_dir / "compile_error.txt").write_text(str(e), encoding="utf-8")
            prev_metrics = None
            failures = [f"compile_error: {e}"]
            prev_code = code
            print(f"[AI] Compile error: {e}")
            continue

        strategy_path = iter_dir / f"{name_hint}_iter_{i:03d}.py"
        strategy_path.write_text(code, encoding="utf-8")

        strategy = load_strategy(str(strategy_path))
        set_strategy_module(strategy)

        try:
            metrics = _run_backtest(strategy.trade_function, start_time, end_time, fast_pipeline)
        except Exception as e:
            metrics = {"error": str(e)}

        _write_json(iter_dir / "metrics.json", metrics)

        if "error" in metrics:
            print(f"[AI] Backtest failed: {metrics['error']}")
            prev_metrics = None
            failures = [metrics["error"]]
            prev_code = code
            continue

        ok, failures = _check_constraints(metrics, constraints)
        print(f"[AI] Metrics: cum_return={metrics['cum_return']:.4f}, max_drawdown={metrics['max_drawdown']:.4f}")
        prev_metrics = metrics
        prev_code = code

        if ok:
            print("[AI] Constraints satisfied.")
            success_dir = run_dir / "success"
            success_dir.mkdir(exist_ok=True)
            final_path = success_dir / f"{name_hint}.py"
            final_path.write_text(code, encoding="utf-8")
            _write_json(success_dir / "metrics.json", metrics)

            promote = args.promote or ai_cfg.promote_on_success
            if promote:
                promoted = _promote_strategy(final_path, name_hint)
                if args.update_config:
                    module_path = f"strategies.builtin.{promoted.stem}"
                    _update_config_strategy(module_path)
            return 0
        else:
            for fail in failures or []:
                print(f"[AI] Not met: {fail}")

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
