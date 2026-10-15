"""Fixed request, source, description and qualification contracts for Web authoring."""

from __future__ import annotations

import ast
import hashlib
import json
import math
import re
from datetime import datetime
from pathlib import Path

from web.codex_memory import memory_authoring_guidance
from web.library_metadata_contract import (
    validate_indicators,
    validate_investor_explanation,
    validate_profile,
    validate_runtime,
)

PROFILE_FIELDS = ("title", "summary", "buy_logic", "sell_logic", "position_text", "style_label")
ENGINE_LABELS = {
    "slot_broker": ("独立槽位", "每个槽位独立保管资金，卖出后沿用原槽位余额买入。"),
    "slot": ("槽位现金组合", "按组合数量与每组持仓管理槽位现金。"),
    "broker": ("组合现金池", "按组合账户处理现金、订单和部分成交。"),
    "legacy": ("历史收益率口径", "按历史分段收益率计算，适合研究对照。"),
    "fixed_rebalance": ("固定权重再平衡", "按预设股票权重定期调仓，账户现金由组合统一管理。"),
    "target_weight": ("动态目标权重", "策略根据实际账户生成目标权重，次日开盘执行。"),
}
SELECTABLE_ENGINES = ("slot_broker", "fixed_rebalance", "target_weight")
SYMBOL_PATTERN = re.compile(r"^\d{6}\.(SH|SZ)$")


def authoring_capabilities() -> dict:
    from backtest.engines.registry import engine_registration

    return {
        "engines": [
            {
                "id": key,
                "label": ENGINE_LABELS[key][0],
                "description": ENGINE_LABELS[key][1],
                "modes": sorted(engine_registration(key).supported_modes),
            }
            for key in SELECTABLE_ENGINES
        ],
        "modes": [
            {"id": "curve", "label": "组合净值回测", "description": "验证组合收益、回撤及适用的交易胜率目标。"},
            {"id": "assess", "label": "交易评估", "description": "以交易胜率为目标，不以缺失的组合净值指标判定达标。"},
            {
                "id": "single",
                "label": "单股调试",
                "description": "检查指定股票的独立信号接口，不作为组合达标或安装依据。",
            },
        ],
    }


def _integer(value: object, key: str, maximum: int) -> int:
    if isinstance(value, bool) or int(value) != float(value) or not 1 <= int(value) <= maximum:
        raise ValueError(f"{key} 必须为 1-{maximum} 的整数")
    return int(value)


def _weights(value: object) -> dict[str, float]:
    if not isinstance(value, dict) or not 1 <= len(value) <= 20:
        raise ValueError("固定组合需要 1-20 个股票权重")
    result = {}
    for symbol, weight in sorted(value.items(), key=lambda item: str(item[0]).casefold()):
        if not isinstance(symbol, str) or not SYMBOL_PATTERN.fullmatch(symbol):
            raise ValueError("股票代码须为六位数字及 .SH/.SZ 后缀")
        if isinstance(weight, bool) or not math.isfinite(float(weight)) or not 0 < float(weight) <= 1:
            raise ValueError("股票权重须大于 0 且不超过 100%")
        result[symbol] = float(weight)
    if not math.isclose(math.fsum(result.values()), 1, rel_tol=0, abs_tol=1e-9):
        raise ValueError("固定组合总权重须为 100%，框架不自动归一化")
    return result


RESPONSE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["source", "description"],
    "properties": {
        "source": {"type": "string"},
        "description": {
            "type": "string",
            "description": "JSON encoded schema_version=2 strategy description, excluding source binding",
        },
    },
}


def normalize_request(data: object) -> dict:
    from backtest.engines.registry import engine_registration

    if not isinstance(data, dict):
        raise ValueError("请求必须是 JSON 对象")
    allowed = {
        "requirement",
        "model",
        "start_date",
        "end_date",
        "iterations",
        "portfolio_num_j",
        "portfolio_num_i",
        "min_return",
        "max_drawdown",
        "min_win_rate",
        "portfolio_engine",
        "run_mode",
        "single_stock_code",
        "target_weights",
        "rebalance_frequency",
        "target_exposure",
        "max_positions",
    }
    if set(data) - allowed:
        raise ValueError("请求包含不支持的字段")
    mode = data.get("run_mode", "curve")
    if mode not in {"curve", "assess", "single"}:
        raise ValueError("运行模式必须为 curve、assess 或 single")
    engine = data.get("portfolio_engine", None if mode == "single" else "slot_broker")
    if mode == "single":
        if engine is not None:
            raise ValueError("单股模式不使用组合引擎")
    elif engine not in ENGINE_LABELS:
        raise ValueError("不支持的组合方式")
    elif mode not in engine_registration(engine).supported_modes:
        raise ValueError("所选组合方式不支持此运行模式")
    requirement = str(data.get("requirement") or ("固定权重组合" if engine == "fixed_rebalance" else "")).strip()
    if not 1 <= len(requirement) <= 12000:
        raise ValueError("策略要求需为 1-12000 个字符")
    result = {
        "requirement": requirement,
        "model": str(data.get("model") or "").strip(),
        "portfolio_engine": engine,
        "run_mode": mode,
    }
    for key in ("start_date", "end_date"):
        text = str(data.get(key) or "").replace("-", "")
        parsed = datetime.strptime(text, "%Y%m%d")
        if parsed.strftime("%Y%m%d") != text:
            raise ValueError("回测日期无效")
        result[key] = text
    if result["start_date"] > result["end_date"]:
        raise ValueError("结束日期必须不早于开始日期")
    if result["end_date"] > datetime.now().strftime("%Y%m%d"):
        raise ValueError("结束日期不能晚于今天")
    result["iterations"] = 1 if engine == "fixed_rebalance" else _integer(data.get("iterations", 20), "iterations", 40)
    if mode != "single" and engine not in {"target_weight", "fixed_rebalance"}:
        for key, default in (("portfolio_num_j", 3), ("portfolio_num_i", 2)):
            result[key] = _integer(data.get(key, default), key, 20)
    elif any(data.get(key) is not None for key in ("portfolio_num_j", "portfolio_num_i")):
        raise ValueError("此模式不使用组合槽位参数")
    if mode == "single":
        symbol = data.get("single_stock_code")
        if not isinstance(symbol, str) or not SYMBOL_PATTERN.fullmatch(symbol):
            raise ValueError("单股模式需要有效的 .SH/.SZ 股票代码")
        result["single_stock_code"] = symbol
    elif data.get("single_stock_code") is not None:
        raise ValueError("只有单股模式可指定单股代码")
    if engine == "fixed_rebalance":
        result["target_weights"] = _weights(data.get("target_weights"))
        frequency = data.get("rebalance_frequency", "month_start")
        if frequency not in {"daily", "week_start", "month_start"}:
            raise ValueError("固定组合调仓频率须为 daily、week_start 或 month_start")
        result["rebalance_frequency"] = frequency
    elif engine == "target_weight":
        exposure = data.get("target_exposure", 1)
        if isinstance(exposure, bool) or not math.isfinite(float(exposure)) or not 0 < float(exposure) <= 1:
            raise ValueError("动态目标总仓位须大于 0 且不超过 100%")
        result["target_exposure"] = float(exposure)
        result["max_positions"] = _integer(data.get("max_positions", 5), "max_positions", 20)
        frequency = data.get("rebalance_frequency", "daily")
        if frequency not in {"daily", "week_end", "month_end"}:
            raise ValueError("动态组合调仓频率须为 daily、week_end 或 month_end")
        result["rebalance_frequency"] = frequency
    if engine != "fixed_rebalance" and data.get("target_weights") is not None:
        raise ValueError("只有固定组合可指定固定权重")
    if engine != "target_weight" and any(data.get(key) is not None for key in ("target_exposure", "max_positions")):
        raise ValueError("动态权重参数仅适用于动态目标权重")
    if engine not in {"fixed_rebalance", "target_weight"} and data.get("rebalance_frequency") is not None:
        raise ValueError("所选组合不使用调仓频率参数")
    for key in ("min_return", "max_drawdown", "min_win_rate"):
        raw = data.get(key)
        if raw is None or raw == "":
            result[key] = None
            continue
        value = float(raw)
        if isinstance(raw, bool) or not math.isfinite(value) or value < 0 or (key != "min_return" and value > 1):
            raise ValueError(f"{key} 无效")
        result[key] = value
    if mode in {"assess", "single"} and any(result[key] is not None for key in ("min_return", "max_drawdown")):
        raise ValueError("此运行模式不接受组合收益或回撤目标")
    if (mode == "single" or engine == "fixed_rebalance") and result["min_win_rate"] is not None:
        raise ValueError("此模式不接受交易胜率目标")
    if mode != "single" and all(result[key] is None for key in ("min_return", "max_drawdown", "min_win_rate")):
        raise ValueError("至少设置一个绩效目标")
    return result


def execution_overrides(request: dict) -> dict:
    mode = request.get("run_mode", "curve")
    engine = request.get("portfolio_engine", "slot_broker")
    overrides = {
        "run.run_mode": mode,
        "portfolio.engine": engine or "legacy",
        "transaction_cost.enable": True,
        "backtest.exclude_bj": True,
        "backtest.exclude_st": True,
    }
    if mode == "single":
        overrides["backtest.default_stock_code"] = request["single_stock_code"]
    if engine == "fixed_rebalance":
        overrides.update(
            {
                "fixed_rebalance.target_weights": json.dumps(request["target_weights"], sort_keys=True),
                "fixed_rebalance.symbol_type": "stock",
                "fixed_rebalance.rebalance_frequency": request["rebalance_frequency"],
                "fixed_rebalance.normalize_weights": False,
                "fixed_rebalance.rebalance_dates": "",
                "fixed_rebalance.buy_price_col": "open",
                "fixed_rebalance.sell_price_col": "open",
                "fixed_rebalance.mark_price_col": "close",
            }
        )
    if engine == "target_weight":
        from tools.agent_strategy_backtest import target_weight_execution_overrides

        overrides = target_weight_execution_overrides(run_mode=mode, overrides=overrides)
        overrides.update(
            {
                "portfolio.max_positions": request["max_positions"],
                "portfolio.max_gross_exposure": request["target_exposure"],
                "portfolio.max_single_position_pct": request["target_exposure"],
            }
        )
    return overrides


def _source_meta(tree: ast.Module) -> dict:
    values = {}
    nodes = list(tree.body)
    nodes.extend(
        node
        for owner in tree.body
        if isinstance(owner, ast.ClassDef) and owner.name == "Strategy"
        for node in owner.body
    )
    for node in nodes:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                try:
                    values[target.id] = (
                        values[node.value.id] if isinstance(node.value, ast.Name) else ast.literal_eval(node.value)
                    )
                except (KeyError, ValueError, TypeError):
                    continue
    meta = values.get("STRATEGY_META")
    if not isinstance(meta, dict):
        raise ValueError("策略需要字面量 STRATEGY_META")
    return meta


def _validate_meta(meta: dict, request: dict) -> None:
    mode = request.get("run_mode", "curve")
    engine = request.get("portfolio_engine", "slot_broker")
    expected_mode = "single" if mode == "single" else "fixed_rebalance" if engine == "fixed_rebalance" else "panel"
    if meta.get("execution_mode") != expected_mode:
        raise ValueError("策略接口与固定运行模式不一致")
    if engine == "target_weight":
        if any(key in meta for key in ("portfolio_num_j", "portfolio_num_i", "top_n", "sort_spec")):
            raise ValueError("动态目标权重不能声明 TopN 或槽位参数")
        construction = meta.get("portfolio_construction")
        expected = {
            "mode": "target_weight",
            "target_exposure": request["target_exposure"],
            "max_positions": request["max_positions"],
            "rebalance_frequency": request["rebalance_frequency"],
        }
        if not isinstance(construction, dict) or any(construction.get(key) != value for key, value in expected.items()):
            raise ValueError("动态目标权重条件与用户选择不一致")
    elif engine != "fixed_rebalance":
        if any(
            meta.get(key) != (1 if mode == "single" else request[key]) for key in ("portfolio_num_j", "portfolio_num_i")
        ):
            raise ValueError("策略组合槽位必须与固定回测条件一致")


def validate_candidate(response: object, request: dict) -> tuple[str, dict]:
    if not isinstance(response, dict):
        raise ValueError("策略生成结果必须为 source/description JSON 对象")
    source = response.get("source")
    if not isinstance(source, str) or not source.strip() or len(source.encode("utf-8")) > 200000:
        raise ValueError("未生成有效策略源码")
    from strategies.installation_validation import validate_strategy_source

    validate_strategy_source(source, source_name="strategy.py")
    tree = ast.parse(source)
    _validate_meta(_source_meta(tree), request)
    if request.get("run_mode") != "single" and request.get("portfolio_engine") != "fixed_rebalance":
        _validate_panel_feature_wiring(tree)
        _validate_feature_formula_projections(tree)
    description = response.get("description")
    if isinstance(description, str):
        description = json.loads(description)
    if isinstance(description, dict):
        description = dict(description)
    if not isinstance(description, dict):
        raise ValueError("策略说明必须是 JSON 对象")
    errors = validate_profile(description.get("profile")) + validate_runtime(description.get("runtime"))
    errors += validate_indicators(description.get("indicators")) + validate_investor_explanation(
        description.get("investor_explanation")
    )
    for side in ("buy", "sell"):
        if not isinstance(description.get(side), (list, dict)) or not description[side]:
            errors.append(f"{side} 必须非空")
    if errors:
        raise ValueError("；".join(errors[:8]))
    method = "user_fixed_allocation" if request.get("portfolio_engine") == "fixed_rebalance" else "llm_source_review"
    description.update(schema_version=2, authoring={"method": method, "language": "zh-CN"})
    description["source"] = {"file": "strategy.py", "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest()}
    return source, description


def _validate_panel_feature_wiring(tree: ast.Module) -> None:
    """Reject known missing/retired wiring without executing model code in Web."""
    class_wiring = any(
        isinstance(target, ast.Name) and target.id == "FEATURE_GRAPH"
        for cls in ast.walk(tree)
        if isinstance(cls, ast.ClassDef)
        for node in cls.body
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
    )
    module_wiring = any(
        isinstance(node, (ast.Assign, ast.AnnAssign))
        and any(
            isinstance(target, ast.Attribute) and target.attr == "FEATURE_GRAPH"
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
        )
        for node in ast.walk(tree)
    )
    if not class_wiring and not module_wiring:
        raise ValueError(
            "panel 策略缺少共享 FEATURE_GRAPH 装配：使用 build_shared_panel_feature_graph 声明真实输入和全部特征输出，并绑定 Strategy.FEATURE_GRAPH；仅实现 compute_features/compute_signals 不足以运行生产回测"
        )
    legacy_names = {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        and node.module in {"strategies.api", "strategies.protocol", "strategies.feature_graph"}
        for alias in node.names
        if alias.name == "FeatureGraph"
    }
    if any(
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in legacy_names
        for node in ast.walk(tree)
    ):
        raise ValueError(
            "旧版 FeatureGraph 仅供作者兼容测试，不能用于生产 descriptor；请使用 build_shared_panel_feature_graph 或 SharedFeatureGraph/SharedFeatureNodeSpec"
        )


def _validate_feature_formula_projections(tree: ast.Module) -> None:
    """Reject literal key-dropping returns in DataFrame feature callbacks.

    This is intentionally a narrow, non-executing check. Dynamic projections
    and array-native FeatureBatch hooks still use the runtime alignment check.
    """
    adapters = {
        alias.asname or alias.name
        for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module == "strategies.api"
        for alias in node.names
        if alias.name == "compute_feature_batch"
    }
    builders = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or node.func.id not in adapters:
            continue
        builder = (
            node.args[1]
            if len(node.args) > 1
            else next((item.value for item in node.keywords if item.arg == "builder"), None)
        )
        if isinstance(builder, ast.Name):
            builders.add(builder.id)
    for function in tree.body:
        if not isinstance(function, ast.FunctionDef) or function.name not in builders:
            continue
        pending = list(function.body)
        while pending:
            node = pending.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                continue
            pending.extend(ast.iter_child_nodes(node))
            if not isinstance(node, ast.Return):
                continue
            value = node.value
            if isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute) and value.func.attr == "copy":
                value = value.func.value
            if not isinstance(value, ast.Subscript):
                continue
            columns = value.slice
            if isinstance(value.value, ast.Attribute) and value.value.attr == "loc":
                if not isinstance(columns, ast.Tuple) or len(columns.elts) != 2:
                    continue
                columns = columns.elts[1]
            if not isinstance(columns, (ast.List, ast.Tuple)) or not all(
                isinstance(item, ast.Constant) and isinstance(item.value, str) for item in columns.elts
            ):
                continue
            missing = sorted({"stock_code", "trade_date"} - {item.value for item in columns.elts}, key=str.casefold)
            if missing:
                raise ValueError(
                    f"{function.name} 的 DataFrame 返回值缺少 panel 键 {missing}；"
                    "请返回包含原始 stock_code、trade_date 和派生特征的完整对齐 DataFrame，"
                    "例如 out.loc[:, ['stock_code', 'trade_date', 'ret_1']]，不能仅返回特征列。"
                    "compute_feature_batch 会提取派生特征；FEATURE_GRAPH.output_names 不包含两个键列。"
                )


def valid_backtest(summary: dict, request: dict) -> bool:
    if not isinstance(summary, dict) or summary.get("ok") is not True or summary.get("status") != "completed":
        return False
    audit = summary.get("audit")
    contract = summary.get("contract_check")
    if not isinstance(audit, dict) or audit.get("status") not in {"pass", "warn"}:
        return False
    if not isinstance(contract, dict) or contract.get("ok") is not True:
        return False
    measured = summary.get("request")
    if not isinstance(measured, dict) or any(
        measured.get(field) != request[key] for field, key in (("start_time", "start_date"), ("end_time", "end_date"))
    ):
        return False
    contract = summary.get("execution_contract")
    if not isinstance(contract, dict) or any(
        contract.get(key) != value for key, value in execution_overrides(request).items()
    ):
        return False
    mode, engine = request.get("run_mode", "curve"), request.get("portfolio_engine", "slot_broker")
    if mode != "single" and engine not in {"target_weight", "fixed_rebalance"}:
        spec = summary.get("strategy_spec", {})
        if not isinstance(spec, dict) or any(
            spec.get(key) != request[key] for key in ("portfolio_num_j", "portfolio_num_i")
        ):
            return False
    if engine == "target_weight":
        construction = summary.get("portfolio_construction", {})
        if not isinstance(construction, dict) or any(
            construction.get(key) != request[key] for key in ("target_exposure", "max_positions", "rebalance_frequency")
        ):
            return False
    if mode == "single":
        metrics = summary.get("metrics", {})
        value = metrics.get("final_net_value") if isinstance(metrics, dict) else None
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            return False
    return True


def qualified(summary: dict, request: dict) -> bool:
    if request.get("run_mode") == "single":
        return False
    if not valid_backtest(summary, request):
        return False
    objective = summary.get("objective")
    if not isinstance(objective, dict) or objective.get("passed") is not True:
        return False
    metrics = summary.get("metrics", {})
    if not isinstance(metrics, dict):
        return False
    for key, metric in (
        ("min_return", "cum_return"),
        ("max_drawdown", "max_drawdown"),
        ("min_win_rate", "actual_segment_win_rate"),
    ):
        if request[key] is not None:
            actual = metrics.get(metric)
            if isinstance(actual, bool) or not isinstance(actual, (int, float)) or not math.isfinite(actual):
                return False
            if metric != "cum_return" and not 0 <= actual <= 1:
                return False
            if (actual > request[key]) if key == "max_drawdown" else (actual < request[key]):
                return False
    return True


def authoring_template(request: dict) -> str | None:
    if request.get("run_mode") == "single":
        return None
    if request.get("portfolio_engine") == "target_weight":
        return "strategy_library/generated/target_weight_reference.py"
    return "strategies/templates/iterative_template.py"


def authoring_prompt(root: Path, request: dict, *, memory_bytes: int | None = None) -> str:
    template = authoring_template(request)
    return (
        "你在完整项目副本中进行策略研究。按以下启动流程开始：\n"
        "1. 先读 .codex-task/task.json，确认指定源码、说明文件、固定条件与 backtest_command。"
        "新任务已预置匹配模式的策略骨架及说明 JSON 结构；恢复任务沿用已有文件。"
        "骨架只提供接口，必须实现用户要求并补全说明中的空字段后再提交。"
        "首次回测前 requests/responses/runs 为空属于正常状态，无需反复扫描目录或阅读 backtest.py 实现。\n"
        "2. 一次完成 AGENTS.md、.agents/skills/strategy-research/SKILL.md、"
        "strategies/templates/FRAMEWORK_CAPABILITIES.md、完整 strategies/templates/capability_showcase.py "
        "及指定策略源码的阅读。独立读取合并调用；未变化且已完整读取的资料不重复读。"
        + (
            f"当前骨架来自 {template}，以所选模板的局部合同为准。\n"
            if template
            else "单股骨架使用 build_single_signals。\n"
        )
        + "3. 确认接口和必要能力后，立即在指定的同一策略及说明文件实现符合用户要求的第一版。"
        "默认不批量阅读历史 generated 策略。仅当必要能力用法不明确、公共合同冲突或真实运行报错时，"
        "才定位 strategies/API.md、strategies/templates/AI_STRATEGY_CONTRACT.md、相关 recipe 或最小范围源码。"
        "需要组合 NAV/回撤缩放时直接读 strategies/authoring/recipes/risk_controls.md；"
        "risk_control 只缩放新仓位，不能替代基于实际持仓成本的止损。"
        "必需能力不支持或需求有实质歧义时明确报告，不能省略或擅自替换用户要求。\n"
        "4. 完成第一版后直接运行固定回测命令，先读 summary，再根据实际失败阶段或未达标指标迭代。\n"
        "说明文件是直接的 JSON 对象，含 profile(title/summary/buy_logic/sell_logic/position_text/style_label)、"
        "runtime、buy/sell 非空数组、indicators[{name,formula}]、"
        "investor_explanation{buy/sell:{summary,groups:[{title,items:[{title,description}]}]}}。"
        "不要把说明再编码成 JSON 字符串，source hash 由后端绑定。"
        "STRATEGY_META 必须为字面量，并与固定条件一致。生产 panel 策略使用 "
        "build_shared_panel_feature_graph 并绑定 Strategy.FEATURE_GRAPH = FEATURE_GRAPH；"
        "compute_feature_batch 的 DataFrame builder 返回对齐的 stock_code、trade_date 与派生特征，"
        "保留行数和行序；不必返回 OHLCV，若返回原始输入列，其值必须保持不变。不得修改原始行情。"
        "FEATURE_GRAPH.output_names 只包含派生特征。不得使用未来数据。"
        "每次编辑后运行 .venv/bin/python .codex-task/backtest.py；该任务命令把当前源码快照提交给后端，"
        "返回 submitted=true、yield_turn=true，仅表示请求已保存，不是回测完成或达标。"
        "收到提交确认后立即结束当前回合，不要轮询等待结果、再次提交、继续修改或运行诊断。"
        "后端先释放 SDK、Codex 和诊断子进程，再执行 tools/codex_strategy.py backtest 的固定条件真实回测，"
        "完成后恢复同一线程，提供 summary、诊断和剩余预算；已提交请求不会使用随后修改的源码。"
        "本任务以这个命令替代技能中直接调用 canonical backtest 的方式，保证资源调度与评估条件。"
        "可以自行运行源码检查及预算内的多年全市场行情诊断。收到无效结果则修复，有效但未达标则调整同一策略；"
        "stop=true 时立即停止修改，报告真实结果。未回测或未达标不得宣告成功。"
        "最终用中文简述结果即可，不要把源码放进回复 JSON。"
        + (memory_authoring_guidance(memory_bytes) if memory_bytes is not None else "")
        + f"\n固定条件和用户策略要求：{json.dumps(request, ensure_ascii=False)}"
    )


def single_template() -> str:
    return """import pandas as pd
from strategies.api import BaseStrategy, finalize_signals

STRATEGY_META = {"strategy_contract_version": "2.0", "execution_mode": "single",
                 "sort_spec": ["-score"], "portfolio_num_j": 1, "portfolio_num_i": 1}

class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def build_single_signals(self, df):
        # Preserve the input keys, row order and OHLCV. Sort before time-series operations.
        out = df.copy(deep=False)
        out["score"] = 0.0
        buy_cond = pd.Series(False, index=out.index, dtype=bool)
        sell_cond = pd.Series(False, index=out.index, dtype=bool)
        return finalize_signals(out, buy_cond, sell_cond)
"""


def fixed_candidate(request: dict) -> dict:
    """Represent a user-owned fixed allocation without inventing model signals."""
    meta = {
        "strategy_contract_version": "2.0",
        "execution_mode": "fixed_rebalance",
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "target_weights": request["target_weights"],
        "rebalance_frequency": request["rebalance_frequency"],
    }
    source = (
        "from strategies.api import BaseStrategy\n\nSTRATEGY_META = "
        + repr(meta)
        + "\n\nclass Strategy(BaseStrategy):\n    STRATEGY_META = STRATEGY_META\n"
    )
    allocation = json.dumps(request["target_weights"], ensure_ascii=False, sort_keys=True)
    description = {
        "profile": dict.fromkeys(PROFILE_FIELDS, "用户固定权重组合：" + allocation),
        "runtime": {},
        "buy": ["按用户固定权重配置买入"],
        "sell": ["按固定频率再平衡"],
        "indicators": [{"name": "目标权重", "formula": allocation}],
        "investor_explanation": {
            side: {
                "summary": "按用户固定权重配置再平衡",
                "groups": [
                    {
                        "title": "固定组合",
                        "items": [{"title": request["rebalance_frequency"], "description": allocation}],
                    }
                ],
            }
            for side in ("buy", "sell")
        },
    }
    return {"source": source, "description": json.dumps(description, ensure_ascii=False)}


def installation_config(request: dict) -> str:
    sections = {
        "strategy": {"module": "strategy.py"},
        "backtest": {"start_time": request["start_date"], "end_time": request["end_date"]},
    }
    for key, value in execution_overrides(request).items():
        section, field = key.split(".", 1)
        sections.setdefault(section, {})[field] = (
            int(value) if isinstance(value, bool) else ",".join(map(str, value)) if isinstance(value, list) else value
        )
    return "\n".join(
        "[" + section + "]\n" + "\n".join(f"{key} = {value}" for key, value in fields.items()) + "\n"
        for section, fields in sections.items()
    )
