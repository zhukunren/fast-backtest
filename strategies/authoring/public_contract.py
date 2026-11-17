"""Explicit, data-only disclosure boundary for Web strategy authoring.

This module publishes supported business contracts, never implementation files,
loader/compiler objects, recipe paths or runtime configuration. It is not a code
execution sandbox; candidates still require an independent execution boundary.
"""

from __future__ import annotations

import json

from .capability_details import composition_guidance, public_capability_record
from .public_examples import panel_example, single_example

PUBLIC_CONTRACT_VERSION = "web-strategy-authoring-v1"
_FIELD_FIELDS = ("name", "aliases", "description", "dtype", "nullable", "role", "unit")


def strategy_design_guidance() -> dict:
    """Formula-free selection principles shared by ordinary and native authoring."""
    return {
        "decision_questions": [
            "本策略假设需要什么信息，所选指标或规则为何表达该假设？",
            "是否需要横截面处理、市场状态或额外择时？分别用于选股、排序、过滤还是当前引擎支持的目标仓位？",
            "相较一个适用替代方案，选择依据是什么？没有可用替代时说明输入或模式限制。",
        ],
        "policy": "先遵守用户明确要求，再依据策略假设和实际输入选择。指标族、排名方向、横截面变换、市场状态代理与择时方法没有默认优先项，也不因减少偏向而禁止合法方法。能力目录是完整接口清单，不是推荐组合、搜索顺序或必须使用的清单。不使用横截面处理或额外择时同样有效；中性骨架的空信号与关闭开关也不是策略建议。",
        "record_in": "description.profile.buy_logic",
        "record_policy": "在现有说明中简述假设与选择；仅在选择改变时更新，不新增日志、审批或响应字段。",
        "mandatory_comparison_runs": False,
    }


def _timing_selection(request: dict, *, execution) -> dict:
    engine, mode = (request.get("portfolio_engine"), request.get("run_mode", "curve"))
    if execution.decision_kind == "target_weight":
        index_status = "unsupported"
        index_reason = "当前组合方式不支持独立的指数/板块择时 hook；不能为接入择时而切换固定引擎。"
    elif mode == "single":
        index_status = "requires_path_verification"
        index_reason = "单股输入不包含完整市场；额外指数数据与择时 hook 须先确认该执行路径实际支持。"
    else:
        index_status = "requires_data"
        index_reason = "信号策略可声明指数/板块择时，但须确认代码、字段、历史窗口及服务提供的数据。"
    return {
        "request_constraints": {
            "portfolio_engine": engine,
            "run_mode": mode,
            "market_scope": "stock_history_only" if mode == "single" else "configured_panel_universe",
            "index_board_timing": {"status": index_status, "reason": index_reason},
            "data_availability": "not_inspected",
            "data_note": "接口可用不证明输入已提供。核实代码、字段与历史；保持固定数据、股票池和引擎。目标权重可使用已有 panel 市场状态；single 仅有单股历史。",
        }
    }


def iteration_guidance() -> dict:
    """Shared feedback policy for ordinary generation and native research turns."""
    return {
        "read_first": [
            "run_valid",
            "invalid_reasons",
            "targets_met",
            "metrics",
            "diagnostics_summary",
            "data_inventory",
        ],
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
        "fixed_conditions": True,
        "same_strategy": True,
        "stop_on_first_valid_target_pass": True,
        "mandatory_comparison_runs": False,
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


def _task_brief(request: dict, inventory: dict | None, *, execution) -> dict:
    """A compact task index; details and runnable wiring remain in this contract."""
    fixed = {
        key: request[key]
        for key in (
            "start_date",
            "end_date",
            "portfolio_engine",
            "run_mode",
            "portfolio_num_j",
            "portfolio_num_i",
            "target_exposure",
            "max_positions",
            "rebalance_frequency",
            "min_return",
            "max_drawdown",
            "min_win_rate",
        )
        if key in request
    }
    mode = execution.run_mode
    hooks = ["build_single_signals"] if mode == "single" else ["compute_features", "compute_signals"]
    if execution.uses_config_weights:
        hooks = []
    elif execution.uses_strategy_weights:
        hooks = ["compute_features"]
    fields = [
        {
            key: field[key]
            for key in ("name", "availability", "unit", "first_valid_date", "last_valid_date", "requested")
            if key in field
        }
        for field in (inventory or {}).get("fields", [])
    ]
    return {
        "fixed_request": fixed,
        "input_status": (inventory or {}).get("status", "not_inspected"),
        "observed_inputs": fields,
        "required_hooks": hooks,
        "optional_hooks": ["build_target_weights (custom allocation only)"] if execution.uses_strategy_weights else [],
        "backtest_action": "run_backtest",
        **({"local_argv_template": request["_local_backtest_command"]} if "_local_backtest_command" in request else {}),
        "runnable_wiring": "example in this contract; capability examples are available on demand",
        "next_action": "Implement the selected causal rules, then run the fixed task backtest and read summary validity first.",
        "parameter_research": {
            "when": "Only when parameter scanning or batch research is explicitly requested; ordinary same-file iteration remains the default.",
            "same_source_reuse": "Keep formulas frozen, declare all feature parameters, and reuse features only for identical source, inputs and feature parameters. Account state remains independent.",
            "financial_equivalence": "Compare the cached and uncached framework results before interpreting throughput.",
        },
    }


def public_authoring_contract(request: dict, *, execution, data_inventory: dict | None = None) -> dict:
    from .capabilities import capability_payload
    from .fields import field_catalog_payload

    catalog = capability_payload(
        runtime_id="v1",
        portfolio_engine=request.get("portfolio_engine"),
        run_mode=request.get("run_mode", "curve"),
        execution=execution,
    )
    fields = field_catalog_payload()
    timing = _timing_selection(request, execution=execution)
    capabilities = []
    for record in sorted(catalog["capabilities"], key=lambda item: item["id"].casefold()):
        projected = public_capability_record(record, request, execution=execution)
        projected["availability"] = record.get("runtime", {}).get("status", "unavailable")
        timing_constraint = timing["request_constraints"]["index_board_timing"]
        if record["id"] in {"index_timing", "board_timing"} and timing_constraint["status"] == "unsupported":
            projected["availability"] = "unavailable"
            projected["availability_reason"] = timing_constraint["reason"]
        summary = {
            key: projected[key]
            for key in ("id", "title", "summary", "execution_stage", "decision_roles", "availability")
        }
        if projected["availability"] != "available":
            summary["availability_reason"] = projected["availability_reason"]
        capabilities.append(summary)
    shared = composition_guidance()
    mode = execution.run_mode
    is_panel = mode != "single" and not execution.uses_config_weights
    composition = {"metadata_types": shared["metadata_types"]}
    if is_panel:
        composition["panel_input_types"] = shared["panel_input_types"]
    composition["execution_stages"] = (
        shared["target_weight_path"]
        if execution.uses_strategy_weights
        else ["data_load", "portfolio_construction"]
        if execution.uses_config_weights
        else ["data_load", "single_signals"]
        if mode == "single"
        else shared["signal_path"]
    )
    panel_api = (
        {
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
            "feature_declaration": "Ordinary compute_features hooks are compiled by the runtime; no FEATURE_GRAPH declaration is required. Return aligned FeatureBatch columns, including an empty batch when no features are needed. Explicit graphs are optional: declare every real input, output, dtype and dependency using public API types.",
        }
        if is_panel
        else None
    )
    if execution.uses_strategy_weights and is_panel:
        panel_api.pop("SignalBatch")
        panel_api["frame_helpers"] = ["compute_feature_batch(panel, builder, strategy_meta=meta)"]
    feedback = iteration_guidance()
    return {
        "version": PUBLIC_CONTRACT_VERSION,
        "task_brief": _task_brief(request, data_inventory, execution=execution),
        "imports": ["numpy", "pandas", "strategies.api"],
        "capabilities": capabilities,
        "composition": composition,
        "capability_lookup": {
            "local": "contract --capability <id> or contract --compose <id1,id2> with the fixed task mode/window",
            "web": "get_capability({id}) or explain_composition({capability_ids, input_fields})",
            "when": "按需查询：panel_features 提供自定义横截面与显式图接口，cross_section 提供内置操作 schema；能力组合用 compose。普通迭代不重复查询。",
        },
        "strategy_design": strategy_design_guidance(),
        "timing_selection": timing,
        "iteration_feedback": {
            key: feedback[key]
            for key in (
                "read_first",
                "invalid_run",
                "stop_rule",
                "budget_rule",
                "record_in",
                "fixed_conditions",
                "same_strategy",
                "stop_on_first_valid_target_pass",
                "mandatory_comparison_runs",
            )
        },
        "run_validity": {
            "run_valid": "Whether execution and all validity checks passed; completed alone is insufficient.",
            "invalid_reasons": "Stable reason codes; invalid runs cannot count as target passes.",
            "targets_met": "True/false for a valid run with targets; null when invalid or no targets were supplied.",
            "iteration_status": "invalid / unmet / passed / valid (no performance targets).",
        },
        "data_inventory": data_inventory if data_inventory is not None else {"status": "not_inspected"},
        "base_input_fields": fields["base_input_fields"],
        "fields": [
            {key: record[key] for key in _FIELD_FIELDS if key in record}
            for record in sorted(fields["fields"], key=lambda item: item["name"].casefold())
        ],
        "reserved_fields": fields["reserved_fields"],
        "panel_api": panel_api,
        "panel_debug": {
            "request_field": "panel_debug_stock",
            "scope": "full_panel_then_stock_projection",
            "supported": is_panel,
            "note": "只在完整股票池计算后提取指定股票的特征和信号，不改变输入股票池、引擎、费用或绩效目标。",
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
            "TargetWeightContext contains the current market_slice, positions, sellable_quantities, actual_weights, cash, equity, parameters and previous targets. Return absolute weights; None keeps targets; an empty dict clears them.",
            "Unsupported engine/capability combinations must be reported, never bypassed by changing the fixed request.",
            "Use deterministic causal rules; do not train or run predictive machine-learning models.",
            "DataFrame signal hooks return (buy_cond, sell_cond, frame); timing only filters new buys.",
            "Strategy hooks cannot perform file, network, CLI or subprocess I/O.",
            "Market-state features may serve eligibility, ranking, exit intent or supported target weights.",
        ],
        "example": None
        if execution.uses_config_weights
        else single_example()
        if request.get("run_mode") == "single"
        else panel_example(request, execution=execution),
    }


def public_authoring_text(request: dict, *, execution, data_inventory: dict | None = None) -> str:
    return json.dumps(
        public_authoring_contract(request, execution=execution, data_inventory=data_inventory),
        ensure_ascii=False,
        indent=2,
        allow_nan=False,
    )
