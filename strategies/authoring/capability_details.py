"""Task-aware author guidance; formulas and strategy design remain author-owned."""

from __future__ import annotations

from copy import deepcopy

from .capabilities import capability_payload, list_capabilities
from .cross_section_schema import public_cross_section_schema
from .requirements import PANEL_EXECUTION_STAGES

PUBLIC_CAPABILITY_FIELDS = (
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
    "execution_stage",
)

_ROLES = {
    "board_membership": ["candidate_eligibility"],
    "board_timing": ["new_buy_filter"],
    "cross_section": ["feature", "candidate_eligibility", "candidate_priority", "allocation_input"],
    "drawdown_risk": ["new_position_scaling"],
    "extra_price_columns": ["input"],
    "index_timing": ["new_buy_filter"],
    "nav_risk": ["new_position_scaling"],
    "panel_features": ["feature", "custom_cross_section", "market_state", "allocation_input"],
    "panel_signals": ["entry_intent", "exit_intent", "candidate_priority"],
    "point_in_time_data": ["input"],
    "portfolio_construction": ["allocation"],
    "position_policy": ["stateful_exit_policy"],
    "reference_series": ["input"],
    "research_contract": ["explicit_formal_validation"],
    "target_weight_decision": ["absolute_target_weights"],
    "time_series_rules": ["feature", "entry_intent", "exit_intent", "candidate_priority", "allocation_input"],
    "typed_parameters": ["parameter_validation"],
}


def _field(kind: str, description: str, **constraints) -> dict:
    return {"type": kind, "description": description, **constraints}


def _configuration(capability_id: str) -> dict:
    columns = _field("array[string]", "真实输入列名；派生列由 feature hook 产生。")
    if capability_id == "cross_section":
        return {"cross_section_specs": {"type": "array[object]", "schema": public_cross_section_schema()}}
    if capability_id in {"nav_risk", "drawdown_risk"}:
        nav = capability_id == "nav_risk"
        names = ("nv_warn", "nv_danger", "nv_clear") if nav else ("warn_dd", "danger_dd", "lock_dd")
        return {
            "risk_control": {
                "enable_nv" if nav else "enable_dd": _field("boolean", "是否启用该引擎风控。"),
                **{name: _field("number", "有限净值阈值。" if nav else "非正的回撤阈值。") for name in names},
                "nv_ratios" if nav else "dd_ratios": _field(
                    "array[number]", "正常、预警、危险、清仓/锁定状态顺序的四个非负新仓缩放比例。", length=4
                ),
                "constraint": "0 <= nv_clear <= nv_danger <= nv_warn"
                if nav
                else "lock_dd <= danger_dd <= warn_dd <= 0",
            }
        }
    if capability_id in {"index_timing", "board_timing", "board_membership"}:
        if capability_id == "board_membership":
            return {
                "require_board_member": _field("boolean", "过滤不在指定板块中的新买入候选。"),
                "board_index_codes": _field("array[string]", "显式板块代码；须有成员数据。", min_length=1),
            }
        index = capability_id == "index_timing"
        return {
            "use_index_timing" if index else "use_board_timing": _field("boolean", "是否启用独立择时 hook。"),
            "index_code" if index else "board_index_codes": _field(
                "string" if index else "array[string]", "实际提供的指数或板块代码。"
            ),
            "index_timing_columns" if index else "board_timing_columns": columns,
        }
    if capability_id == "extra_price_columns":
        return {
            "required_fields": columns,
            "price_columns": _field("array[string]", "基础 OHLCV 以外须加载的源字段，与 required_fields 同时声明。"),
        }
    if capability_id == "typed_parameters":
        return {
            "strategy_parameter_specs": {
                "<parameter_name>": {
                    "type": ["bool", "choice", "float", "int", "str"],
                    "default": "符合声明类型的实际值",
                    "min": "可选数值下界",
                    "max": "可选数值上界",
                    "choices": "choice 类型必需的候选值数组",
                    "description": "参数含义及单位",
                }
            },
            "runtime_parameters": "仅允许覆盖已声明的参数；公式通过 resolve_declared_parameters(STRATEGY_META) 消费实际值。",
        }
    if capability_id in {"portfolio_construction", "target_weight_decision"}:
        return {
            "portfolio_construction": {
                "mode": {"enum": ["target_weight"], "note": "此详情描述当前标准 session 已接通的动态模式。"},
                "allocation_method": {"enum": ["custom", "equal_weight", "score_weight", "inverse_volatility"]},
                "eligibility_col": _field("string", "内置分配读取的 bool 特征列。"),
                "score_col": _field("string", "score_weight 读取的非负有限分数列。"),
                "volatility_col": _field("string", "inverse_volatility 读取的正有限波动率列。"),
                "target_exposure": _field("number", "固定总目标仓位上限。", minimum=0, maximum=1),
                "max_positions": _field("integer", "固定最多持股数；0 表示不额外限制。", minimum=0),
                "cash_buffer": _field("number", "现金缓冲比例。", minimum=0, maximum=1),
                "max_single_weight": _field("number|null", "可选单股权重上限。", minimum=0, maximum=1),
                "max_turnover": _field("number|null", "可选换手上限。", minimum=0, maximum=1),
                "normalize_weights": {"const": False},
                "rebalance_frequency": {"enum": ["daily", "week_end", "month_end", "custom"]},
                "rebalance_dates": "仅 custom 时填写非空、唯一的 YYYY-MM-DD 数组。",
                "decision_timing": {"const": "close"},
                "execution_timing": {"const": "next_open"},
                "retry_policy": {"const": "next_session"},
            }
        }
    if capability_id == "position_policy":
        return {
            "position_policy": {
                "min_hold_days": _field("integer", "最少持有交易日。", minimum=0),
                "max_hold_days": _field("integer|null", "最多持有交易日。"),
                "stop_loss_return": _field("number|null", "非正止损收益率。"),
                "take_profit_return": _field("number|null", "非负止盈收益率。"),
                "trailing_drawdown": _field("number|null", "非正移动回撤阈值。"),
                "cooldown_after_exit_days": _field("integer", "退出后冷却交易日。", minimum=0),
            }
        }
    if capability_id == "point_in_time_data":
        return {
            "auxiliary_data_specs": [
                {
                    "dataset": "服务实际提供的数据集名",
                    "fields": ["<source_field>"],
                    "key_columns": ["stock_code"],
                    "available_at_column": "available_at",
                    "available_at_output_col": "<unique_output_or_empty>",
                    "join_policy": ["asof_backward", "exact"],
                    "required": "boolean",
                }
            ]
        }
    if capability_id == "reference_series":
        return {
            "reference_series_specs": [
                {
                    "name": "<unique_name>",
                    "symbol": "<supplied_symbol>",
                    "fields": ["close"],
                    "output_prefix": "<unique_prefix>",
                    "join_policy": ["asof_backward", "exact"],
                }
            ]
        }
    if capability_id == "research_contract":
        return {
            "hypothesis": "可证伪假设",
            "universe_assumption": "真实股票池假设",
            "validation": "用户明确要求正式验证时才补充的训练/验证窗口",
            "expected_market_regimes": "适用市场状态说明",
        }
    return {
        "execution_mode": {"enum": ["panel", "single"]},
        "feature_scope": {"enum": ["stock", "cross_section"], "meaning": "feature 自己是否读取其他股票。"},
        "sort_spec": "同日候选排序列，'-name' 表示降序；排序值须是有限实数，不是仓位权重。",
        "portfolio_num_j": "固定槽位维度 J",
        "portfolio_num_i": "固定槽位维度 I；TopN 为 J×I。",
        "required_fields": columns,
    }


_WIRING = {
    "time_series_rules": [
        "在 feature hook 内按股票分组计算因果历史特征。",
        "普通信号模式将已有特征交给 signal hook；动态目标模式交给分配或目标 hook。",
    ],
    "panel_features": [
        "compute_features(PanelView) 返回 FeatureBatch(columns={自有列名: 一维对齐数组})。",
        "DataFrame 公式可使用 compute_feature_batch；跨股票公式声明 feature_scope='cross_section'。",
        "普通 hook 自动编译；显式 FeatureGraph 按需使用并声明完整依赖与作用域。",
    ],
    "panel_signals": [
        "compute_signals(PanelView) 消费已生成的列，返回 SignalBatch(buy_raw=bool数组, sell_raw=bool数组, columns={自有排序列: 数组})。",
        "信号阶段不重跑 feature；引擎拥有 finalization、择时过滤、TopN、持仓和成交。",
    ],
    "cross_section": [
        "先在 feature hook 产生 source_col、分组/暴露/权重/样本列。",
        "STRATEGY_META['cross_section_specs'] 声明方法、样本及唯一输出列。",
        "声明式横截面在 feature 后统一执行；signal 或目标分配消费其输出。",
        "自定义同日或历史截面算法可直接放在 cross_section scope 的 feature hook，不必伪造内置声明。",
    ],
    "index_timing": [
        "实现 build_index_timing_signal(index_df) -> 对齐 bool Series。",
        "build_time_ok(stock_code) 返回 build_index_time_ok(strategy_meta=STRATEGY_META, build_index_timing_signal=build_index_timing_signal, stock_code=stock_code)。",
        "把 build_time_ok 作为 Strategy 的 staticmethod。",
    ],
    "board_timing": [
        "实现 build_board_timing_signal(board_df) -> 对齐 bool Series。",
        "build_board_time_ok(board_code) 调用同名公共 helper，传入 strategy_meta、build_board_timing_signal 和 board_code；导入 helper 时取别名避免递归。",
        "把 wrapper 作为 Strategy 的 staticmethod，并声明实际板块代码。",
    ],
    "board_membership": [
        "仅声明 require_board_member 与 board_index_codes；成员过滤由框架完成，无需自写账户或股票池状态机。"
    ],
    "nav_risk": ["只配置 risk_control；引擎维护净值状态并缩放新仓。"],
    "drawdown_risk": ["只配置 risk_control；引擎维护回撤状态并缩放新仓。"],
    "extra_price_columns": [
        "将额外源字段同时写入 required_fields 和 price_columns，然后在 feature 输入中读取；不在策略内下载数据。"
    ],
    "typed_parameters": [
        "声明 strategy_parameter_specs，按需声明 runtime_parameters。",
        "from strategies.api import resolve_declared_parameters；公式消费 resolve_declared_parameters(STRATEGY_META) 返回的参数。",
    ],
    "portfolio_construction": [
        "动态模式用 compute_features 产生内置分配的资格/分数/波动率列，或选择 custom 并提供目标权重 hook。"
    ],
    "target_weight_decision": [
        "仅提供 compute_features；custom 时额外实现 build_target_weights(context)。",
        "从 context.market_slice、actual_weights、positions、sellable_quantities、cash、equity、last_target_weights 读取收盘快照。",
        "返回 {证券代码: 绝对权益比例}；None 保留既有目标，{} 清仓；不提供信号 hook、TopN 或槽位元数据。",
    ],
    "position_policy": [
        "通过 position_policy 声明；仅在实际引擎支持时生效，不能把 schema 可解析当成标准 session 已接通。"
    ],
    "point_in_time_data": [
        "声明真实数据集、键及可用时点；服务先完成 PIT join，再进入 feature。缺少 provider 时保持不可用。"
    ],
    "reference_series": [
        "声明服务提供的 symbol、字段和输出前缀；对齐后的源列进入 feature。缺少 provider 时保持不可用。"
    ],
    "research_contract": [
        "普通策略迭代不启用正式研究合同；用户明确要求 promotion/sealed validation 时按其固定协议执行。"
    ],
}


def public_capability_record(record: dict, request: dict, *, execution=None) -> dict:
    result = {key: deepcopy(record[key]) for key in PUBLIC_CAPABILITY_FIELDS if key in record}
    result["availability"] = record.get("runtime", {}).get("status", "unavailable")
    result["availability_reason"] = record.get("runtime", {}).get("reason", "")
    result["decision_roles"] = list(_ROLES[record["id"]])
    if not result.get("execution_stage"):
        result["execution_stage"] = "authoring_metadata"
    if record["id"] == "time_series_rules":
        result["execution_stage"] = "single_signals" if request.get("run_mode") == "single" else "panel_features"
        if execution is not None and execution.uses_strategy_weights:
            result["decision_roles"] = ["feature", "allocation_input"]
    return result


def capability_details(capability_id: str, request: dict, *, execution, data_inventory: dict | None = None) -> dict:
    record = capability_payload(
        capability_id,
        runtime_id="v1",
        portfolio_engine=request.get("portfolio_engine"),
        run_mode=request.get("run_mode", "curve"),
        execution=execution,
    )
    name = record["id"]
    configuration = _configuration(name)
    if execution.uses_strategy_weights:
        for key in ("sort_spec", "portfolio_num_j", "portfolio_num_i"):
            configuration.pop(key, None)
    result = {
        **public_capability_record(record, request, execution=execution),
        "configuration": configuration,
        "wiring": list(_WIRING[name]),
        "input_evidence": "not_inspected" if data_inventory is None else data_inventory.get("status", "not_inspected"),
        "design_freedom": "公式、函数、条件、特征数量和策略结构由假设决定；这些接线说明不限定投资方法，也不要求使用额外能力。",
    }
    if name == "panel_features":
        result["custom_cross_section"] = _custom_cross_section(execution)
        result["graph_api"] = deepcopy(_GRAPH_API)
    from .capability_examples import public_capability_example

    result["example"] = public_capability_example(name, request, execution=execution)
    return result


def composition_guidance() -> dict:
    return {
        "metadata_types": {
            "STRATEGY_META": "dict; strategy_contract_version='2.0'; execution_mode is explicit. Prior module-level literal constants and dictionary expansion are supported; function calls are not statically evaluated.",
            "STRATEGY_SEMANTICS": "optional dict, never a string",
            "STRATEGY_DESCRIPTION": "optional dict, never a string",
            "STRATEGY_LIMITS": "optional dict",
            "hypothesis": "optional string inside STRATEGY_META",
            "universe_assumption": "optional dict, e.g. {'source': 'runtime'}; filters, if supplied, is a dict. Do not put prose directly in this field.",
            "validation": "optional dict; train_period/test_period, if supplied, are two-date arrays. Formal validation is only added on request.",
            "expected_market_regimes": "optional array of strings",
            "note": "普通策略无需补齐正式研究字段；描述性文字放在 hypothesis 或 STRATEGY_DESCRIPTION 的字符串值里。",
        },
        "panel_input_types": {
            "universe_eligible": "Optional one-dimensional bool array. None means no additional eligibility mask: all rows already belong to the resolved task universe. Never cast None with np.asarray(..., dtype=bool), which becomes scalar False.",
            "eligibility_wiring": "mask = panel.universe_eligible; eligible = np.ones(panel.row_count, dtype=bool) if mask is None else np.asarray(mask, dtype=bool)",
            "custom_sample": "可使用 cross_section_sample_mask / CrossSectionSampleSpec 复用框架样本规则；自定义公式仍自行定义统计母体。",
            "alignment": "column(name) is one-dimensional and position-aligned; return all rows, including warm-up rows. Features/signals may add columns but cannot overwrite inputs.",
        },
        "signal_path": [
            "data_load",
            "panel_features",
            "cross_section",
            "panel_signals",
            "signal_filters",
            "portfolio_construction",
            "portfolio_risk",
        ],
        "target_weight_path": [
            "data_load",
            "panel_features",
            "cross_section",
            "portfolio_construction",
            "portfolio_risk",
        ],
        "semantics": [
            "特征表达信息；同一信息可服务于资格、排序、退出意图或支持的目标仓位，不必转为市场总开关。",
            "buy_raw 是候选意图；sort_spec 是候选优先级；两者不等于实际成交或目标权重。",
            "指数/板块 timing 的 False 只过滤新买入，不主动卖出现有持仓。",
            "NAV/回撤风控缩放新仓；两种同时启用时采用更小的比例，不能解释为信号退出。",
            "跨股票计算需完整同日样本；历史窗口保持因果性。feature 不能读取稍后横截面阶段产生的列。",
            "目标权重是账户权益的绝对比例；目标与实际成交/持仓分开解释。",
        ],
        "selection_policy": "根据用户要求、假设、数据和模式选择；无固定组合、指标族或搜索顺序。能力未用不构成缺陷。",
        "feedback_policy": "先判 run_valid，再看目标与诊断；未采集阶段保持未知，阶段计数不构成独立贡献证明。",
    }


def explain_composition(
    capability_ids: list[str], request: dict, *, execution, input_fields=(), data_inventory: dict | None = None
) -> dict:
    if not isinstance(capability_ids, (list, tuple)) or not all(isinstance(item, str) for item in capability_ids):
        raise ValueError("capability_ids must be a list of identifiers")
    selected = sorted(set(capability_ids), key=str.casefold)
    if not selected or set(selected) - set(list_capabilities()):
        raise ValueError("select one or more known capabilities")
    if not isinstance(input_fields, (list, tuple)) or not all(isinstance(item, str) for item in input_fields):
        raise ValueError("input_fields must be a list of raw source fields")
    records = [
        capability_details(name, request, execution=execution, data_inventory=data_inventory) for name in selected
    ]
    dependencies = sorted({dep for item in records for dep in item["depends_on"]} - set(selected), key=str.casefold)
    unsupported = [item["id"] for item in records if item["availability"] != "available"]
    conflicts = sorted(
        {
            tuple(sorted((item["id"], other)))
            for item in records
            for other in item["conflicts_with"]
            if other in selected
        }
    )
    inventory = data_inventory or {}
    observed = {item["name"]: item for item in inventory.get("fields", [])}
    fields = sorted(
        set(input_fields) | {field for item in records for field in item["required_input_columns"]}, key=str.casefold
    )
    inspected = inventory.get("status") in {"available", "empty"}
    missing = (
        [
            name
            for name in fields
            if name not in observed or observed[name].get("availability") in {"absent", "all_missing", "empty"}
        ]
        if inspected
        else []
    )
    unverified = [] if inspected else ["raw_inputs"]
    for capability, source in (
        ("index_timing", "index"),
        ("board_timing", "board"),
        ("board_membership", "board"),
        ("point_in_time_data", "pit"),
        ("reference_series", "reference"),
    ):
        if capability in selected and inventory.get("reference_inputs", {}).get(source) != "available":
            unverified.append(source)
    order = {name: index for index, name in enumerate(PANEL_EXECUTION_STAGES)}
    stages = sorted(
        {item["execution_stage"] for item in records if item.get("execution_stage")},
        key=lambda name: (order.get(name, 999), name),
    )
    return {
        "status": "unsupported"
        if unsupported or conflicts
        else "missing_inputs"
        if missing
        else "requires_verification"
        if unverified or dependencies
        else "compatible",
        "selected": selected,
        "dependencies_to_review": dependencies,
        "unsupported": unsupported,
        "conflicts": [list(pair) for pair in conflicts],
        "execution_stages": stages,
        "raw_input_fields": fields,
        "missing_inputs": missing,
        "unverified_inputs": sorted(set(unverified)),
        "guidance": composition_guidance(),
        "scope": "声明层面的组合解释；不替代源码、实际输入、因果性或真实回测验证，不改变任务固定条件。",
    }


def _custom_cross_section(execution) -> dict:
    if execution.run_mode == "single":
        status, reason = "unsupported", "single 仅提供单股历史，不能计算完整市场截面。"
    elif execution.uses_config_weights:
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
            "仅在 feature 阶段计算；同日计算使用该日完整有效截面，历史统计只使用截至决策日已知信息，满足前缀因果性。",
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


_GRAPH_API = {
    "SharedFeatureGraph": "graph.add(operation_id, inputs, output_name=name, params={...}); graph.freeze()",
    "SharedBaseRef": "SharedBaseRef(name)",
    "SharedFeatureRef": "SharedFeatureRef(name, node_id=owner_node, dtype='float64')",
    "ParamRef": "ParamRef(name) in graph params binds a declared strategy parameter",
    "SharedFeatureNodeSpec": "Typed node declaration with inputs, output, scope, lookback and output dtype",
    "SharedArrayBatchKernel": "SharedArrayBatchKernel(kernel_id, inputs, output_names, executor); executor(values, row_space) returns an aligned mapping of arrays. Custom Python always executes in the strategy sandbox.",
}
