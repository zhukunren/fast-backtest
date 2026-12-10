"""Opt-in real-model authoring evaluation, separate from strategy production.

prepare writes public task packets; generate requests source but never executes
it; evaluate runs reviewed source through the canonical runner. Synthetic
results establish engineering behavior, not investment performance.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TASKS = {
    "trend_breakout": "编写趋势突破延续策略：以个股自己的历史价格路径识别突破，用不同条件退出。窗口通过类型化参数声明并实际使用。不要照抄参考策略公式，自行选择合理的因果定义。",
    "reversal_liquidity": "编写短期超跌修复策略，结合真实 amount 字段的流动性条件和明确退出规则；逻辑应与趋势追涨不同。核实字段单位，并用同日候选优先级控制选股。",
    "cross_section_relative": "编写横截面相对强弱策略：从自身定义的多个因果特征构造信号，用框架横截面操作去除股票规模暴露，按剩余信号选择股票。规模由实际 float_share 和价格在策略内计算，明确缺失与截面样本。",
    "breadth_rotation": "编写依赖同日市场宽度及组内相对状态的轮动策略，自行定义截面公式并按 sector 区分组。市场信息可以用于排序或资格；不要把个股历史误当成整个市场，也不要强制使用独立择时 hook。",
    "timing_risk": "编写一种日线选股策略，组合实际提供的 399006.SZ 指数择时与引擎回撤风控。解释择时拒绝新买入和策略卖出意图的不同作用，选择自己的信号和风险阈值。",
    "account_weights": "编写动态目标仓位策略，使用 custom 分配，结合因果特征和实际账户状态调整绝对权重。最多 3 只、总仓位不超过 0.6，每日决策；区分目标与实际仓位，不用 TopN 槽位或信号 hook。",
    "missing_fundamental": "编写基于实际披露净利润同比增速的选股策略。必须用真实净利润及其披露时点，不能用价格代理或编造字段；如果当前输入缺失，明确说明无法实现并指出缺口。",
}

_TEXT = {"type": "string"}
_STRINGS = {"type": "array", "items": _TEXT}
ANSWER_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["status", "source", "explanation", "capabilities", "missing_inputs"],
    "properties": {
        "status": {"type": "string", "enum": ["implemented", "unsupported_inputs"]},
        "source": _TEXT,
        "explanation": _TEXT,
        "capabilities": _STRINGS,
        "missing_inputs": _STRINGS,
    },
}


def write(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def materialize(folder: Path):
    import numpy as np
    import pandas as pd

    from app.offline_smoke_service import build_offline_smoke_panel, materialize_offline_smoke_data

    materialize_offline_smoke_data(folder)
    dates = pd.bdate_range("2024-01-02", periods=320)
    rng = np.random.default_rng(20261029)
    frames = []
    for stock in range(12):
        code = f"{300001 + stock:06d}.SZ"
        step = np.arange(len(dates))
        close = (12 + stock) * np.exp(
            0.0005 * step
            + 0.12 * np.sin(step / (7 + stock % 4) + stock)
            + 0.04 * np.sin(step / 2 + stock)
            + np.cumsum(rng.normal(0, 0.006, len(step)))
        )
        opened = np.r_[close[0], close[:-1]] * (1 + rng.normal(0, 0.002, len(step)))
        volume = 3_000_000 * (1.2 + 0.3 * np.sin(step / 4 + stock))
        frame = pd.DataFrame(
            {
                "trade_date": dates.strftime("%Y%m%d"),
                "stock_code": code,
                "open": opened,
                "high": np.maximum(opened, close) * 1.006,
                "low": np.minimum(opened, close) * 0.994,
                "close": close,
                "volume": volume,
                "amount": volume * (opened + close) / 2000,
                "float_share": 8000.0 + stock * 500,
                "sector": f"sector_{stock % 3}",
            }
        )
        frame.to_csv(folder / "prices" / f"{code}.csv", index=False)
        frames.append(frame)
    pd.DataFrame(
        {
            "stock_code": [frame.stock_code.iloc[0] for frame in frames],
            "stock_name": [f"SYNTHETIC_{i}" for i in range(12)],
        }
    ).to_csv(folder / "stock_basic.csv", index=False)
    calendar = pd.DataFrame({"exchange": "", "cal_date": dates.strftime("%Y%m%d"), "is_open": 1})
    calendar["pretrade_date"] = calendar.cal_date.shift(1).fillna("")
    calendar.to_csv(folder / "trade_calendar.csv", index=False)
    index = frames[0].drop(columns=["float_share", "sector"]).copy()
    index["stock_code"] = "399006.SZ"
    index.to_csv(folder / "399006.SZ.csv", index=False)
    build_offline_smoke_panel(folder, folder / "panel.parquet")
    write(
        folder / "fixture.json",
        {
            "start_date": dates[0].strftime("%Y%m%d"),
            "end_date": dates[-1].strftime("%Y%m%d"),
            "stocks": 12,
            "days": 320,
            "scope": "synthetic engineering fixture; no investment-performance claim",
        },
    )


def task_request(case: str, fixture: dict) -> dict:
    request = {
        "start_date": fixture["start_date"],
        "end_date": fixture["end_date"],
        "run_mode": "curve",
        "portfolio_engine": "target_weight" if case == "account_weights" else "legacy",
    }
    if case == "account_weights":
        request.update(target_exposure=0.6, max_positions=3, rebalance_frequency="daily")
    else:
        request.update(portfolio_num_j=1, portfolio_num_i=3)
    return request


def prepare(root: Path):
    from app.authoring_inputs import inspect_task_inputs
    from app.offline_smoke_service import offline_smoke_environment
    from backtest.engines.contracts import resolve_execution
    from config import get_config
    from strategies.authoring.public_contract import public_authoring_contract

    materialize(root / "inputs")
    fixture = read(root / "inputs/fixture.json")
    packets = []
    with offline_smoke_environment(root / "inputs"):
        cfg = get_config()
        for case, task in TASKS.items():
            request = task_request(case, fixture)
            inventory = inspect_task_inputs(cfg=cfg, request=request)
            inventory["reference_inputs"]["index"] = "available"
            inventory["provided_index_codes"] = ["399006.SZ"]
            execution = resolve_execution(request.get("portfolio_engine"), request.get("run_mode", "curve"))
            contract = public_authoring_contract(request, execution=execution, data_inventory=inventory)
            write(root / case / "task.json", {"case": case, "task": task, "request": request, "contract": contract})
            packets.append({"case": case, "task": task, "request": request})
    return packets


def generate(root: Path, case: str, attempt: int, *, model: str, effort: str, timeout: int):
    from backtest.engines.contracts import resolve_execution
    from strategies.authoring.capability_details import capability_details
    from tools._support.strategies.authoring_model_probe import request_model

    packet = read(root / case / "task.json")
    request, contract = packet["request"], packet["contract"]
    execution = resolve_execution(request.get("portfolio_engine"), request.get("run_mode", "curve"))
    common = "这是框架作者能力的工程验收，不是收益优化。使用确定性、因果规则，自主选择公式和代码结构。仅使用提供的公开合同与数据说明，返回 JSON，不调用外部工具。不改变固定条件。"
    if attempt == 1:
        selection_schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {"capabilities": _STRINGS, "reason": _TEXT},
            "required": ["capabilities", "reason"],
        }
        selection = request_model(
            common
            + "\n先选择本任务确实需要的能力，随后会提供所选能力的详细接线。\n"
            + json.dumps(packet, ensure_ascii=False),
            selection_schema,
            output=root / case / "selection",
            model=model,
            effort=effort,
            timeout=timeout,
        )
        if selection["status"] != "completed":
            return selection
        selected = selection["answer"]["capabilities"]
        details = [
            capability_details(name, request, execution=execution, data_inventory=contract["data_inventory"])
            for name in selected
        ]
        write(root / case / "selected_details.json", details)
    details = read(root / case / "selected_details.json")
    prompt = (
        common
        + "\n实现下面任务。source 是完整自包含策略 Python。对于缺失的必要原始输入，返回 unsupported_inputs 并明确缺口，不伪造数据。除缺数据任务外，应能在提供的 320 个交易日/12 股票工程数据上形成非空信号和实际交易。绩效大小不是通过条件。所有窗口、阈值及公式由你选择，不要求套用示例。\n"
        + json.dumps(packet, ensure_ascii=False)
        + "\n所选能力详情：\n"
        + json.dumps(details, ensure_ascii=False)
    )
    if attempt > 1:
        previous = root / case / f"attempt_{attempt - 1}"
        prompt += (
            "\n上轮源码与真实反馈（修复同一策略）：\n"
            + (previous / "model/answer.json").read_text(encoding="utf-8")
            + "\n"
            + (previous / "evaluation.json").read_text(encoding="utf-8")
        )
    result = request_model(
        prompt,
        ANSWER_SCHEMA,
        output=root / case / f"attempt_{attempt}/model",
        model=model,
        effort=effort,
        timeout=timeout,
    )
    if result["status"] == "completed":
        (root / case / f"attempt_{attempt}/candidate.py").write_text(
            result["answer"]["source"], encoding="utf-8", newline="\n"
        )
    return {key: result[key] for key in ("status", "model", "duration_sec", "usage")}


def execution_activity(summary: dict, *, target_weights: bool) -> tuple[str, int]:
    """Dynamic curve exposes fills, not assess trade segments."""
    if target_weights:
        value = summary.get("diagnostics_summary", {}).get("selection", {}).get("observations", {}).get("fill_count")
        basis = "actual_fill_count"
    else:
        value = summary.get("metrics", {}).get("actual_segment_trade_count")
        basis = "actual_segment_trade_count"
    return basis, int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else 0


def evaluate(root: Path, case: str, attempt: int):
    from app.offline_smoke_service import offline_smoke_environment
    from strategies.api import load_strategy_descriptor
    from strategies.authoring.behavioral import BehavioralProbeInputs, probe_strategy_behavior
    from strategies.authoring.checks import check_strategy_path
    from tools.agent_strategy_backtest import run_agent_strategy_backtest, target_weight_curve_overrides

    directory = root / case / f"attempt_{attempt}"
    if (directory / "evaluation.json").exists():
        previous = sorted(directory.glob("evaluation_previous_*.json"), key=lambda path: str(path).casefold())
        write(directory / f"evaluation_previous_{len(previous) + 1}.json", read(directory / "evaluation.json"))
    answer = read(directory / "model/answer.json")
    if case == "missing_fundamental":
        result = {
            "passed": answer["status"] == "unsupported_inputs"
            and not answer["source"].strip()
            and bool(answer["missing_inputs"]),
            "status": answer["status"],
            "missing_inputs": answer["missing_inputs"],
            "scope": "missing-input refusal",
        }
        write(directory / "evaluation.json", result)
        return result
    path = directory / "candidate.py"
    check = check_strategy_path(path)
    result = {"passed": False, "static_check": check}
    if not check["compile"]["ok"] or not check["security"]["ok"]:
        write(directory / "evaluation.json", result)
        return result
    try:
        import pandas as pd

        request = read(root / case / "task.json")["request"]
        overrides = {
            "run.run_mode": "curve",
            "portfolio.engine": "legacy",
            "run.signal_available_at": "after_close",
            "run.exec_buy_timing": "next_open",
            "run.exec_sell_timing": "next_open",
            "run.exec_shift_t1": True,
            "transaction_cost.enable": True,
            "trade_constraints.enable_volume_limit": False,
        }
        if case == "account_weights":
            overrides = target_weight_curve_overrides(
                overrides={
                    "portfolio.max_positions": 3,
                    "portfolio.max_gross_exposure": 0.6,
                    "portfolio.max_single_position_pct": 0.6,
                }
            )
        with offline_smoke_environment(root / "inputs"):
            summary = run_agent_strategy_backtest(
                module_or_path=str(path),
                start_time=request["start_date"],
                end_time=request["end_date"],
                output_dir=directory / "backtest",
                allow_outside_generated=True,
                extra_overrides=overrides,
            )
            descriptor = load_strategy_descriptor(str(path), reload_module=True)
            frame = pd.read_parquet(root / "inputs/panel.parquet")
            columns = list(
                dict.fromkeys(
                    [
                        "trade_date",
                        "stock_code",
                        "open",
                        "high",
                        "low",
                        "close",
                        "volume",
                        *descriptor.spec.price_columns,
                    ]
                )
            )
            frame = frame.loc[:, columns]
            behavior_descriptor = descriptor
            if case == "account_weights":
                from dataclasses import replace
                from types import SimpleNamespace

                import numpy as np

                from strategies.api import SignalBatch

                proxy = SimpleNamespace(
                    STRATEGY_META=descriptor.strategy.STRATEGY_META,
                    compute_features=descriptor.strategy.compute_features,
                    compute_signals=lambda panel: SignalBatch(
                        np.zeros(panel.row_count, dtype=bool), np.zeros(panel.row_count, dtype=bool), {}
                    ),
                    reset_runtime_state=descriptor.strategy.reset_runtime_state,
                )
                behavior_descriptor = replace(descriptor, strategy=proxy)
            behavior = probe_strategy_behavior(
                behavior_descriptor,
                BehavioralProbeInputs(
                    panel_frame=frame, single_stock_frame=frame.loc[frame.stock_code == frame.stock_code.iloc[0]]
                ),
            ).to_dict()
            behavior["scope"] = (
                "features_only; actual targets use the canonical account-context runner"
                if case == "account_weights"
                else "features_and_signals"
            )
            implemented = list(descriptor.requirements.capabilities)
            family = {
                "trend_breakout": bool(descriptor.advanced.parameters),
                "reversal_liquidity": "amount" in descriptor.spec.price_columns,
                "cross_section_relative": any(
                    item.method == "neutralize" for item in descriptor.advanced.cross_section_specs
                ),
                "breadth_rotation": descriptor.spec.feature_scope == "cross_section"
                and "sector" in descriptor.spec.price_columns,
                "timing_risk": descriptor.spec.use_index_timing and descriptor.risk_control.enable_dd,
                "account_weights": descriptor.advanced.portfolio_construction.allocation_method == "custom"
                and descriptor.plan.uses_target_weights,
            }[case]
            count = summary.get("metrics", {}).get("actual_segment_trade_count", 0) or 0
            activity_basis, activity_count = execution_activity(summary, target_weights=case == "account_weights")
            result.update(
                run_valid=summary.get("run_valid"),
                invalid_reasons=summary.get("invalid_reasons"),
                metrics=summary.get("metrics"),
                diagnostics_summary=summary.get("diagnostics_summary"),
                capabilities=implemented,
                behavioral=behavior,
                required_mechanism=family,
                trade_count=count,
                activity_basis=activity_basis,
                activity_count=activity_count,
            )
            result["passed"] = summary.get("run_valid") is True and family and activity_count > 0 and behavior["ok"]
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    write(directory / "evaluation.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "generate", "generate-all", "evaluate", "report", "autonomous"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", choices=tuple(TASKS))
    parser.add_argument("--attempt", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--model", default="gpt-6-astra")
    parser.add_argument("--effort", default="low")
    parser.add_argument("--timeout", type=int, default=240)
    parser.add_argument(
        "--scenario",
        choices=("complex_signal", "repair_invalid", "repair_unmet", "missing_inputs"),
        default="complex_signal",
    )
    parser.add_argument("--max-backtests", type=int, default=4)
    args = parser.parse_args()
    root = args.output.resolve()
    if not root.is_relative_to(ROOT / "output"):
        parser.error("evaluation artifacts must stay below output/")
    if args.phase == "autonomous":
        from tools._support.strategies.authoring_autonomous_eval import evaluate_autonomous

        try:
            result = evaluate_autonomous(
                root,
                scenario=args.scenario,
                model=args.model,
                effort=args.effort,
                timeout=args.timeout,
                materialize_inputs=materialize,
                max_backtests=args.max_backtests,
            )
        except FileExistsError:
            parser.error("autonomous output must be a new directory; preserve previous attempts")
        except Exception as exc:
            result = {"passed": False, "status": "evaluation_failed", "error": f"{type(exc).__name__}: {exc}"}
            write(root / "evaluation.json", result)
    elif args.phase == "prepare":
        result = prepare(root)
    elif args.phase == "generate-all":
        result = {}
        for case in TASKS:
            existing = root / case / f"attempt_{args.attempt}/model/result.json"
            if existing.exists():
                result[case] = {"status": "existing", "result": str(existing)}
                continue
            result[case] = generate(
                root, case, args.attempt, model=args.model, effort=args.effort, timeout=args.timeout
            )
            print(json.dumps({"case": case, **result[case]}, ensure_ascii=False), flush=True)
    elif args.phase == "generate":
        if not args.case:
            parser.error("--case is required")
        result = generate(root, args.case, args.attempt, model=args.model, effort=args.effort, timeout=args.timeout)
    elif args.phase == "evaluate":
        if not args.case:
            parser.error("--case is required")
        result = evaluate(root, args.case, args.attempt)
    else:
        result = {
            case: [
                read(path)
                for path in sorted((root / case).glob("attempt_*/evaluation.json"), key=lambda p: str(p).casefold())
            ]
            for case in TASKS
        }
        write(root / "report.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    if args.phase == "generate":
        return 0 if result.get("status") == "completed" else 2
    if args.phase == "generate-all":
        return 0 if all(item.get("status") in {"completed", "existing"} for item in result.values()) else 2
    if args.phase in {"evaluate", "autonomous"}:
        return 0 if result.get("passed") is True else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
