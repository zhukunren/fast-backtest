"""Validation pipeline for normalized ESWA protocol payloads."""
from __future__ import annotations

from typing import Any, Mapping

from .protocol_common import (
    MULTIPLE_COMPARISON_METHODS,
    REQUIRED_BUDGETS,
    REQUIRED_CONDITIONS,
    SUPPORTED_ENGINES,
    ProtocolError,
    _find_placeholders,
    _require_date,
    _require_mapping,
    _require_sha256,
    _require_text,
)


def _validate_windows(raw: Any) -> dict[str, dict[str, str]]:
    windows = _require_mapping(raw, path="windows")
    required = ("is", "validation", "oos")
    resolved: dict[str, dict[str, str]] = {}
    for name in required:
        item = _require_mapping(windows.get(name), path=f"windows.{name}")
        start = _require_date(item.get("start"), path=f"windows.{name}.start")
        end = _require_date(item.get("end"), path=f"windows.{name}.end")
        if start > end:
            raise ProtocolError(f"windows.{name} start must not be after end")
        resolved[name] = {"start": start, "end": end}
    if resolved["is"]["end"] >= resolved["validation"]["start"]:
        raise ProtocolError("IS and validation windows overlap")
    if resolved["validation"]["end"] >= resolved["oos"]["start"]:
        raise ProtocolError("validation and OOS windows overlap")
    return resolved


def _validate_conditions(raw: Any) -> tuple[dict[str, Any], ...]:
    if not isinstance(raw, list) or not raw:
        raise ProtocolError("conditions must be a non-empty list")
    conditions: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        condition = dict(_require_mapping(item, path=f"conditions[{index}]"))
        condition_id = _require_text(condition.get("id"), path=f"conditions[{index}].id")
        operator = _require_text(condition.get("operator"), path=f"conditions[{index}].operator")
        if condition_id in seen:
            raise ProtocolError(f"duplicate condition id: {condition_id}")
        seen.add(condition_id)
        condition["id"] = condition_id
        condition["operator"] = operator
        conditions.append(condition)
    if not REQUIRED_CONDITIONS.issubset(seen):
        missing = sorted(REQUIRED_CONDITIONS - seen, key=str.casefold)
        raise ProtocolError(f"formal conditions are missing: {missing}")
    return tuple(conditions)


def _validate_objectives(raw: Any) -> tuple[dict[str, Any], ...]:
    if not isinstance(raw, list) or not raw:
        raise ProtocolError("objectives must be a non-empty list")
    objectives: list[dict[str, Any]] = []
    seen: set[str] = set()
    primary_count = 0
    for index, item in enumerate(raw):
        objective = dict(_require_mapping(item, path=f"objectives[{index}]"))
        objective_id = _require_text(objective.get("id"), path=f"objectives[{index}].id")
        if objective_id in seen:
            raise ProtocolError(f"duplicate objective id: {objective_id}")
        seen.add(objective_id)
        _require_text(objective.get("category"), path=f"objectives[{index}].category")
        _require_text(objective.get("metric"), path=f"objectives[{index}].metric")
        operator = _require_text(objective.get("operator"), path=f"objectives[{index}].operator")
        if operator not in {">=", ">", "<=", "<", "="}:
            raise ProtocolError(f"objectives[{index}].operator is unsupported: {operator}")
        try:
            float(objective.get("target"))
            gap_scale = float(objective.get("gap_scale"))
            difficulty = float(objective.get("difficulty"))
        except (TypeError, ValueError) as exc:
            raise ProtocolError(f"objectives[{index}] target/gap_scale/difficulty must be numeric") from exc
        if gap_scale <= 0.0 or difficulty < 0.0:
            raise ProtocolError(f"objectives[{index}] has invalid gap_scale or difficulty")
        primary = bool(objective.get("primary", False))
        primary_count += int(primary)
        objective["id"] = objective_id
        objective["target"] = float(objective["target"])
        objective["gap_scale"] = gap_scale
        objective["difficulty"] = difficulty
        objective["primary"] = primary
        objectives.append(objective)
    if primary_count == 0:
        raise ProtocolError("at least one objective must be primary")
    return tuple(objectives)


def _validate_file_identity(raw: Any, *, path: str, required: bool) -> dict[str, Any]:
    item = dict(_require_mapping(raw, path=path))
    file_path = str(item.get("path") or "").strip()
    file_hash = str(item.get("sha256") or "").strip().lower()
    if required and not file_path:
        raise ProtocolError(f"{path}.path must be declared")
    if required:
        _require_sha256(file_hash, path=f"{path}.sha256")
    elif file_hash:
        _require_sha256(file_hash, path=f"{path}.sha256")
    item["path"] = file_path
    item["sha256"] = file_hash
    return item


def _validate_pit_snapshot(raw: Any) -> dict[str, Any]:
    item = dict(_require_mapping(raw, path="data.pit_snapshot"))
    item["root"] = _require_text(item.get("root"), path="data.pit_snapshot.root")
    item["snapshot_id"] = _require_text(item.get("snapshot_id"), path="data.pit_snapshot.snapshot_id")
    item["version"] = _require_text(item.get("version"), path="data.pit_snapshot.version")
    item["manifest_sha256"] = _require_sha256(item.get("manifest_sha256"), path="data.pit_snapshot.manifest_sha256")
    return item


def _validate_statistics(raw: Any) -> dict[str, Any]:
    stats = dict(_require_mapping(raw, path="statistics"))
    endpoints = stats.get("primary_endpoints")
    if not isinstance(endpoints, list) or not endpoints or any(not str(item).strip() for item in endpoints):
        raise ProtocolError("statistics.primary_endpoints must be a non-empty list")
    try:
        primary_budget = int(stats.get("primary_budget"))
        alpha = float(stats.get("alpha"))
        bootstrap_reps = int(stats.get("bootstrap_reps"))
    except (TypeError, ValueError) as exc:
        raise ProtocolError("statistics primary_budget/alpha/bootstrap_reps are invalid") from exc
    method = _require_text(stats.get("multiple_comparison"), path="statistics.multiple_comparison").lower()
    if method not in MULTIPLE_COMPARISON_METHODS:
        raise ProtocolError(f"unsupported multiple-comparison method: {method}")
    if primary_budget <= 0 or not 0.0 < alpha < 1.0 or bootstrap_reps < 100:
        raise ProtocolError("statistics contains an invalid budget, alpha, or bootstrap count")
    stats["primary_endpoints"] = [str(item).strip() for item in endpoints]
    stats["primary_budget"] = primary_budget
    stats["alpha"] = alpha
    stats["bootstrap_reps"] = bootstrap_reps
    stats["multiple_comparison"] = method
    return stats


def _validate_header(payload: Mapping[str, Any]) -> tuple[str, int, int, tuple[int, ...]]:
    required_keys = {
        "schema_version",
        "protocol_id",
        "experiment_id",
        "role",
        "seed",
        "replicates",
        "budgets",
        "conditions",
        "windows",
        "data",
        "universe",
        "engine",
        "cost",
        "grammar",
        "objectives",
        "statistics",
        "accounting",
        "llm",
    }
    missing = sorted(required_keys - set(payload), key=str.casefold)
    if missing:
        raise ProtocolError(f"protocol is missing required keys: {missing}")
    if int(payload.get("schema_version")) != 1:
        raise ProtocolError("schema_version must be 1")
    role = _require_text(payload.get("role"), path="role").lower()
    if role not in {"pilot", "formal"}:
        raise ProtocolError("role must be pilot or formal")
    try:
        seed = int(payload.get("seed"))
        replicates = int(payload.get("replicates"))
    except (TypeError, ValueError) as exc:
        raise ProtocolError("seed and replicates must be integers") from exc
    if replicates < 1:
        raise ProtocolError("replicates must be positive")
    raw_budgets = payload.get("budgets")
    if not isinstance(raw_budgets, list) or not raw_budgets:
        raise ProtocolError("budgets must be a non-empty list")
    budgets = tuple(int(item) for item in raw_budgets)
    if tuple(sorted(set(budgets))) != budgets or any(item <= 0 for item in budgets):
        raise ProtocolError("budgets must be strictly increasing positive integers")
    if role == "formal" and budgets != REQUIRED_BUDGETS:
        raise ProtocolError(f"formal budgets must be exactly {list(REQUIRED_BUDGETS)}")
    return role, seed, replicates, budgets


def _validate_data(payload: Mapping[str, Any], role: str) -> dict[str, Any]:
    data = dict(_require_mapping(payload.get("data"), path="data"))
    data["panel"] = _validate_file_identity(data.get("panel"), path="data.panel", required=True)
    data["manifest"] = _validate_file_identity(data.get("manifest"), path="data.manifest", required=True)
    pit_required = bool(data.get("pit_required", role == "formal"))
    if role == "formal" and not pit_required:
        raise ProtocolError("formal protocol must set data.pit_required=true")
    if pit_required:
        data["pit_snapshot"] = _validate_pit_snapshot(data.get("pit_snapshot"))
    data["pit_required"] = pit_required
    return data


def _validate_universe(payload: Mapping[str, Any], role: str) -> dict[str, Any]:
    universe = dict(_require_mapping(payload.get("universe"), path="universe"))
    universe["codes"] = _validate_file_identity(
        universe.get("codes"), path="universe.codes", required=role == "formal"
    )
    universe["selection_rule"] = _require_text(universe.get("selection_rule"), path="universe.selection_rule")
    return universe


def _validate_engine(payload: Mapping[str, Any], role: str) -> dict[str, Any]:
    engine = dict(_require_mapping(payload.get("engine"), path="engine"))
    engine_name = _require_text(engine.get("name"), path="engine.name").lower()
    if engine_name not in SUPPORTED_ENGINES:
        raise ProtocolError(f"unsupported engine: {engine_name}")
    engine["name"] = engine_name
    config_hash = str(engine.get("resolved_config_sha256") or "").strip().lower()
    if role == "formal" or config_hash:
        _require_sha256(config_hash, path="engine.resolved_config_sha256")
    engine["resolved_config_sha256"] = config_hash
    return engine


def _validate_cost(payload: Mapping[str, Any]) -> dict[str, Any]:
    cost = dict(_require_mapping(payload.get("cost"), path="cost"))
    for field_name in ("commission_rate", "min_commission", "stamp_duty_rate", "slippage_bps"):
        if field_name not in cost:
            raise ProtocolError(f"cost.{field_name} must be explicit")
        try:
            value = float(cost[field_name])
        except (TypeError, ValueError) as exc:
            raise ProtocolError(f"cost.{field_name} must be numeric") from exc
        if value < 0.0:
            raise ProtocolError(f"cost.{field_name} must be non-negative")
        cost[field_name] = value
    for field_name in ("include_buy_commission", "include_sell_commission"):
        if not isinstance(cost.get(field_name), bool):
            raise ProtocolError(f"cost.{field_name} must be boolean")
    return cost


def _validate_grammar_and_objectives(payload: Mapping[str, Any]) -> tuple[dict[str, Any], tuple[dict[str, Any], ...]]:
    grammar = dict(_require_mapping(payload.get("grammar"), path="grammar"))
    _require_text(grammar.get("version"), path="grammar.version")
    if not isinstance(grammar.get("signals"), list) or not grammar["signals"]:
        raise ProtocolError("grammar.signals must be a non-empty list")
    grammar["signals"] = [str(item).strip() for item in grammar["signals"]]
    from .dsl import validate_grammar
    from .objectives import ObjectiveSpec

    grammar = validate_grammar(grammar)
    objectives = _validate_objectives(payload.get("objectives"))
    for objective in objectives:
        ObjectiveSpec.from_mapping(objective)
    return grammar, objectives


def _validate_formal_constraints(
    role: str,
    replicates: int,
    conditions: tuple[dict[str, Any], ...],
    objectives: tuple[dict[str, Any], ...],
) -> None:
    if role != "formal":
        return
    if len(objectives) < 30:
        raise ProtocolError("formal protocols require at least 30 explicit objectives")
    if replicates < 3:
        raise ProtocolError("formal protocols require at least 3 replicates")
    operator_failures = [
        str(item.get("id") or "")
        for item in conditions
        if str(item.get("id") or "") in {"one_shot", "iterative"}
        and str(item.get("operator") or "").strip().casefold() != "external_llm"
    ]
    if operator_failures:
        raise ProtocolError(f"formal LLM conditions must use external_llm: {operator_failures}")


def _validate_accounting(payload: Mapping[str, Any]) -> dict[str, Any]:
    accounting = dict(_require_mapping(payload.get("accounting"), path="accounting"))
    if accounting.get("unit") != "candidate_evaluations":
        raise ProtocolError("accounting.unit must be candidate_evaluations")
    for field_name in ("invalid_consumes_budget", "duplicate_consumes_budget"):
        if not isinstance(accounting.get(field_name), bool):
            raise ProtocolError(f"accounting.{field_name} must be boolean")
    try:
        accounting["max_api_retries"] = int(accounting.get("max_api_retries", 0))
    except (TypeError, ValueError) as exc:
        raise ProtocolError("accounting.max_api_retries must be an integer") from exc
    if accounting["max_api_retries"] < 0:
        raise ProtocolError("accounting.max_api_retries must be non-negative")
    return accounting


def _validate_llm(payload: Mapping[str, Any], role: str) -> dict[str, Any]:
    llm = dict(_require_mapping(payload.get("llm"), path="llm"))
    for field_name in ("provider", "model", "model_version", "prompt_sha256", "operator_protocol", "api_date"):
        _require_text(llm.get(field_name), path=f"llm.{field_name}")
    _require_sha256(llm.get("prompt_sha256"), path="llm.prompt_sha256")
    _require_date(llm.get("api_date"), path="llm.api_date")
    for field_name in ("temperature", "top_p"):
        try:
            value = float(llm[field_name])
        except (KeyError, TypeError, ValueError) as exc:
            raise ProtocolError(f"llm.{field_name} must be numeric") from exc
        if not 0.0 <= value <= 1.0:
            raise ProtocolError(f"llm.{field_name} must be between 0 and 1")
        llm[field_name] = value
    try:
        llm["max_output_tokens"] = int(llm.get("max_output_tokens"))
    except (TypeError, ValueError) as exc:
        raise ProtocolError("llm.max_output_tokens must be an integer") from exc
    if llm["max_output_tokens"] < 0 or (role == "formal" and llm["max_output_tokens"] == 0):
        raise ProtocolError("llm.max_output_tokens is invalid")
    retry_policy = _require_mapping(llm.get("retry_policy"), path="llm.retry_policy")
    try:
        max_attempts = int(retry_policy.get("max_attempts"))
        backoff_seconds = float(retry_policy.get("backoff_seconds"))
    except (TypeError, ValueError) as exc:
        raise ProtocolError("llm.retry_policy max_attempts/backoff_seconds are invalid") from exc
    if max_attempts < 1 or backoff_seconds < 0.0:
        raise ProtocolError("llm.retry_policy contains invalid values")
    llm["retry_policy"] = {"max_attempts": max_attempts, "backoff_seconds": backoff_seconds}
    return llm


def _normalize(
    payload: Mapping[str, Any],
    *,
    role: str,
    seed: int,
    replicates: int,
    budgets: tuple[int, ...],
    conditions: tuple[dict[str, Any], ...],
    windows: dict[str, dict[str, str]],
    data: dict[str, Any],
    universe: dict[str, Any],
    engine: dict[str, Any],
    cost: dict[str, Any],
    grammar: dict[str, Any],
    objectives: tuple[dict[str, Any], ...],
    statistics: dict[str, Any],
    accounting: dict[str, Any],
    llm: dict[str, Any],
) -> dict[str, Any]:
    normalized = dict(payload)
    normalized.update(
        {
            "schema_version": 1,
            "protocol_id": _require_text(payload.get("protocol_id"), path="protocol_id"),
            "experiment_id": _require_text(payload.get("experiment_id"), path="experiment_id"),
            "role": role,
            "seed": seed,
            "replicates": replicates,
            "budgets": list(budgets),
            "conditions": [dict(item) for item in conditions],
            "windows": windows,
            "data": data,
            "universe": universe,
            "engine": engine,
            "cost": cost,
            "grammar": grammar,
            "objectives": [dict(item) for item in objectives],
            "statistics": statistics,
            "accounting": accounting,
            "llm": llm,
        }
    )
    return normalized


def validate_protocol(payload: Mapping[str, Any]) -> dict[str, Any]:
    role, seed, replicates, budgets = _validate_header(payload)
    conditions = _validate_conditions(payload.get("conditions"))
    windows = _validate_windows(payload.get("windows"))
    data = _validate_data(payload, role)
    universe = _validate_universe(payload, role)
    engine = _validate_engine(payload, role)
    cost = _validate_cost(payload)
    grammar, objectives = _validate_grammar_and_objectives(payload)
    _validate_formal_constraints(role, replicates, conditions, objectives)
    statistics = _validate_statistics(payload.get("statistics"))
    if statistics["primary_budget"] not in budgets:
        raise ProtocolError("statistics.primary_budget must be one of budgets")
    accounting = _validate_accounting(payload)
    llm = _validate_llm(payload, role)
    if role == "formal":
        placeholders = _find_placeholders(payload)
        if placeholders:
            raise ProtocolError(f"formal protocol contains unresolved placeholders: {placeholders}")
    return _normalize(
        payload,
        role=role,
        seed=seed,
        replicates=replicates,
        budgets=budgets,
        conditions=conditions,
        windows=windows,
        data=data,
        universe=universe,
        engine=engine,
        cost=cost,
        grammar=grammar,
        objectives=objectives,
        statistics=statistics,
        accounting=accounting,
        llm=llm,
    )


__all__ = ["validate_protocol"]
