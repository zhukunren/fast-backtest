"""Fixed input policy and execution configuration for Web strategy authoring."""

from __future__ import annotations

import json
import math
import re
from datetime import datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from backtest.engines.contracts import ResolvedExecution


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


def _integer(value: Any, key: str, maximum: int) -> int:
    message = f"{key} 必须为 1-{maximum} 的整数"
    if isinstance(value, bool):
        raise ValueError(message)
    integer = int(value)
    if integer != float(value) or not 1 <= integer <= maximum:
        raise ValueError(message)
    return integer


def _positive_fraction(value: Any, *, message: str) -> float:
    if not isinstance(value, bool):
        amount = float(value)
        if math.isfinite(amount) and 0 < amount <= 1:
            return amount
    raise ValueError(message)


def _weights(value: object) -> dict[str, float]:
    if not isinstance(value, dict) or not 1 <= len(value) <= 20:
        raise ValueError("固定组合需要 1-20 个股票权重")
    result = {}
    for symbol, weight in sorted(value.items(), key=lambda item: str(item[0]).casefold()):
        if not isinstance(symbol, str) or not SYMBOL_PATTERN.fullmatch(symbol):
            raise ValueError("股票代码须为六位数字及 .SH/.SZ 后缀")
        result[symbol] = _positive_fraction(weight, message="股票权重须大于 0 且不超过 100%")
    if not math.isclose(math.fsum(result.values()), 1, rel_tol=0, abs_tol=1e-9):
        raise ValueError("固定组合总权重须为 100%，框架不自动归一化")
    return result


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
        result["target_exposure"] = _positive_fraction(
            data.get("target_exposure", 1), message="动态目标总仓位须大于 0 且不超过 100%"
        )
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
        from backtest.engines.contracts import build_target_weight_overrides

        overrides = build_target_weight_overrides(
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
