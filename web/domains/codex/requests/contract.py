"""Candidate content, feedback and prompt contracts for Web authoring."""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from backtest.engines.contracts import ResolvedExecution

from web.domains.codex.requests.request_contract import ENGINE_LABELS as ENGINE_LABELS
from web.domains.codex.requests.request_contract import HISTORICAL_ENGINES as HISTORICAL_ENGINES
from web.domains.codex.requests.request_contract import SYMBOL_PATTERN as SYMBOL_PATTERN
from web.domains.codex.requests.request_contract import authoring_capabilities as authoring_capabilities
from web.domains.codex.requests.request_contract import authoring_input_policy as authoring_input_policy
from web.domains.codex.requests.request_contract import execution_overrides, request_execution
from web.domains.codex.requests.request_contract import normalize_request as normalize_request
from web.library.metadata_contract import (
    validate_indicators,
    validate_investor_explanation,
    validate_profile,
    validate_runtime,
)

PROFILE_FIELDS = ("title", "summary", "buy_logic", "sell_logic", "position_text", "style_label")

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


def authoring_template(request: dict, *, execution: ResolvedExecution | None = None) -> str | None:
    if request.get("run_mode") == "single":
        return None
    execution = request_execution(request) if execution is None else execution
    if execution.uses_strategy_weights:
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
        pending: list[ast.AST] = list(function.body)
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
            names = (item.value for item in cast(list[ast.Constant], columns.elts))
            missing = sorted({"stock_code", "trade_date"}.difference(names), key=str.casefold)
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
    from web.domains.codex.sessions.memory import memory_budget

    return (
        "在当前项目快照中持续修改同一策略，遵守 strategies/templates/README.md 与 CONTRACT.md。"
        "运行 .codex-task/task.json 的 backtest_command 提交正式回测，提交后释放本回合，等待宿主反馈。"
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
