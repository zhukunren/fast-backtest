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


def strategy_design_guidance() -> dict:
    """Formula-free selection principles shared by ordinary and native authoring."""
    return {
        "decision_questions": [
            "本策略假设需要什么信息，所选指标或模型为何表达该假设？",
            "是否需要横截面处理、市场状态或额外择时？分别用于选股、排序、过滤还是当前引擎支持的目标仓位？",
            "相较一个适用替代方案，选择依据是什么？没有可用替代时说明输入或模式限制。",
        ],
        "policy": (
            "先遵守用户明确要求，再依据策略假设和实际输入选择。指标族、排名方向、横截面变换、"
            "市场状态代理与择时方法没有默认优先项，也不因减少偏向而禁止合法方法。"
            "能力目录是完整接口清单，不是推荐组合、搜索顺序或必须使用的清单。"
            "不使用横截面处理或额外择时同样有效；中性骨架的空信号与关闭开关也不是策略建议。"
        ),
        "information_and_role": (
            "区分个股历史、同日横截面、市场聚合与服务提供的参考输入，以及它们在策略中的用途。"
            "市场状态不必转成统一买入开关；只能使用固定引擎支持的信号或目标仓位语义。"
        ),
        "reference_use": (
            "先看完整能力目录与接口合同；选定能力后才按需参考接线。"
            "带公式示例只展示接口，示例的特征、方向、窗口、阈值和组合不构成新策略的选择依据。"
        ),
        "input_boundary": (
            "基础 OHLCV 不限制只能使用常见技术指标，也不证明财务或其他外部数据可用。"
            "声明并核实所需输入、因果时点和模式支持；输入缺失时说明限制，不改变固定条件绕过。"
        ),
        "record_in": "description.profile.buy_logic",
        "record_policy": "在现有说明中简述假设与选择；仅在选择改变时更新，不新增日志、审批或响应字段。",
        "mandatory_comparison_runs": False,
    }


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
            "若使用市场状态，它提供什么信息、用于什么决策？不必将其转成统一买入开关。",
            "相较一个适用的替代方案，选择理由是什么？没有可用替代时说明数据或模式限制。",
        ],
        "record_in": "description.profile.buy_logic",
        "policy": (
            "先遵守用户明确指定的择时要求，再依据策略假设选择；用简短说明记录结论。"
            "遵循 strategy_design 的选择原则，不预设市场状态代理、择时公式或阈值。"
            "示例公式和历史策略不能代替本策略的选择依据。"
            "首次编写时说明一次，仅在选择改变时更新，不新增输出字段或研究记录文件。"
        ),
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


def _custom_cross_section(request: dict) -> dict:
    mode, engine = request.get("run_mode", "curve"), request.get("portfolio_engine")
    if mode == "single":
        status, reason = "unsupported", "single 仅提供单股历史，不能计算完整市场截面。"
    elif engine == "fixed_rebalance":
        status, reason = "unsupported", "fixed_rebalance 只消费声明式配置，不运行自定义特征 hook。"
    else:
        status, reason = "requires_inputs", "panel 特征入口支持自定义横截面；仍须核实实际字段和完整统计母体。"
    return {
        "availability": status,
        "reason": reason,
        "builtins_are_exhaustive": False,
        "entry_points": {
            "metadata": {"execution_mode": "panel", "feature_scope": "cross_section"},
            "dataframe": "在自有 DataFrame feature hook 内新增对齐列，通过 compute_feature_batch 返回。",
            "array": "compute_features(PanelView) -> FeatureBatch(columns={name: aligned_array})",
            "date_access": ["date_id_by_row", "date_rows(date_id)", "column(name)", "universe_eligible"],
            "requires_builtin_operation": False,
        },
        "boundaries": [
            "内置横截面操作是便捷接口，不是自定义 NumPy/Pandas 公式白名单；方法按假设选择。",
            "仅在 feature 阶段计算；同日计算使用该日完整有效截面，历史窗口和模型只使用截至决策日已知信息，满足前缀因果性。",
            "明确固定股票池、资格掩码、缺失值、并列值和分母。自定义统计不会自动替作者应用 universe_eligible。",
            "不假定 DataFrame 存在普通资格列；需要时从外层 PanelView 显式传入掩码。输入已有的框架资格列仍受保护。仅过滤计算样本，结果回填全部原行。",
            "返回逐行对齐的一维自有列，保持键、行数、行序及 OHLCV；不能覆盖内置声明输出或框架列。",
            "预热或无有效样本保留缺失并由后续决策显式处理；实际买入候选的排序值须为有限实数。",
            "自有 feature 输出可直接供 signal 或目标仓位路径消费，无需为此添加 额外内置操作。",
            "feature 阶段不能读取稍后才注入的框架 rank/aggregate/transform；signal 消费已有特征，不回调 feature builder。",
            "显式图须完整声明真实输入、输出、dtype 与依赖；日期节点看到完整截面，跨日期窗口声明 halo，不能放入 stock 分区。",
            "行业、暴露、权重及其他额外输入必须实际提供且按合同声明；数据不足说明限制，不改变固定引擎或数据。",
            "中间矩阵可在计算内使用，最终输出须回到逐行特征；复杂度和内存按资源预算约束，不承诺自动并行或性能收益。",
        ],
        "data_availability": "not_inspected",
        "workflow": "保持指标选择中性、固定条件、同一策略迭代、首次有效达标即停；不增加必做对照或候选池。",
    }


def iteration_guidance() -> dict:
    """Shared feedback policy for ordinary generation and native research turns."""
    return {
        "invalid_run": "先修复格式、接口、因果性或运行错误；无效回测的收益不能作为策略优劣或经济原因的证据。",
        "unmet_run": [
            "先读真实 metrics 与 diagnostics_summary，区分观察事实、原因假设和证据缺口。",
            "从选股与组合、择时、持有与退出、交易成本判断主要待改进位置；证据不足时保留原因待验证。",
            "在现有策略说明中简述本轮问题、依据、准备修改的位置、预期改善与可能代价，再修改同一策略。",
            "优先围绕主要问题调整；需要多处联动时说明关系。不能仅因未达标就机械叠加指标、排名或市场过滤。",
            "择时开关不是效果证据，未采集与 null 不是零；没有对照证据时不声称择时有贡献。",
            "复用同类特征或过滤时说明它与本次假设的关系；策略名称变化不能作为逻辑独立的依据。",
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
    from .cross_section_schema import public_cross_section_schema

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
        "strategy_design": strategy_design_guidance(),
        "custom_cross_section": _custom_cross_section(request),
        "cross_section": public_cross_section_schema(),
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
        "panel_debug": {
            "request_field": "panel_debug_stock",
            "scope": "full_panel_then_stock_projection",
            "supported": request.get("run_mode") != "single" and request.get("portfolio_engine") != "fixed_rebalance",
            "note": "只在完整股票池计算后提取指定股票的特征和信号，不改变输入股票池、引擎、费用或绩效目标。",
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
            "Features run before the single cross_section_specs FeatureGraph stage; signals consume its outputs.",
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
