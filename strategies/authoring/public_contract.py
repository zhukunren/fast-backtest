"""Explicit, data-only disclosure boundary for Web strategy authoring.

This module publishes supported business contracts, never implementation files,
loader/compiler objects, recipe paths or runtime configuration. It is not a code
execution sandbox; candidates still require an independent execution boundary.
"""

from __future__ import annotations

import json

from .public_examples import panel_example, single_example

PUBLIC_CONTRACT_VERSION = "web-strategy-authoring-v1"
_CAPABILITY_FIELDS = (
    "id",
    "title",
    "summary",
    "profiles",
    "author_hooks",
    "meta_keys",
    "required_input_columns",
    "produced_columns",
    "depends_on",
    "conflicts_with",
    "requires_any",
    "requires_full_panel",
    "prerequisites",
)
_FIELD_FIELDS = ("name", "aliases", "description", "dtype", "nullable", "role", "unit")


def _timing_selection(request: dict) -> dict:
    engine, mode = request.get("portfolio_engine"), request.get("run_mode", "curve")
    if engine in {"target_weight", "fixed_rebalance"}:
        index_status = "unsupported"
        index_reason = "当前组合方式不支持独立的指数/板块择时 hook；不能为接入择时而切换固定引擎。"
    elif mode == "single":
        index_status = "requires_path_verification"
        index_reason = "单股输入不包含完整市场；额外指数数据与择时 hook 须先确认该执行路径实际支持。"
    else:
        index_status = "requires_data"
        index_reason = "信号策略可声明指数/板块择时，但须确认代码、字段、历史窗口及服务提供的数据。"
    return {
        "decision_questions": [
            "当前策略假设是否需要额外择时？无额外择时也是有效选择。",
            "所选市场信息为何与选股或仓位逻辑匹配？",
            "相较一个适用的替代方案，选择理由是什么？没有可用替代时说明数据或模式限制。",
        ],
        "record_in": "description.profile.buy_logic",
        "policy": (
            "先遵守用户明确指定的择时要求，再依据策略假设选择；用简短说明记录结论。"
            "以下参考无优先排名，不是必须尝试的清单，也不限制其他合法方法。"
            "市场宽度不默认启用，也不禁止使用；示例公式和历史策略不能代替本策略的选择依据。"
            "首次编写时说明一次，仅在选择改变时更新，不新增输出字段或研究记录文件。"
        ),
        "examples": [
            {
                "id": "none",
                "title": "无额外择时",
                "hypothesis": "个股信号或已有仓位规则已表达所需状态，无需额外市场过滤。",
                "illustration": "保留原始选股与仓位规则，不增加统一市场开关。",
                "prerequisite": "遵守用户要求；不改变框架交易约束、费用或风控。",
            },
            {
                "id": "index_trend",
                "title": "指数趋势",
                "hypothesis": "策略依赖某一明确市场或风格指数的趋势延续。",
                "illustration": "用指定指数价格与其历史均线或历史收益描述趋势。",
                "prerequisite": "确认指数代表性、择时 hook、代码、字段和足够历史数据。",
            },
            {
                "id": "market_breadth",
                "title": "市场宽度",
                "hypothesis": "策略依赖固定股票池中上涨或趋势参与的普遍程度。",
                "illustration": "按日汇总上涨占比或站上各自历史均线的股票占比。",
                "prerequisite": "需要完整当日截面，明确固定统计母体、缺失值与分母口径。",
            },
            {
                "id": "volatility",
                "title": "波动状态",
                "hypothesis": "策略的信号机制依赖价格波动收缩、扩张或稳定程度。",
                "illustration": "按股票历史计算收益波动；需要市场状态时再按日汇总。",
                "prerequisite": "先按股票和日期排序，使用因果窗口；市场汇总需要完整截面。",
            },
            {
                "id": "activity",
                "title": "成交活跃度",
                "hypothesis": "策略依赖交易参与或成交活跃程度的变化。",
                "illustration": "比较成交量与自身历史水平；完整截面可汇总市场活跃度。",
                "prerequisite": "确认成交量口径；若用成交额须额外声明且确认数据提供。",
            },
        ],
        "request_constraints": {
            "portfolio_engine": engine,
            "run_mode": mode,
            "market_scope": "stock_history_only" if mode == "single" else "configured_panel_universe",
            "index_board_timing": {"status": index_status, "reason": index_reason},
            "data_availability": "not_inspected",
            "data_note": (
                "能力目录表示接口能力，不证明本次数据存在或已加载。基础字段、可选字段和指数数据"
                "须依据服务提供的输入及诊断确认；未知时说明缺口，不自行访问网络、文件或改变股票池。"
                "target_weight 可在已提供的 panel 内计算市场状态并由 build_target_weights 返回目标，"
                "不能启用被拒绝的独立择时 hook。single 不得把单只股票当完整市场计算宽度。"
            ),
        },
        "iteration_policy": {
            "fixed_conditions": True,
            "same_strategy": True,
            "stop_on_first_valid_target_pass": True,
            "mandatory_comparison_runs": False,
            "note": "选择说明不新增回测轮次、候选池或达标门槛；真实回测有效且全部固定目标达标即停止。",
        },
    }


def iteration_guidance() -> dict:
    """Shared feedback policy for ordinary generation and native research turns."""
    return {
        "invalid_run": "先修复格式、接口、因果性或运行错误；无效回测的收益不能作为策略优劣或经济原因的证据。",
        "unmet_run": [
            "先读真实 metrics 与 diagnostics_summary，区分观察事实、原因假设和证据缺口。",
            "从选股与组合、择时、持有与退出、交易成本判断主要待改进位置；证据不足时保留原因待验证。",
            "在现有策略说明中简述本轮问题、依据、准备修改的位置、预期改善与可能代价，再修改同一策略。",
            "优先围绕主要问题调整；需要多处联动时说明关系。不能仅因收益或回撤未达标就继续堆叠宽度阈值。",
            "择时开关不是效果证据，未采集与 null 不是零；没有对照证据时不声称择时有贡献。",
            "复用同类市场过滤时说明它与本次假设的关系；策略名称变化不能作为逻辑独立的依据。",
            "成本压力应结合换手和成交结构分析；固定费率、数据、日期、股票池、引擎、组合参数与目标不得改变。",
        ],
        "stop_rule": "真实回测有效且全部固定目标首次达标即停止；单股调试按既有有效性条件停止。",
        "budget_rule": "保持同一策略与现有轮数预算；不自动增加对照实验、候选池、研究日志文件或达标门槛。",
        "record_in": "现有策略说明；Web 使用 description.profile.summary 或 description.profile.buy_logic。",
    }


def iteration_prompt(feedback: dict | list, *, native_tools: bool = False) -> str:
    payload = {
        "iteration_guidance": iteration_guidance(),
        "response_instruction": (
            "继续通过现有业务工具处理真实反馈和已排队要求。"
            if native_tools
            else "按反馈修改同一策略，返回完整 source/description JSON。"
        ),
        "jobs" if native_tools else "feedback": feedback,
    }
    return json.dumps(payload, ensure_ascii=False, allow_nan=False)


def public_authoring_contract(request: dict) -> dict:
    from .capabilities import capability_payload
    from .fields import field_catalog_payload

    catalog = capability_payload(
        runtime_id="v1", portfolio_engine=request.get("portfolio_engine"), run_mode=request.get("run_mode", "curve")
    )
    fields = field_catalog_payload()
    timing = _timing_selection(request)
    capabilities = []
    for record in sorted(catalog["capabilities"], key=lambda item: item["id"].casefold()):
        projected = {key: record[key] for key in _CAPABILITY_FIELDS if key in record}
        projected["availability"] = record.get("runtime", {}).get("status", "unavailable")
        timing_constraint = timing["request_constraints"]["index_board_timing"]
        if record["id"] in {"index_timing", "board_timing"} and timing_constraint["status"] == "unsupported":
            projected["availability"] = "unavailable"
            projected["availability_reason"] = timing_constraint["reason"]
        capabilities.append(projected)
    return {
        "version": PUBLIC_CONTRACT_VERSION,
        "imports": ["numpy", "pandas", "strategies.api"],
        "isolation_support": {
            "base_panel": "verified",
            "standard_feature_graph": "verified",
            "custom_feature_graph": "verified",
            "single": "verified_fixture",
            "fixed_rebalance": "verified_fixture",
            "target_weight": "verified_fixture",
            "timing_pit_reference_inputs": "verified_fixture",
        },
        "capabilities": capabilities,
        "timing_selection": timing,
        "iteration_feedback": iteration_guidance(),
        "base_input_fields": fields["base_input_fields"],
        "fields": [
            {key: record[key] for key in _FIELD_FIELDS if key in record}
            for record in sorted(fields["fields"], key=lambda item: item["name"].casefold())
        ],
        "reserved_fields": fields["reserved_fields"],
        "panel_api": {
            "PanelView": [
                "row_count",
                "column_names",
                "column(name)",
                "series(name)",
                "stock_id_by_row",
                "date_id_by_row",
                "stock_slice(stock_id)",
                "date_rows(date_id)",
                "universe_eligible",
            ],
            "FeatureBatch": "FeatureBatch(columns={name: one_dimensional_array})",
            "SignalBatch": "SignalBatch(buy_raw=bool_array, sell_raw=bool_array, columns={name: array})",
            "frame_helpers": [
                "compute_feature_batch(panel, builder, strategy_meta=meta)",
                "compute_signal_batch(panel, builder)",
            ],
            "feature_declaration": (
                "Assign Strategy.FEATURE_GRAPH = build_shared_panel_feature_graph(Strategy, graph_id=stable_name, "
                "input_names=all_feature_inputs, output_names=ordered_feature_names, output_dtypes={name: dtype}). "
                "The declaration must match compute_features exactly. Use only public API types for other graphs."
            ),
        },
        "graph_api": {
            "SharedFeatureGraph": "graph.add(operation_id, inputs, output_name=name, params={...}); graph.freeze()",
            "SharedBaseRef": "SharedBaseRef(name)",
            "SharedFeatureRef": "SharedFeatureRef(name, node_id=owner_node, dtype='float64')",
            "ParamRef": "ParamRef(name) in graph params binds a declared strategy parameter",
            "SharedFeatureNodeSpec": "Typed node declaration with inputs, output, scope, lookback and output dtype",
            "SharedArrayBatchKernel": (
                "SharedArrayBatchKernel(kernel_id, inputs, output_names, executor); executor(values, row_space) "
                "returns an aligned mapping of arrays. Custom Python always executes in the strategy sandbox."
            ),
        },
        "timing_api": {
            "build_index_time_ok": "build_index_time_ok(strategy_meta=meta, build_index_timing_signal=formula, stock_code=code)",
            "build_board_time_ok": "build_board_time_ok(strategy_meta=meta, build_board_timing_signal=formula, board_code=code)",
            "data_access": "Timing readers expose only the current service-supplied frame; arbitrary symbols, paths and private data cannot be read from an author callback.",
        },
        "rules": [
            "Each returned array is one dimensional and position-aligned with every input row.",
            "Preserve stock_code, trade_date, row count/order and all input columns; never overwrite OHLCV.",
            "Sort by stock_code and trade_date before grouped rolling, shift or pct_change; restore input row order.",
            "Feature scope stock uses only each stock's history; cross_section may use the complete current cross-section.",
            "Features run before declared market rank/aggregate and cross-section transforms; signals consume their outputs.",
            "Only return raw buy/sell intent and finite numeric ranking columns; execution and costs belong to the service.",
            "Extra source columns must be declared in both required_fields and price_columns.",
            "Publish/availability timestamps must not be later than the observation's decision date.",
            "Parameter defaults, bounds and choices use strategy_parameter_specs and runtime_parameters.",
            "Custom target weights use allocation_method=custom and build_target_weights(context), without signal hooks.",
            "TargetWeightContext contains the current market_slice, positions, sellable_quantities, actual_weights, "
            "cash, equity, parameters and previous targets. Return absolute weights; None keeps targets; an empty dict clears them.",
            "Unsupported engine/capability combinations must be reported, never bypassed by changing the fixed request.",
        ],
        "example": single_example() if request.get("run_mode") == "single" else panel_example(request),
    }


def public_authoring_text(request: dict) -> str:
    return json.dumps(public_authoring_contract(request), ensure_ascii=False, indent=2, allow_nan=False)
