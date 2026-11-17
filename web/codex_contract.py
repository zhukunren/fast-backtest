"""Fixed request, source, description and qualification contracts for Web authoring."""

from __future__ import annotations

import ast
import hashlib
import json
import math
import re
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backtest.engines.contracts import ResolvedExecution

from web.library_metadata_contract import (
    validate_indicators,
    validate_investor_explanation,
    validate_profile,
    validate_runtime,
)

PROFILE_FIELDS = ("title", "summary", "buy_logic", "sell_logic", "position_text", "style_label")
ENGINE_LABELS = {
    "slot_broker": ("独立槽位", "逐槽现金管理，保留订单和成交账本。"),
    "slot": ("槽位现金组合", "按组合数量与每组持仓管理槽位现金。"),
    "broker": ("组合现金池", "按组合账户处理现金、订单和部分成交。"),
    "legacy": ("历史收益率口径", "按历史分段收益率计算，适合研究对照。"),
    "fixed_rebalance": ("固定权重再平衡", "直接回测用户配置的股票权重，无需模型生成代码。"),
    "target_weight": ("动态目标权重", "策略根据实际账户生成绝对目标权重，次日开盘执行。"),
}
SYMBOL_PATTERN = re.compile(r"^\d{6}\.(SH|SZ)$")
HISTORICAL_ENGINES = frozenset({"legacy", "slot", "broker"})


def authoring_input_policy(execution: ResolvedExecution) -> dict:
    """Production-form policy; product/model workflow remains owned by Web."""
    fixed, dynamic = execution.uses_config_weights, execution.uses_strategy_weights
    single = execution.data_scope == "single_stock"
    frequencies = (
        [("daily", "每天"), ("week_start", "周初"), ("month_start", "月初")]
        if fixed
        else [("daily", "每天"), ("week_end", "周末决策，下一交易日执行"), ("month_end", "月末决策，下一交易日执行")]
        if dynamic
        else []
    )
    return {
        "input_kind": "single" if single else "fixed_weights" if fixed else "target_weights" if dynamic else "slots",
        "requires_model": execution.decision_source == "strategy",
        "panel_debug": not single and execution.decision_source == "strategy",
        "win_rate_target": not single and not fixed,
        "default_iterations": 1 if fixed else 20,
        "max_iterations": 1 if fixed else 40,
        "default_frequency": "month_start" if fixed else "daily" if dynamic else None,
        "frequencies": [{"id": key, "label": label} for key, label in frequencies],
        "demo_kind": (
            "fixed_weights"
            if fixed
            else "target_weights"
            if dynamic
            else "slots"
            if execution.calculation.account_model == "cash_slots" and execution.calculation.kind == "ledger"
            else None
        ),
    }


def request_execution(request: dict, *, engine_catalog=None) -> ResolvedExecution:
    """Use the engine's declared decision policy throughout Web authoring."""
    from backtest.engines.contracts import resolve_execution

    if engine_catalog is not None:
        return engine_catalog.resolve(request.get("portfolio_engine", "slot_broker"), request.get("run_mode", "curve"))
    return resolve_execution(request.get("portfolio_engine", "slot_broker"), request.get("run_mode", "curve"))


def authoring_capabilities(*, engine_catalog=None, engine_labels=None) -> dict:
    from backtest.engines.registry import default_engine_catalog

    catalog = default_engine_catalog() if engine_catalog is None else engine_catalog
    labels = ENGINE_LABELS if engine_labels is None else engine_labels

    return {
        "engines": [
            {
                "id": key,
                "label": label,
                "description": description,
                "modes": sorted(catalog.definitions[key].supported_modes),
                "selectable": key not in HISTORICAL_ENGINES,
                "profiles": {
                    mode: authoring_input_policy(catalog.resolve(key, mode))
                    for mode in sorted(catalog.definitions[key].supported_modes)
                },
            }
            for key, (label, description) in labels.items()
        ],
        "modes": [
            {"id": "curve", "label": "组合净值回测", "description": "验证组合收益、回撤及适用的交易胜率目标。"},
            {"id": "assess", "label": "交易评估", "description": "以交易胜率为目标，不以缺失的组合净值指标判定达标。"},
            {
                "id": "single",
                "label": "单股调试",
                "description": "检查指定股票的独立信号接口，不作为组合达标或安装依据。",
                "input_policy": authoring_input_policy(catalog.resolve(None, "single")),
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


def normalize_request(data: object, *, engine_catalog=None, engine_labels=None) -> dict:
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
        "panel_debug_stock",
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
    elif engine not in (ENGINE_LABELS if engine_labels is None else engine_labels):
        raise ValueError("不支持的组合方式")
    elif mode not in next(
        item["modes"]
        for item in authoring_capabilities(engine_catalog=engine_catalog, engine_labels=engine_labels)["engines"]
        if item["id"] == engine
    ):
        raise ValueError("所选组合方式不支持此运行模式")
    execution = request_execution({"portfolio_engine": engine, "run_mode": mode}, engine_catalog=engine_catalog)
    requirement = str(data.get("requirement") or ("固定权重组合" if execution.uses_config_weights else "")).strip()
    if not 1 <= len(requirement) <= 12000:
        raise ValueError("策略要求需为 1-12000 个字符")
    result = {
        "requirement": requirement,
        "model": str(data.get("model") or "").strip(),
        "portfolio_engine": engine,
        "run_mode": mode,
    }
    _normalize_window(data, result)
    result["iterations"] = (
        1 if execution.uses_config_weights else _integer(data.get("iterations", 20), "iterations", 40)
    )
    if mode != "single" and execution.decision_kind == "signal":
        for key, default in (("portfolio_num_j", 3), ("portfolio_num_i", 2)):
            result[key] = _integer(data.get(key, default), key, 20)
    elif any(data.get(key) is not None for key in ("portfolio_num_j", "portfolio_num_i")):
        raise ValueError("此模式不使用组合槽位参数")
    _normalize_execution_fields(data, result, execution=execution)
    _normalize_performance_targets(data, result, execution=execution)
    return result


def _normalize_window(data, result):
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


def _normalize_execution_fields(data, result, *, execution: ResolvedExecution):
    mode = execution.run_mode
    input_policy = authoring_input_policy(execution)
    debug_symbol = data.get("panel_debug_stock")
    if debug_symbol is not None and debug_symbol != "":
        if mode == "single" or execution.uses_config_weights:
            raise ValueError("panel 单股查看需要 curve/assess 下的 panel 策略")
        if not isinstance(debug_symbol, str) or not SYMBOL_PATTERN.fullmatch(debug_symbol):
            raise ValueError("panel 单股查看需要有效的 .SH/.SZ 股票代码")
        result["panel_debug_stock"] = debug_symbol
    if mode == "single":
        symbol = data.get("single_stock_code")
        if not isinstance(symbol, str) or not SYMBOL_PATTERN.fullmatch(symbol):
            raise ValueError("单股模式需要有效的 .SH/.SZ 股票代码")
        result["single_stock_code"] = symbol
    elif data.get("single_stock_code") is not None:
        raise ValueError("只有单股模式可指定单股代码")
    if execution.uses_config_weights:
        result["target_weights"] = _weights(data.get("target_weights"))
        frequency = data.get("rebalance_frequency", input_policy["default_frequency"])
        if frequency not in {item["id"] for item in input_policy["frequencies"]}:
            raise ValueError("固定组合调仓频率须为 daily、week_start 或 month_start")
        result["rebalance_frequency"] = frequency
    elif execution.uses_strategy_weights:
        exposure = data.get("target_exposure", 1)
        if isinstance(exposure, bool) or not math.isfinite(float(exposure)) or not 0 < float(exposure) <= 1:
            raise ValueError("动态目标总仓位须大于 0 且不超过 100%")
        result["target_exposure"] = float(exposure)
        result["max_positions"] = _integer(data.get("max_positions", 5), "max_positions", 20)
        frequency = data.get("rebalance_frequency", input_policy["default_frequency"])
        if frequency not in {item["id"] for item in input_policy["frequencies"]}:
            raise ValueError("动态组合调仓频率须为 daily、week_end 或 month_end")
        result["rebalance_frequency"] = frequency
    if not execution.uses_config_weights and data.get("target_weights") is not None:
        raise ValueError("只有固定组合可指定固定权重")
    if not execution.uses_strategy_weights and any(
        data.get(key) is not None for key in ("target_exposure", "max_positions")
    ):
        raise ValueError("动态仓位参数仅适用于动态目标仓位")
    if execution.decision_kind != "target_weight" and data.get("rebalance_frequency") is not None:
        raise ValueError("所选组合不使用调仓频率参数")


def _normalize_performance_targets(data, result, *, execution: ResolvedExecution):
    mode = execution.run_mode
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
    if (mode == "single" or execution.uses_config_weights) and result["min_win_rate"] is not None:
        raise ValueError("此模式不接受交易胜率目标")
    if mode != "single" and all(result[key] is None for key in ("min_return", "max_drawdown", "min_win_rate")):
        raise ValueError("至少设置一个绩效目标")


def execution_overrides(request: dict, *, execution: ResolvedExecution | None = None) -> dict:
    mode = request.get("run_mode", "curve")
    engine = request.get("portfolio_engine", "slot_broker")
    execution = request_execution(request) if execution is None else execution
    overrides = {
        "run.run_mode": mode,
        "portfolio.engine": engine or "legacy",
        "transaction_cost.enable": True,
        "backtest.exclude_bj": True,
        "backtest.exclude_st": True,
    }
    if mode == "single":
        overrides["backtest.default_stock_code"] = request["single_stock_code"]
    if request.get("panel_debug_stock"):
        overrides["run.panel_debug_stock"] = request["panel_debug_stock"]
    if execution.uses_config_weights:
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
    if execution.uses_strategy_weights:
        from tools.agent_strategy_backtest import target_weight_execution_overrides

        overrides = target_weight_execution_overrides(
            run_mode=mode, overrides=overrides, engine_id=engine, execution=execution
        )
        overrides.update(
            {
                "portfolio.max_positions": request["max_positions"],
                "portfolio.max_gross_exposure": request["target_exposure"],
                "portfolio.max_single_position_pct": request["target_exposure"],
            }
        )
    return overrides


def _source_meta(tree: ast.Module) -> dict:
    from strategies.authoring.literal_metadata import strategy_metadata

    status, meta = strategy_metadata(tree)
    if status != "ok":
        raise ValueError("策略需要可静态解析的 STRATEGY_META 字典或字面量常量引用")
    return meta


def _validate_meta(meta: dict, request: dict) -> None:
    mode = request.get("run_mode", "curve")
    execution = request_execution(request)
    expected_mode = "single" if mode == "single" else "fixed_rebalance" if execution.uses_config_weights else "panel"
    if meta.get("execution_mode") != expected_mode:
        raise ValueError("策略接口与固定运行模式不一致")
    if execution.uses_strategy_weights:
        if any(key in meta for key in ("portfolio_num_j", "portfolio_num_i", "top_n", "sort_spec")):
            raise ValueError("动态目标仓位不能声明 TopN 或槽位参数")
        construction = meta.get("portfolio_construction")
        expected = {
            "mode": "target_weight",
            "target_exposure": request["target_exposure"],
            "max_positions": request["max_positions"],
            "rebalance_frequency": request["rebalance_frequency"],
        }
        if not isinstance(construction, dict) or any(construction.get(key) != value for key, value in expected.items()):
            raise ValueError("动态目标仓位条件与用户选择不一致")
    elif not execution.uses_config_weights:
        if any(
            meta.get(key) != (1 if mode == "single" else request[key]) for key in ("portfolio_num_j", "portfolio_num_i")
        ):
            raise ValueError("策略组合槽位必须与固定回测条件一致")


def validate_candidate(response: object, request: dict) -> tuple[str, dict]:
    if not isinstance(response, dict):
        raise ValueError("Codex 必须返回 source/description JSON 对象")
    source = response.get("source")
    if not isinstance(source, str) or not source.strip() or len(source.encode("utf-8")) > 200000:
        raise ValueError("Codex 未返回有效策略源码")
    from strategies.installation_validation import validate_strategy_source

    validate_strategy_source(source, source_name="strategy.py")
    tree = ast.parse(source)
    _validate_meta(_source_meta(tree), request)
    _reject_retired_feature_graph(tree)
    _validate_feature_formula_projections(tree)
    raw_description = response.get("description")
    description = raw_description if isinstance(raw_description, dict) else json.loads(raw_description or "null")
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
    method = "user_fixed_allocation" if request_execution(request).uses_config_weights else "llm_source_review"
    description.update(schema_version=2, authoring={"method": method, "language": "zh-CN"})
    description["source"] = {"file": "strategy.py", "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest()}
    return source, description


def run_assessment(summary: dict, request: dict) -> dict:
    from strategies.authoring.run_validity import assess_run

    execution = request_execution(request)
    return assess_run(
        summary,
        request=request,
        execution_overrides=execution_overrides(request, execution=execution),
        resolved_execution=execution,
    )


def valid_backtest(summary: dict, request: dict) -> bool:
    return run_assessment(summary, request)["run_valid"]


def qualified(summary: dict, request: dict) -> bool:
    return run_assessment(summary, request)["qualified"]


def task_authoring_contract(request: dict, *, execution: ResolvedExecution | None = None) -> dict:
    from app.authoring_inputs import inspect_task_inputs
    from config import apply_config_overrides, get_config
    from strategies.authoring.public_contract import public_authoring_contract

    execution = request_execution(request) if execution is None else execution
    try:
        cfg = apply_config_overrides(get_config(), execution_overrides(request, execution=execution))
        codes = list(request["target_weights"]) if execution.uses_config_weights else None
        inventory = inspect_task_inputs(cfg=cfg, request=request, stock_codes=codes)
    except Exception:
        inventory = {"status": "unavailable", "reason": "input_inspection_failed"}
    return public_authoring_contract(request, execution=execution, data_inventory=inventory)


def authoring_prompt(root: Path, request: dict, *, native_tools: bool = False, memory_bytes: int | None = None) -> str:
    if memory_bytes is not None:
        return _project_authoring_prompt(root, request, memory_bytes=memory_bytes)
    interaction = (
        "通过 strategy_production 原生工具编写、实验、回测并修复同一个 V1 日线策略；长作业等待后端的真实反馈。"
        if native_tools
        else "编写一个自包含的 V1 日线策略，使用以下接口参考与合同。只输出 JSON source 和 description。"
    )
    return (
        interaction
        + "不执行宿主命令、不读取私有文件；后端固定条件并运行真实回测。不得使用未来数据、改变输入键、行序或 OHLCV。"
        "项目接口只从 strategies.api 导入，可使用 NumPy/Pandas 和允许的基础依赖。"
        "每轮修改同一策略，不引入 campaign/promotion/sealed validation。"
        "日期、数据、股票池、引擎、费用、组合参数和目标等固定条件保持不变；真实回测有效且所有固定目标首次达标即停止。"
        "依据公开接口、字段和完整能力目录编写策略；中性示例不产生信号，需要自行实现策略公式。"
        "首次编写前按公开合同 strategy_design 选择指标、横截面处理、市场状态和择时，说明所选信息为何匹配策略假设、"
        "以及相较一个适用替代方案的选择理由；遵守用户明确选择，横截面处理与额外择时均按需启用。"
        "将简短结论写入现有 description.profile.buy_logic，选择改变时更新。"
        "能力目录没有推荐组合或搜索顺序；中性骨架的关闭开关也不是策略建议。"
        "带公式示例仅按需用于接线，不默认继承指标族、排名方向、窗口、阈值或市场过滤；"
        "市场状态不必转成统一买入开关。择时路径还须遵循 timing_selection 的输入与模式限制。"
        "自定义横截面及显式图的细节按需查询 panel_features，内置操作 schema 查询 cross_section；"
        "需要跨股票信息时声明 cross_section scope，自有对齐输出供后续决策消费。"
        "核对当前引擎/模式限制和实际输入，能力可用不代表数据已提供；缺口须说明，不能改固定条件绕过。"
        "这些选择说明不要求额外回测、候选池或对照实验，不新增达标门槛。"
        "参考公式与参数不是必须照搬的策略。严格使用用户选择的 portfolio_engine 与 run_mode，不能在迭代中切换。"
        "动态目标仓位须按固定 target_exposure、max_positions、rebalance_frequency 声明 portfolio_construction，"
        "不声明 TopN/槽位；单股模式使用 build_single_signals，STRATEGY_META 的槽位固定为 1x1。\n"
        "description 是 JSON 字符串，含 profile(title/summary/buy_logic/sell_logic/position_text/style_label)、runtime、"
        "buy/sell 非空数组、indicators[{name,formula}]、investor_explanation{buy/sell:{summary,groups:[{title,items:[{title,description}]}]}}。"
        "说明必须对应本轮源码，source hash 由后端绑定。\n"
        f"固定条件和用户策略要求：{json.dumps(request, ensure_ascii=False)}\n公开作者合同：\n"
        + json.dumps(task_authoring_contract(request), ensure_ascii=False, indent=2, allow_nan=False)
    )


def single_template() -> str:
    from strategies.authoring.public_examples import single_example

    return single_example()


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


def authoring_template(request: dict) -> str | None:
    if request.get("run_mode") == "single":
        return None
    if request_execution(request).uses_strategy_weights:
        return "strategy_library/generated/target_weight_reference.py"
    return "strategies/templates/iterative_template.py"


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
                    "compute_feature_batch 会提取派生特征；普通 hooks 由加载器自动编译。"
                )


def _reject_retired_feature_graph(tree: ast.Module) -> None:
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


def _project_authoring_prompt(root, request, *, memory_bytes):
    from web.codex_memory import memory_budget

    return (
        "在当前项目快照中持续修改同一策略，遵守 strategies/templates/README.md 与 CONTRACT.md。"
        "用 .venv/bin/python .codex-task/backtest.py 提交正式回测，提交后释放本回合，等待宿主反馈。"
        f"正式回测 RSS 硬上限为 {memory_bytes / 1024**2:.0f} MiB；超限先修复内存再优化绩效。"
        "固定日期、股票池、费用、组合规则和目标；因果性、键、行序、OHLCV 不变量始终成立。"
        "首次有效且所有目标达标后立即停止；诊断统计不替代正式回测。"
        "项目会话允许在自己的工作区进行诊断，产物只写任务目录；保持其他策略源码完整。\n"
        + json.dumps(
            {
                "request": request,
                "memory_budget": memory_budget(memory_bytes),
                "contract": task_authoring_contract(request),
            },
            ensure_ascii=False,
        )
    )
