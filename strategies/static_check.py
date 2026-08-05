"""Static guardrails for template-generated strategy modules."""
from __future__ import annotations

import argparse
import ast
import json
import math
import re
from datetime import date
from pathlib import Path
from typing import Any, Iterable


EXECUTION_HOOKS = {
    "panel": ("build_panel_features", "build_panel_signals"),
    "single": ("build_single_signals",),
    "fixed_rebalance": (),
}
PANEL_HOOKS = EXECUTION_HOOKS["panel"]
FORBIDDEN_CALLS = ("get_config",)
ALLOWED_DIRECTIONS = {"", "buy", "sell", "hold"}
STANDARD_SIGNAL_COLUMNS = {
    "direction",
    "buy_signal_raw",
    "sell_signal_raw",
    "buy_signal",
    "sell_signal",
    "next_up_limit_ok",
}
STANDARD_SIGNAL_CONSTANTS = {
    "SIGNAL_COL_DIRECTION",
    "SIGNAL_COL_BUY_RAW",
    "SIGNAL_COL_SELL_RAW",
    "SIGNAL_COL_BUY",
    "SIGNAL_COL_SELL",
    "RISK_COL_NEXT_UP_LIMIT_OK",
}
COMMON_INPUT_COLUMNS = {
    "trade_date",
    "stock_code",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "amount",
    "stock_name",
    "net_mf_amount",
    "net_amount",
    "net_amount_rate",
    "pre_close",
    "pct_chg",
}
REMOVED_META_KEYS = {
    "use_market_rank": "use_market_features",
    "market_feature_source_col": "market_rank_specs",
    "market_rank_feature_col": "market_rank_specs",
    "market_rank_passthrough_cols": "market_feature_passthrough_cols",
    "market_rank_col": "market_rank_specs",
    "market_rank_ascending": "market_rank_specs",
    "market_rank_output_col": "market_rank_specs",
    "market_rank_pct_col": "market_rank_specs",
    "market_rank_count_col": "market_rank_specs",
}
LEGACY_SIGNAL_WRITER_FUNCTIONS = {
    "_finalize_signals",
    "_finalize_panel_signals",
    "_apply_guardrails",
}
CAPABILITY_HOOKS = {
    "use_market_features": "build_panel_features",
    "use_index_timing": "build_time_ok",
    "use_board_timing": "build_board_time_ok",
}
TEMPLATE_STRATEGY_NAMES = {
    "template_rule_first_topn",
    "template_causal_momentum_factor_topn",
}
TEMPLATE_HYPOTHESES = {
    "Rule-based trend, momentum, liquidity, and risk filters can produce auditable TopN candidates.",
    "Causally normalized medium-term momentum can rank same-day TopN candidates.",
}
EDITABLE_OPEN_RE = re.compile(r"<editable\s+id=[\"']([^\"']+)[\"']")
AUTHORING_PLACEHOLDER_RE = re.compile(r"__REQUIRED__|<required(?:\s+[^>]*)?>", re.IGNORECASE)
EVAL_SIGNAL_WRITE_RE = re.compile(
    r"(?:^|[;\n])\s*(direction|buy_signal_raw|sell_signal_raw|buy_signal|sell_signal|next_up_limit_ok)\s*=",
    re.IGNORECASE,
)


def _read_source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _editable_ids(source: str) -> list[str]:
    return EDITABLE_OPEN_RE.findall(source)


def _function_defs(tree: ast.AST) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    return {
        node.name: node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _call_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def _literal_number(node: ast.AST) -> int | float | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if (
        isinstance(node, ast.UnaryOp)
        and isinstance(node.op, ast.USub)
        and isinstance(node.operand, ast.Constant)
        and isinstance(node.operand.value, (int, float))
    ):
        return -node.operand.value
    return None


def _subscript_column_name(node: ast.AST) -> str | None:
    if not isinstance(node, ast.Subscript):
        return None
    sub = node.slice
    if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
        return sub.value
    if isinstance(sub, ast.Name) and sub.id in STANDARD_SIGNAL_CONSTANTS:
        return sub.id
    return None


def _signal_column_tokens(node: ast.AST) -> set[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value} if node.value in STANDARD_SIGNAL_COLUMNS else set()
    if isinstance(node, ast.Name) and node.id in STANDARD_SIGNAL_CONSTANTS:
        return {node.id}
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        columns: set[str] = set()
        for item in node.elts:
            columns.update(_signal_column_tokens(item))
        return columns
    return set()


def _target_signal_columns(target: ast.AST, *, aliases: set[str]) -> set[str]:
    if isinstance(target, (ast.Tuple, ast.List)):
        columns: set[str] = set()
        for item in target.elts:
            columns.update(_target_signal_columns(item, aliases=aliases))
        return columns
    if not isinstance(target, ast.Subscript):
        return set()

    if isinstance(target.value, ast.Attribute) and target.value.attr in {"loc", "at"}:
        if not _expression_is_dataframe(
            target.value.value,
            aliases=aliases,
            dataframe_functions=set(),
        ):
            return set()
        selector = target.slice
        if isinstance(selector, ast.Tuple) and len(selector.elts) >= 2:
            return _signal_column_tokens(selector.elts[1])
        return set()
    if not _expression_is_dataframe(
        target.value,
        aliases=aliases,
        dataframe_functions=set(),
    ):
        return set()
    return _signal_column_tokens(target.slice)


def _dict_signal_keys(node: ast.AST) -> set[str]:
    if not isinstance(node, ast.Dict):
        return set()
    columns: set[str] = set()
    for key in node.keys:
        if key is not None:
            columns.update(_signal_column_tokens(key))
    return columns


def _dict_signal_values(node: ast.AST) -> set[str]:
    if not isinstance(node, ast.Dict):
        return set()
    columns: set[str] = set()
    for value in node.values:
        columns.update(_signal_column_tokens(value))
    return columns


def _keyword_value(node: ast.Call, name: str) -> ast.AST | None:
    for keyword in node.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


def _call_signal_columns(node: ast.Call, *, aliases: set[str]) -> set[str]:
    if not isinstance(node.func, ast.Attribute) or not _expression_is_dataframe(
        node.func.value,
        aliases=aliases,
        dataframe_functions=set(),
    ):
        return set()
    call_name = _call_name(node)
    if call_name == "assign":
        columns = {
            str(keyword.arg)
            for keyword in node.keywords
            if keyword.arg in STANDARD_SIGNAL_COLUMNS
        }
        for keyword in node.keywords:
            if keyword.arg is None:
                columns.update(_dict_signal_keys(keyword.value))
        return columns

    if call_name == "insert":
        column_node = node.args[1] if len(node.args) >= 2 else _keyword_value(node, "column")
        return set() if column_node is None else _signal_column_tokens(column_node)

    if call_name == "eval":
        expression = node.args[0] if node.args else _keyword_value(node, "expr")
        if isinstance(expression, ast.Constant) and isinstance(expression.value, str):
            return {match.group(1) for match in EVAL_SIGNAL_WRITE_RE.finditer(expression.value)}
        return set()

    if call_name == "rename":
        columns_mapping = _keyword_value(node, "columns")
        return set() if columns_mapping is None else _dict_signal_values(columns_mapping)

    return set()


def _function_scope_by_node(tree: ast.AST) -> dict[ast.AST, str]:
    scope: dict[ast.AST, str] = {}

    class _Visitor(ast.NodeVisitor):
        def __init__(self) -> None:
            self.stack: list[str] = []

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            self.stack.append(node.name)
            scope[node] = node.name
            self.generic_visit(node)
            self.stack.pop()

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
            self.stack.append(node.name)
            scope[node] = node.name
            self.generic_visit(node)
            self.stack.pop()

        def generic_visit(self, node: ast.AST) -> None:
            if self.stack:
                scope[node] = self.stack[-1]
            super().generic_visit(node)

    _Visitor().visit(tree)
    return scope


def _period_argument(node: ast.Call) -> ast.AST | None:
    period_node: ast.AST | None = node.args[0] if node.args else None
    for keyword in node.keywords:
        if keyword.arg == "periods":
            return keyword.value
    return period_node


def _future_period_issue(
    node: ast.Call,
    *,
    call_name: str,
    severity: str,
    path: str,
) -> dict[str, str] | None:
    if call_name not in {"shift", "pct_change"}:
        return None
    period_node = _period_argument(node)
    value = _literal_number(period_node) if period_node is not None else None
    if value is None or value >= 0:
        return None
    code = "future_data_shift" if call_name == "shift" else "future_data_pct_change"
    return {
        "severity": severity,
        "code": code,
        "message": f"{path}:{getattr(node, 'lineno', '?')} uses {call_name}({value})",
    }


def _centered_rolling_issue(
    node: ast.Call,
    *,
    call_name: str,
    severity: str,
    path: str,
) -> dict[str, str] | None:
    if call_name != "rolling":
        return None
    centered = any(
        keyword.arg == "center"
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is True
        for keyword in node.keywords
    )
    if not centered:
        return None
    return {
        "severity": severity,
        "code": "future_data_centered_rolling",
        "message": f"{path}:{getattr(node, 'lineno', '?')} uses rolling(center=True)",
    }


def _find_future_data_calls(
    tree: ast.AST,
    *,
    path: str,
    strict_authoring: bool = False,
) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    scopes = _function_scope_by_node(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        legacy_writer = scopes.get(node, "") in LEGACY_SIGNAL_WRITER_FUNCTIONS
        severity = "warning" if legacy_writer and not strict_authoring else "error"
        call_name = _call_name(node)
        for issue in (
            _future_period_issue(
                node,
                call_name=call_name,
                severity=severity,
                path=path,
            ),
            _centered_rolling_issue(
                node,
                call_name=call_name,
                severity=severity,
                path=path,
            ),
        ):
            if issue is not None:
                issues.append(issue)
    return issues


def _find_standard_signal_writes(
    tree: ast.AST,
    *,
    path: str,
    strict_authoring: bool = False,
) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    for func, nodes, aliases in _dataframe_function_scopes(tree):
        for node in nodes:
            targets: list[ast.AST] = []
            if isinstance(node, ast.Assign):
                targets = list(node.targets)
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
            elif isinstance(node, ast.AugAssign):
                targets = [node.target]
            columns: set[str] = set()
            for target in targets:
                columns.update(_target_signal_columns(target, aliases=aliases))
            if isinstance(node, ast.Call):
                columns.update(_call_signal_columns(node, aliases=aliases))
            if not columns:
                continue
            legacy_writer = func.name in LEGACY_SIGNAL_WRITER_FUNCTIONS
            issues.append(
                {
                    "severity": "warning" if legacy_writer and not strict_authoring else "error",
                    "code": "legacy_standard_signal_write" if legacy_writer else "direct_standard_signal_write",
                    "message": (
                        f"{path}:{getattr(node, 'lineno', '?')} writes standard signal columns outside guardrails: "
                        f"{sorted(columns, key=str.casefold)}"
                    ),
                }
            )
    return issues


def _find_removed_meta_keys(tree: ast.AST, *, path: str) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        for key in node.keys:
            if isinstance(key, ast.Constant) and isinstance(key.value, str) and key.value in REMOVED_META_KEYS:
                replacement = REMOVED_META_KEYS[key.value]
                issues.append(
                    {
                        "severity": "error",
                        "code": "removed_strategy_meta_key",
                        "message": f"{path}:{getattr(key, 'lineno', '?')} uses removed STRATEGY_META key {key.value!r}; use {replacement!r}",
                    }
                )
    return issues


def _literal_dict_by_name(tree: ast.AST, name: str) -> dict[str, Any]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    try:
                        value = ast.literal_eval(node.value)
                    except Exception:
                        return {}
                    return value if isinstance(value, dict) else {}
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if not isinstance(item, ast.Assign):
                    continue
                for target in item.targets:
                    if isinstance(target, ast.Name) and target.id == name:
                        try:
                            value = ast.literal_eval(item.value)
                        except Exception:
                            return {}
                        return value if isinstance(value, dict) else {}
    return {}


def _named_assignment_value(tree: ast.AST, name: str) -> tuple[bool, ast.AST | None]:
    containers: list[list[ast.stmt]] = [list(getattr(tree, "body", []))]
    for node in getattr(tree, "body", []):
        if isinstance(node, ast.ClassDef) and node.name == "Strategy":
            containers.append(node.body)
    for body in containers:
        for node in body:
            if isinstance(node, ast.Assign):
                if any(isinstance(target, ast.Name) and target.id == name for target in node.targets):
                    return True, node.value
            elif isinstance(node, ast.AnnAssign):
                if isinstance(node.target, ast.Name) and node.target.id == name:
                    return True, node.value
    return False, None


def _literal_dict_status(tree: ast.AST, name: str) -> tuple[str, dict[str, Any]]:
    found, value_node = _named_assignment_value(tree, name)
    if not found:
        return "missing", {}
    if value_node is None:
        return "nonliteral", {}
    try:
        value = ast.literal_eval(value_node)
    except Exception:
        return "nonliteral", {}
    if not isinstance(value, dict):
        return "nonliteral", {}
    return "ok", value


def _strategy_meta_flag(
    meta: dict[str, Any],
    key: str,
    *,
    default: bool = False,
) -> bool | None:
    if key not in meta:
        return default
    value = meta.get(key)
    if isinstance(value, bool):
        return value
    token = str(value).strip().casefold()
    if token in {"1", "true", "yes", "y", "on"}:
        return True
    if token in {"0", "false", "no", "n", "off"}:
        return False
    return None


def _authoring_function_defs(tree: ast.AST) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    functions: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
    for node in getattr(tree, "body", []):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions[node.name] = node
        elif isinstance(node, ast.ClassDef) and node.name == "Strategy":
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    functions[item.name] = item
    return functions


def _module_function_defs(tree: ast.AST) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    return {
        node.name: node
        for node in getattr(tree, "body", [])
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _module_assignment_values(tree: ast.AST, name: str) -> list[ast.AST | None]:
    values: list[ast.AST | None] = []
    for node in getattr(tree, "body", []):
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name
            for target in node.targets
        ):
            values.append(node.value)
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == name
        ):
            values.append(node.value)
        elif (
            isinstance(node, ast.AugAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == name
        ):
            values.append(None)
    return values


def _class_assignment_values(class_node: ast.ClassDef, name: str) -> list[ast.AST | None]:
    values: list[ast.AST | None] = []
    for node in class_node.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name
            for target in node.targets
        ):
            values.append(node.value)
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == name
        ):
            values.append(node.value)
        elif (
            isinstance(node, ast.AugAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == name
        ):
            values.append(None)
    return values


def _hook_placeholder_reason(func: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    body = list(func.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        if isinstance(body[0].value.value, str):
            body = body[1:]
    if not body or all(isinstance(node, ast.Pass) for node in body):
        return "pass"
    for node in ast.walk(func):
        if not isinstance(node, ast.Raise):
            continue
        exc = node.exc
        if isinstance(exc, ast.Name) and exc.id == "NotImplementedError":
            return "NotImplementedError"
        if isinstance(exc, ast.Call) and isinstance(exc.func, ast.Name) and exc.func.id == "NotImplementedError":
            return "NotImplementedError"
    return ""


def _attribute_path(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _attribute_path(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def _module_non_import_binding_names(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in getattr(tree, "body", []):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(
                target.id
                for target in node.targets
                if isinstance(target, ast.Name)
            )
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def _strategy_export(tree: ast.AST) -> tuple[str, ast.AST | None]:
    exports: list[tuple[str, ast.AST]] = []
    for node in getattr(tree, "body", []):
        if isinstance(node, ast.ClassDef) and node.name == "Strategy":
            exports.append(("class", node))
            continue
        value: ast.AST | None = None
        targets: list[ast.AST] = []
        if isinstance(node, ast.Assign):
            value = node.value
            targets = list(node.targets)
        elif isinstance(node, ast.AnnAssign):
            value = node.value
            targets = [node.target]
        if value is not None and any(
            isinstance(target, ast.Name) and target.id == "Strategy"
            for target in targets
        ):
            exports.append(("factory" if isinstance(value, ast.Call) else "invalid", value))
    if not exports:
        return "missing", None
    if len(exports) != 1:
        return "multiple", None
    return exports[0]


def _imported_symbol_paths(
    tree: ast.AST,
    *,
    module: str,
    symbol: str,
    before: ast.AST | None = None,
) -> set[str]:
    paths: set[str] = set()
    parent_module, _, child_module = module.rpartition(".")
    before_line = int(getattr(before, "lineno", 0)) if before is not None else 0
    for node in getattr(tree, "body", []):
        if before_line and int(getattr(node, "lineno", 0)) >= before_line:
            continue
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module == module:
            for imported in node.names:
                if imported.name == symbol:
                    paths.add(imported.asname or imported.name)
        elif isinstance(node, ast.Import):
            for imported in node.names:
                if imported.name == module:
                    prefix = imported.asname or module
                    paths.add(f"{prefix}.{symbol}")
        elif (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and node.module == parent_module
        ):
            for imported in node.names:
                if imported.name == child_module:
                    prefix = imported.asname or imported.name
                    paths.add(f"{prefix}.{symbol}")
    rebound_names = _module_non_import_binding_names(tree)
    return {
        path
        for path in paths
        if path.split(".", maxsplit=1)[0] not in rebound_names
    }


def _direct_factory_paths(
    tree: ast.AST,
    *,
    before: ast.AST | None = None,
) -> set[str]:
    return _imported_symbol_paths(
        tree,
        module="strategies.api",
        symbol="create_strategy_class",
        before=before,
    )


def _template_runtime_factory_paths(
    tree: ast.AST,
    *,
    before: ast.AST | None = None,
) -> set[str]:
    return _imported_symbol_paths(
        tree,
        module="strategies.api",
        symbol="create_template_runtime",
        before=before,
    )


def _template_runtime_constructor_paths(
    tree: ast.AST,
    *,
    before: ast.AST | None = None,
) -> set[str]:
    return _imported_symbol_paths(
        tree,
        module="strategies.api",
        symbol="TemplateRuntime",
        before=before,
    )


def _base_strategy_paths(
    tree: ast.AST,
    *,
    before: ast.AST | None = None,
) -> set[str]:
    return _imported_symbol_paths(
        tree,
        module="strategies.api",
        symbol="BaseStrategy",
        before=before,
    )


def _class_function_defs(
    class_node: ast.ClassDef,
) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    return {
        node.name: node
        for node in class_node.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _class_assignment_names(class_node: ast.ClassDef) -> set[str]:
    names: set[str] = set()
    for node in class_node.body:
        if isinstance(node, ast.Assign):
            names.update(
                target.id
                for target in node.targets
                if isinstance(target, ast.Name)
            )
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def _class_assignment_value(class_node: ast.ClassDef, name: str) -> ast.AST | None:
    for node in class_node.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name
            for target in node.targets
        ):
            return node.value
        if (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == name
        ):
            return node.value
    return None


def _module_literal_dict(tree: ast.AST, name: str) -> dict[str, Any] | None:
    for node in getattr(tree, "body", []):
        value: ast.AST | None = None
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name
            for target in node.targets
        ):
            value = node.value
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == name
        ):
            value = node.value
        if value is None:
            continue
        try:
            parsed = ast.literal_eval(value)
        except Exception:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def _class_strategy_meta_matches_contract(
    class_node: ast.ClassDef,
    *,
    tree: ast.AST,
    meta: dict[str, Any],
) -> bool:
    value = _class_assignment_value(class_node, "STRATEGY_META")
    if isinstance(value, ast.Name) and value.id == "STRATEGY_META":
        return _module_literal_dict(tree, "STRATEGY_META") == meta
    if value is None:
        return False
    try:
        parsed = ast.literal_eval(value)
    except Exception:
        return False
    return isinstance(parsed, dict) and parsed == meta


def _strategy_factory_kind(
    node: ast.Call,
    *,
    direct_factory_paths: set[str] | None = None,
    template_runtime_verified: bool,
) -> str:
    path = _attribute_path(node.func)
    if path in (direct_factory_paths or set()):
        return "direct"
    if path == "_RUNTIME.create_strategy_class" and template_runtime_verified:
        return "template_runtime"
    return ""


def _is_named_symbol(node: ast.AST, expected: str) -> bool:
    return isinstance(node, ast.Name) and node.id == expected


def _is_module_function_reference(
    node: ast.AST | None,
    module_functions: dict[str, ast.FunctionDef | ast.AsyncFunctionDef],
) -> bool:
    return isinstance(node, ast.Name) and node.id in module_functions


def _module_function_reference_node(
    node: ast.AST | None,
    module_functions: dict[str, ast.FunctionDef | ast.AsyncFunctionDef],
) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    if isinstance(node, ast.Name):
        return module_functions.get(node.id)
    return None


def _template_runtime_contract_issues(
    tree: ast.AST,
    *,
    module_functions: dict[str, ast.FunctionDef | ast.AsyncFunctionDef],
    path: str,
) -> list[dict[str, str]]:
    runtime_values = _module_assignment_values(tree, "_RUNTIME")
    runtime_value = runtime_values[0] if len(runtime_values) == 1 else None
    valid_runtime_binding = len(runtime_values) == 1

    if not valid_runtime_binding:
        return [
            {
                "severity": "error",
                "code": "template_runtime_binding_count_invalid",
                "message": (
                    f"{path}: _RUNTIME must be assigned exactly once from the imported "
                    "create_template_runtime() or TemplateRuntime()"
                ),
            }
        ]

    if not isinstance(runtime_value, ast.Call):
        return [
            {
                "severity": "error",
                "code": "unverifiable_template_runtime",
                "message": (
                    f"{path}: _RUNTIME must come from an imported strategies.api "
                    "create_template_runtime() or TemplateRuntime()"
                ),
            }
        ]
    runtime_path = _attribute_path(runtime_value.func)
    if runtime_path in _template_runtime_factory_paths(tree, before=runtime_value):
        runtime_kind = "factory"
    elif runtime_path in _template_runtime_constructor_paths(tree, before=runtime_value):
        runtime_kind = "constructor"
    else:
        runtime_kind = ""
    if not runtime_kind:
        return [
            {
                "severity": "error",
                "code": "unverifiable_template_runtime",
                "message": (
                    f"{path}: _RUNTIME must come from an imported strategies.api "
                    "create_template_runtime() or TemplateRuntime()"
                ),
            }
        ]

    runtime_label = (
        "create_template_runtime()"
        if runtime_kind == "factory"
        else "TemplateRuntime()"
    )
    if runtime_value.args or any(keyword.arg is None for keyword in runtime_value.keywords):
        return [
            {
                "severity": "error",
                "code": "dynamic_template_runtime_wiring",
                "message": (
                    f"{path}: {runtime_label} requires explicit keyword wiring"
                ),
            }
        ]

    keyword_names = [
        keyword.arg
        for keyword in runtime_value.keywords
        if keyword.arg is not None
    ]
    duplicate_names = sorted(
        {name for name in keyword_names if keyword_names.count(name) > 1},
        key=str.casefold,
    )
    keyword_values = {
        keyword.arg: keyword.value
        for keyword in runtime_value.keywords
        if keyword.arg is not None
    }
    required_bindings = (
        {
            "strategy_meta",
            "build_signal_frame",
            "build_panel_feature_sources",
            "build_index_timing_signal",
            "build_board_timing_signal",
        }
        if runtime_kind == "factory"
        else {
            "strategy_meta",
            "build_signal_frame_hook",
            "build_panel_feature_sources_hook",
            "build_index_timing_signal",
            "build_board_timing_signal",
        }
    )
    missing_bindings = sorted(required_bindings - set(keyword_values), key=str.casefold)
    unexpected_bindings = sorted(set(keyword_values) - required_bindings, key=str.casefold)
    if missing_bindings or duplicate_names or unexpected_bindings:
        return [
            {
                "severity": "error",
                "code": "template_runtime_hook_not_wired",
                "message": (
                    f"{path}: {runtime_label} wiring must be explicit and exact; "
                    f"missing={missing_bindings}, duplicate={duplicate_names}, "
                    f"unexpected={unexpected_bindings}"
                ),
            }
        ]

    invalid_bindings = sorted(
        name
        for name, value in keyword_values.items()
        if not (
            _is_named_symbol(value, "STRATEGY_META")
            if name == "strategy_meta"
            else _is_module_function_reference(value, module_functions)
        )
    )
    if invalid_bindings:
        return [
            {
                "severity": "error",
                "code": "template_runtime_binding_invalid",
                "message": (
                    f"{path}: {runtime_label} has unverifiable bindings: "
                    f"{invalid_bindings}"
                ),
            }
        ]
    return []


def _invalid_strategy_meta_schema_issue(*, path: str, message: str) -> dict[str, str]:
    detail = " ".join(str(message or "").split())
    if not detail:
        detail = "schema validation failed"
    return {
        "severity": "error",
        "code": "invalid_strategy_meta_schema",
        "message": f"{path}: invalid literal STRATEGY_META: {detail}",
    }


def _risk_control_contract_issues(risk_spec: Any, *, path: str) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []

    dd_thresholds = (
        float(risk_spec.lock_dd),
        float(risk_spec.danger_dd),
        float(risk_spec.warn_dd),
    )
    if not all(math.isfinite(value) for value in dd_thresholds) or not (
        dd_thresholds[0] <= dd_thresholds[1] <= dd_thresholds[2] <= 0.0
    ):
        issues.append(
            {
                "severity": "error",
                "code": "invalid_risk_thresholds",
                "message": (
                    f"{path}: risk_control drawdown thresholds must be finite and ordered "
                    "lock_dd <= danger_dd <= warn_dd <= 0"
                ),
            }
        )

    nv_thresholds = (
        float(risk_spec.nv_clear),
        float(risk_spec.nv_danger),
        float(risk_spec.nv_warn),
    )
    if not all(math.isfinite(value) for value in nv_thresholds) or not (
        0.0 <= nv_thresholds[0] <= nv_thresholds[1] <= nv_thresholds[2]
    ):
        issues.append(
            {
                "severity": "error",
                "code": "invalid_risk_thresholds",
                "message": (
                    f"{path}: risk_control NAV thresholds must be finite and ordered "
                    "0 <= nv_clear <= nv_danger <= nv_warn"
                ),
            }
        )

    ratio_groups = (
        ("dd_ratios", risk_spec.dd_ratios),
        ("nv_ratios", risk_spec.nv_ratios),
    )
    for field, raw_ratios in ratio_groups:
        ratios = tuple(float(value) for value in raw_ratios)
        if not all(math.isfinite(value) and value >= 0.0 for value in ratios):
            issues.append(
                {
                    "severity": "error",
                    "code": "invalid_risk_ratios",
                    "message": f"{path}: risk_control.{field} values must be finite and non-negative",
                }
            )

    return issues


def _strict_validation_period(
    validation: dict[str, Any],
    *,
    keys: tuple[str, ...],
    label: str,
    path: str,
) -> tuple[tuple[date, date] | None, list[dict[str, str]]]:
    raw: Any = None
    for key in keys:
        if key in validation:
            raw = validation.get(key)
            break
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        return None, []

    parsed: list[date] = []
    for value in raw:
        token = value if isinstance(value, str) else ""
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", token):
            return None, [
                {
                    "severity": "error",
                    "code": f"invalid_{label}_period",
                    "message": (
                        f"{path}: STRATEGY_META.validation {label} period dates "
                        "must use YYYY-MM-DD"
                    ),
                }
            ]
        try:
            parsed.append(date.fromisoformat(token))
        except ValueError:
            return None, [
                {
                    "severity": "error",
                    "code": f"invalid_{label}_period",
                    "message": (
                        f"{path}: STRATEGY_META.validation {label} period contains "
                        f"an invalid calendar date: {token}"
                    ),
                }
            ]

    if parsed[0] > parsed[1]:
        return None, [
            {
                "severity": "error",
                "code": f"invalid_{label}_period",
                "message": (
                    f"{path}: STRATEGY_META.validation {label} period must satisfy "
                    "start <= end"
                ),
            }
        ]
    return (parsed[0], parsed[1]), []


def _strict_validation_contract_issues(
    strategy_spec: Any,
    *,
    path: str,
) -> list[dict[str, str]]:
    validation = strategy_spec.validation
    if not isinstance(validation, dict):
        return []
    train_period, train_issues = _strict_validation_period(
        validation,
        keys=("train_period", "in_sample_period", "is_period"),
        label="train",
        path=path,
    )
    test_period, test_issues = _strict_validation_period(
        validation,
        keys=("test_period", "out_of_sample_period", "oos_period"),
        label="test",
        path=path,
    )
    issues = [*train_issues, *test_issues]
    if (
        train_period is not None
        and test_period is not None
        and train_period[1] >= test_period[0]
    ):
        issues.append(
            {
                "severity": "error",
                "code": "overlapping_validation_periods",
                "message": (
                    f"{path}: validation periods must satisfy train_end < test_start"
                ),
            }
        )
    return issues


def _strict_strategy_meta_schema_issues(meta: dict[str, Any], *, path: str) -> list[dict[str, str]]:
    try:
        from types import SimpleNamespace

        from core.exceptions import ConfigurationError, StrategyError
        from strategies.spec import get_strategy_runtime_specs, validate_strategy_contract
    except Exception:
        return [
            _invalid_strategy_meta_schema_issue(
                path=path,
                message="runtime strategy schema validator is unavailable",
            )
        ]

    try:
        strategy_spec, risk_spec = get_strategy_runtime_specs(
            module=SimpleNamespace(STRATEGY_META=meta)
        )
        contract_report = validate_strategy_contract(strategy_spec, strict=True)
    except (ConfigurationError, StrategyError) as exc:
        return [_invalid_strategy_meta_schema_issue(path=path, message=str(exc))]
    except Exception:
        return [
            _invalid_strategy_meta_schema_issue(
                path=path,
                message="unexpected failure while validating strategy metadata",
            )
        ]

    issues = [
        {
            "severity": "error",
            "code": str(issue.get("code") or "invalid_strategy_contract"),
            "message": f"{path}: {str(issue.get('message') or 'invalid strategy research contract')}",
        }
        for issue in contract_report.get("issues", [])
    ]
    issues.extend(_strict_validation_contract_issues(strategy_spec, path=path))
    issues.extend(_risk_control_contract_issues(risk_spec, path=path))
    return issues


def _find_strict_authoring_issues(
    tree: ast.AST,
    *,
    source: str,
    path: str,
) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    module_meta_values = _module_assignment_values(tree, "STRATEGY_META")
    if len(module_meta_values) > 1:
        issues.append(
            {
                "severity": "error",
                "code": "multiple_strategy_meta_bindings",
                "message": f"{path}: module STRATEGY_META must be assigned exactly once",
            }
        )
    meta_status, meta = _literal_dict_status(tree, "STRATEGY_META")
    if meta_status != "ok":
        code = "missing_strategy_meta" if meta_status == "missing" else "nonliteral_strategy_meta"
        issues.append(
            {
                "severity": "error",
                "code": code,
                "message": f"{path}: strict authoring requires a literal STRATEGY_META dictionary",
            }
        )

    if AUTHORING_PLACEHOLDER_RE.search(source):
        issues.append(
            {
                "severity": "error",
                "code": "unresolved_authoring_placeholder",
                "message": f"{path}: unresolved __REQUIRED__/<required> authoring placeholder",
            }
        )

    if meta_status == "ok":
        issues.extend(_strict_strategy_meta_schema_issues(meta, path=path))
        for flag in (*CAPABILITY_HOOKS, "require_board_member"):
            if flag in meta and _strategy_meta_flag(meta, flag) is None:
                issues.append(
                    {
                        "severity": "error",
                        "code": "invalid_capability_flag",
                        "message": f"{path}: STRATEGY_META.{flag} is not a valid boolean token",
                    }
                )
        for field in ("portfolio_num_j", "portfolio_num_i", "top_n"):
            if field not in meta:
                continue
            value = meta.get(field)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                issues.append(
                    {
                        "severity": "error",
                        "code": "invalid_authoring_integer_literal",
                        "message": (
                            f"{path}: STRATEGY_META.{field} must be a positive integer literal"
                        ),
                    }
                )
        if (
            _strategy_meta_flag(meta, "require_board_member") is True
            and not _board_codes_configured(
                meta.get("board_index_codes", meta.get("board_index_code", []))
            )
        ):
            issues.append(
                {
                    "severity": "error",
                    "code": "board_membership_requires_explicit_board_codes",
                    "message": (
                        f"{path}: require_board_member=True requires non-empty "
                        "STRATEGY_META['board_index_codes']"
                    ),
                }
            )
        strategy_name = str(meta.get("name", "")).strip()
        hypothesis = str(meta.get("hypothesis", "")).strip()
        if strategy_name in TEMPLATE_STRATEGY_NAMES or strategy_name.casefold().startswith("template_"):
            issues.append(
                {
                    "severity": "error",
                    "code": "template_strategy_identity",
                    "message": f"{path}: replace template strategy name {strategy_name!r}",
                }
            )
        if hypothesis in TEMPLATE_HYPOTHESES:
            issues.append(
                {
                    "severity": "error",
                    "code": "template_strategy_hypothesis",
                    "message": f"{path}: replace the template hypothesis with the candidate's research hypothesis",
                }
            )

    functions = _authoring_function_defs(tree)
    module_functions = _module_function_defs(tree)
    export_kind, export_node = _strategy_export(tree)
    factory_call = export_node if isinstance(export_node, ast.Call) else None
    strategy_class = export_node if isinstance(export_node, ast.ClassDef) else None
    class_functions = (
        _class_function_defs(strategy_class)
        if strategy_class is not None
        else {}
    )
    runtime_factory_syntax = bool(
        factory_call is not None
        and _attribute_path(factory_call.func) == "_RUNTIME.create_strategy_class"
    )
    runtime_contract_issues = (
        _template_runtime_contract_issues(
            tree,
            module_functions=module_functions,
            path=path,
        )
        if runtime_factory_syntax
        else []
    )
    issues.extend(runtime_contract_issues)
    factory_kind = (
        ""
        if factory_call is None
        else _strategy_factory_kind(
            factory_call,
            direct_factory_paths=_direct_factory_paths(tree, before=factory_call),
            template_runtime_verified=(
                runtime_factory_syntax and not runtime_contract_issues
            ),
        )
    )
    recognized_factory_call = bool(factory_kind)
    factory_keyword_values: dict[str, ast.AST] = {}
    if recognized_factory_call and factory_call is not None:
        factory_keyword_values = {
            keyword.arg: keyword.value
            for keyword in factory_call.keywords
            if keyword.arg is not None
        }
    factory_keyword_names = {
        name
        for name, value in factory_keyword_values.items()
        if not (isinstance(value, ast.Constant) and value.value is None)
    }
    has_dynamic_keywords = bool(
        factory_call is not None
        and recognized_factory_call
        and (
            bool(factory_call.args)
            or any(keyword.arg is None for keyword in factory_call.keywords)
        )
    )
    execution_mode = "panel"
    if meta_status == "ok":
        execution_mode = str(meta.get("execution_mode", "panel") or "panel").strip().casefold()
    required_hooks = set(EXECUTION_HOOKS.get(execution_mode, ()))
    if meta_status == "ok":
        for flag, hook_name in CAPABILITY_HOOKS.items():
            if _strategy_meta_flag(meta, flag) is True:
                required_hooks.add(hook_name)
                if (
                    export_kind != "class"
                    and hook_name not in module_functions
                    and hook_name not in factory_keyword_names
                    and factory_kind != "template_runtime"
                    and not has_dynamic_keywords
                ):
                    issues.append(
                        {
                            "severity": "error",
                            "code": "capability_hook_missing",
                            "message": f"{path}: {flag}=True requires callable hook {hook_name}()",
                        }
                    )

        market_specs = meta.get("market_rank_specs", []) or []
        aggregate_specs = meta.get("market_aggregate_specs", []) or []
        passthrough_cols = meta.get("market_feature_passthrough_cols", []) or []
        if _strategy_meta_flag(meta, "use_market_features") is False and (
            market_specs or aggregate_specs or passthrough_cols
        ):
            issues.append(
                {
                    "severity": "error",
                    "code": "disabled_market_features_have_specs",
                    "message": (
                        f"{path}: market feature specs/passthrough columns require "
                        "use_market_features=True"
                    ),
                }
            )

    if execution_mode == "panel":
        required_hooks.update(
            name
            for name in PANEL_HOOKS
            if name in functions or name in factory_keyword_names
        )
    required_hook_functions: dict[
        str,
        ast.FunctionDef | ast.AsyncFunctionDef,
    ] = {}
    for hook_name in required_hooks:
        func = functions.get(hook_name)
        value = factory_keyword_values.get(hook_name)
        resolved_function = _module_function_reference_node(value, module_functions)
        if resolved_function is not None:
            func = resolved_function
        if func is not None:
            required_hook_functions[hook_name] = func
    for hook_name in sorted(required_hooks, key=str.casefold):
        func = required_hook_functions.get(hook_name)
        if func is None:
            continue
        reason = _hook_placeholder_reason(func)
        if reason:
            issues.append(
                {
                    "severity": "error",
                    "code": "unimplemented_authoring_hook",
                    "message": f"{path}:{func.lineno} required hook {hook_name}() contains {reason}",
                }
            )

    required_function_names = {
        func.name
        for func in required_hook_functions.values()
    }
    for function_name, func in sorted(module_functions.items(), key=lambda item: item[0].casefold()):
        if function_name in required_function_names:
            continue
        if _hook_placeholder_reason(func) == "NotImplementedError":
            issues.append(
                {
                    "severity": "error",
                    "code": "unimplemented_module_function",
                    "message": f"{path}:{func.lineno} module function {function_name}() raises NotImplementedError",
                }
            )

    if export_kind == "missing":
        issues.append(
            {
                "severity": "error",
                "code": "missing_strategy_export",
                "message": f"{path}: strict authoring requires a module-level Strategy export",
            }
        )
    elif export_kind == "invalid" and isinstance(export_node, ast.Call):
        issues.append(
            {
                "severity": "error",
                "code": "unverifiable_strategy_export",
                "message": f"{path}: Strategy factory call cannot be statically verified",
            }
        )
    elif export_kind == "invalid":
        issues.append(
            {
                "severity": "error",
                "code": "invalid_strategy_export",
                "message": (
                    f"{path}: Strategy must be class Strategy(BaseStrategy) or a recognized "
                    "create_strategy_class() result"
                ),
            }
        )
    elif export_kind == "multiple":
        issues.append(
            {
                "severity": "error",
                "code": "multiple_strategy_exports",
                "message": f"{path}: Strategy must have exactly one module-level binding",
            }
        )
    elif export_kind == "factory" and not recognized_factory_call:
        issues.append(
            {
                "severity": "error",
                "code": "unverifiable_strategy_export",
                "message": f"{path}: Strategy factory call cannot be statically verified",
            }
        )
    elif strategy_class is not None:
        base_strategy_paths = _base_strategy_paths(tree, before=strategy_class)
        valid_base = any(
            _attribute_path(base) in base_strategy_paths
            for base in strategy_class.bases
        )
        if not valid_base:
            issues.append(
                {
                    "severity": "error",
                    "code": "invalid_strategy_class_base",
                    "message": f"{path}: class Strategy must directly inherit the imported BaseStrategy",
                }
            )
        class_meta_values = _class_assignment_values(strategy_class, "STRATEGY_META")
        if len(class_meta_values) > 1:
            issues.append(
                {
                    "severity": "error",
                    "code": "multiple_strategy_class_meta_bindings",
                    "message": (
                        f"{path}: class Strategy.STRATEGY_META must be assigned exactly once"
                    ),
                }
            )
        class_meta_value = _class_assignment_value(strategy_class, "STRATEGY_META")
        if class_meta_value is None:
            issues.append(
                {
                    "severity": "error",
                    "code": "missing_strategy_class_meta",
                    "message": f"{path}: class Strategy must expose class-level STRATEGY_META",
                }
            )
        elif meta_status != "ok" or not _class_strategy_meta_matches_contract(
            strategy_class,
            tree=tree,
            meta=meta,
        ):
            issues.append(
                {
                    "severity": "error",
                    "code": "invalid_strategy_class_meta",
                    "message": (
                        f"{path}: class Strategy.STRATEGY_META must be a literal contract "
                        "or the matching module STRATEGY_META"
                    ),
                }
            )
        missing_class_hooks = sorted(
            required_hooks - set(class_functions),
            key=str.casefold,
        )
        if missing_class_hooks:
            issues.append(
                {
                    "severity": "error",
                    "code": "strategy_class_hook_missing",
                    "message": f"{path}: class Strategy missing required hooks: {missing_class_hooks}",
                }
            )
    elif has_dynamic_keywords:
        issues.append(
            {
                "severity": "error",
                "code": "dynamic_strategy_factory_wiring",
                "message": (
                    f"{path}: Strategy factory positional/**kwargs wiring cannot be "
                    "statically verified"
                ),
            }
        )

    if factory_kind == "direct":
        wired_hooks = {"strategy_meta", *required_hooks}
        wired_hooks.update(
            name
            for name in PANEL_HOOKS
            if name in module_functions or name in factory_keyword_values
        )
        missing_wiring = sorted(wired_hooks - factory_keyword_names, key=str.casefold)
        if missing_wiring and not has_dynamic_keywords:
            issues.append(
                {
                    "severity": "error",
                    "code": "strategy_factory_hook_not_wired",
                    "message": f"{path}: create_strategy_class() missing explicit wiring: {missing_wiring}",
                }
            )
        invalid_bindings = sorted(
            name
            for name in wired_hooks & set(factory_keyword_values)
            if not (
                _is_named_symbol(factory_keyword_values[name], "STRATEGY_META")
                if name == "strategy_meta"
                else _is_module_function_reference(
                    factory_keyword_values[name],
                    module_functions,
                )
            )
        )
        if invalid_bindings:
            issues.append(
                {
                    "severity": "error",
                    "code": "strategy_factory_binding_invalid",
                    "message": (
                        f"{path}: create_strategy_class() has unverifiable or mismatched "
                        f"bindings: {invalid_bindings}"
                    ),
                }
            )
    elif factory_kind == "template_runtime":
        local_panel_hooks = {
            name
            for name in PANEL_HOOKS
            if name in module_functions
        }
        missing_wiring = sorted(local_panel_hooks - factory_keyword_names, key=str.casefold)
        if missing_wiring and not has_dynamic_keywords:
            issues.append(
                {
                    "severity": "error",
                    "code": "strategy_factory_hook_not_wired",
                    "message": f"{path}: _RUNTIME.create_strategy_class() missing panel wiring: {missing_wiring}",
                }
            )
        panel_bindings = local_panel_hooks | (
            set(PANEL_HOOKS) & set(factory_keyword_values)
        )
        invalid_bindings = sorted(
            name
            for name in panel_bindings & set(factory_keyword_values)
            if not _is_module_function_reference(
                factory_keyword_values[name],
                module_functions,
            )
        )
        if invalid_bindings:
            issues.append(
                {
                    "severity": "error",
                    "code": "strategy_factory_binding_invalid",
                    "message": (
                        f"{path}: _RUNTIME.create_strategy_class() has unverifiable panel "
                        f"bindings: {invalid_bindings}"
                    ),
                }
            )

    return issues


def _int_limit(limits: dict[str, Any], key: str) -> int | None:
    raw = limits.get(key)
    if raw is None:
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


DATAFRAME_PRESERVING_METHODS = {
    "assign",
    "astype",
    "clip",
    "copy",
    "drop",
    "drop_duplicates",
    "dropna",
    "fillna",
    "query",
    "reindex",
    "rename",
    "replace",
    "reset_index",
    "set_index",
    "sort_index",
    "sort_values",
    "where",
}


def _annotation_is_dataframe(node: ast.AST | None) -> bool:
    if node is None:
        return False
    path = _attribute_path(node)
    if path in {"DataFrame", "pd.DataFrame", "pandas.DataFrame"}:
        return True
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        compact = re.sub(r"\s+", "", node.value)
        return compact in {
            "DataFrame",
            "pd.DataFrame",
            "pandas.DataFrame",
            "DataFrame|None",
            "pd.DataFrame|None",
            "pandas.DataFrame|None",
            "None|DataFrame",
            "None|pd.DataFrame",
            "None|pandas.DataFrame",
        }
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        left_is_none = isinstance(node.left, ast.Constant) and node.left.value is None
        right_is_none = isinstance(node.right, ast.Constant) and node.right.value is None
        return (
            _annotation_is_dataframe(node.left) and right_is_none
        ) or (
            left_is_none and _annotation_is_dataframe(node.right)
        )
    if isinstance(node, ast.Subscript):
        wrapper = _attribute_path(node.value)
        if wrapper in {"Annotated", "typing.Annotated", "Optional", "typing.Optional"}:
            inner: ast.AST | None = node.slice
            if isinstance(inner, ast.Tuple):
                inner = inner.elts[0] if inner.elts else None
            return _annotation_is_dataframe(inner)
    return False


def _function_body_nodes(
    func: ast.FunctionDef | ast.AsyncFunctionDef,
) -> list[ast.AST]:
    nodes: list[ast.AST] = []

    class _Visitor(ast.NodeVisitor):
        def generic_visit(self, node: ast.AST) -> None:
            nodes.append(node)
            super().generic_visit(node)

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            return

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
            return

        def visit_ClassDef(self, node: ast.ClassDef) -> None:
            return

    visitor = _Visitor()
    for statement in func.body:
        visitor.visit(statement)
    return nodes


def _function_parameter_names(
    func: ast.FunctionDef | ast.AsyncFunctionDef,
) -> list[ast.arg]:
    args = func.args
    parameters = [*args.posonlyargs, *args.args, *args.kwonlyargs]
    if args.vararg is not None:
        parameters.append(args.vararg)
    if args.kwarg is not None:
        parameters.append(args.kwarg)
    return parameters


def _call_uses_inplace(node: ast.Call) -> bool:
    return any(
        keyword.arg == "inplace"
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is True
        for keyword in node.keywords
    )


def _expression_is_dataframe(
    node: ast.AST,
    *,
    aliases: set[str],
    dataframe_functions: set[str],
) -> bool:
    if isinstance(node, ast.Name):
        return node.id in aliases
    if isinstance(node, ast.IfExp):
        return _expression_is_dataframe(
            node.body,
            aliases=aliases,
            dataframe_functions=dataframe_functions,
        ) and _expression_is_dataframe(
            node.orelse,
            aliases=aliases,
            dataframe_functions=dataframe_functions,
        )
    if not isinstance(node, ast.Call):
        return False
    if isinstance(node.func, ast.Name) and node.func.id in dataframe_functions:
        return True
    if _attribute_path(node.func) in {"DataFrame", "pd.DataFrame", "pandas.DataFrame"}:
        return True
    if not isinstance(node.func, ast.Attribute):
        return False
    if node.func.attr not in DATAFRAME_PRESERVING_METHODS or _call_uses_inplace(node):
        return False
    return _expression_is_dataframe(
        node.func.value,
        aliases=aliases,
        dataframe_functions=dataframe_functions,
    )


def _function_dataframe_aliases(
    func: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    nodes: list[ast.AST],
    dataframe_functions: set[str],
) -> set[str]:
    aliases = {
        parameter.arg
        for parameter in _function_parameter_names(func)
        if parameter.arg == "df" or _annotation_is_dataframe(parameter.annotation)
    }
    bindings: list[tuple[str, ast.AST]] = []
    for node in nodes:
        if isinstance(node, ast.Assign):
            bindings.extend(
                (target.id, node.value)
                for target in node.targets
                if isinstance(target, ast.Name)
            )
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.value is not None:
                bindings.append((node.target.id, node.value))

    changed = True
    while changed:
        changed = False
        for name, value in bindings:
            if name in aliases or not _expression_is_dataframe(
                value,
                aliases=aliases,
                dataframe_functions=dataframe_functions,
            ):
                continue
            aliases.add(name)
            changed = True
    return aliases


def _is_df_column_target(node: ast.AST, *, aliases: set[str]) -> str | None:
    if not isinstance(node, ast.Subscript):
        return None
    if not isinstance(node.value, ast.Name) or node.value.id not in aliases:
        return None
    col = _subscript_column_name(node)
    if col in STANDARD_SIGNAL_COLUMNS or col in STANDARD_SIGNAL_CONSTANTS:
        return None
    return col


def _dataframe_function_scopes(
    tree: ast.AST,
) -> list[
    tuple[
        ast.FunctionDef | ast.AsyncFunctionDef,
        list[ast.AST],
        set[str],
    ]
]:
    dataframe_functions = {
        name
        for name, func in _module_function_defs(tree).items()
        if _annotation_is_dataframe(func.returns)
    }
    functions = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    scopes: list[
        tuple[
            ast.FunctionDef | ast.AsyncFunctionDef,
            list[ast.AST],
            set[str],
        ]
    ] = []
    for func in functions:
        nodes = _function_body_nodes(func)
        aliases = _function_dataframe_aliases(
            func,
            nodes=nodes,
            dataframe_functions=dataframe_functions,
        )
        scopes.append((func, nodes, aliases))
    return scopes


def _assigned_df_columns(tree: ast.AST) -> set[str]:
    cols: set[str] = set()
    for _, nodes, aliases in _dataframe_function_scopes(tree):
        for node in nodes:
            targets: list[ast.AST] = []
            if isinstance(node, ast.Assign):
                targets = list(node.targets)
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
            elif isinstance(node, ast.AugAssign):
                targets = [node.target]
            for target in targets:
                for child in ast.walk(target):
                    col = _is_df_column_target(child, aliases=aliases)
                    if col:
                        cols.add(col)
    return cols


def _rolling_window_from_call(node: ast.Call) -> int | None:
    if _call_name(node) != "rolling":
        return None
    if node.args:
        value = _literal_number(node.args[0])
        if value is not None:
            return int(value)
    for keyword in node.keywords:
        if keyword.arg == "window":
            value = _literal_number(keyword.value)
            if value is not None:
                return int(value)
    return None


def _condition_complexity(node: ast.AST) -> int:
    if isinstance(node, ast.BoolOp):
        return sum(_condition_complexity(value) for value in node.values)
    if isinstance(node, ast.UnaryOp):
        return _condition_complexity(node.operand)
    if isinstance(node, ast.BinOp):
        return _condition_complexity(node.left) + _condition_complexity(node.right)
    if isinstance(node, ast.Compare):
        return max(1, len(node.ops))
    if isinstance(node, ast.Call):
        return 1
    if isinstance(node, ast.Name):
        return 1
    if isinstance(node, ast.Subscript):
        return 1
    return sum(_condition_complexity(child) for child in ast.iter_child_nodes(node))


def _assigned_condition_complexity(tree: ast.AST) -> int:
    total = 0
    for node in ast.walk(tree):
        target_names: set[str] = set()
        value: ast.AST | None = None
        if isinstance(node, ast.Assign):
            value = node.value
            for target in node.targets:
                if isinstance(target, ast.Name):
                    target_names.add(target.id)
        elif isinstance(node, ast.AnnAssign):
            value = node.value
            if isinstance(node.target, ast.Name):
                target_names.add(node.target.id)
        if value is None or not ({"buy_cond", "sell_cond"} & target_names):
            continue
        total += _condition_complexity(value)
    return total


def _sort_spec_columns(raw_sort_spec: Any) -> set[str]:
    tokens: list[Any] = []
    if isinstance(raw_sort_spec, str):
        tokens.extend(part.strip() for part in raw_sort_spec.split(",") if part.strip())
    elif isinstance(raw_sort_spec, (list, tuple)):
        tokens.extend(raw_sort_spec)

    cols: set[str] = set()
    for token in tokens:
        col = ""
        if isinstance(token, str):
            col = token.strip()
            while col.startswith(("+", "-")):
                col = col[1:].strip()
        elif isinstance(token, (list, tuple)) and token:
            col = str(token[0]).strip()
        if col:
            cols.add(col)
    return cols


def _declared_market_feature_columns(meta: dict[str, Any]) -> set[str]:
    cols: set[str] = set()
    rank_specs = meta.get("market_rank_specs", []) or []
    if isinstance(rank_specs, dict):
        rank_specs = [rank_specs]
    if isinstance(rank_specs, (list, tuple)):
        for item in rank_specs:
            if not isinstance(item, dict):
                continue
            for key in ("feature_col", "rank_col", "pct_col", "count_col"):
                raw = item.get(key)
                if raw is not None and str(raw).strip():
                    cols.add(str(raw).strip())

    aggregate_specs = meta.get("market_aggregate_specs", []) or []
    if isinstance(aggregate_specs, dict):
        aggregate_specs = [aggregate_specs]
    if isinstance(aggregate_specs, (list, tuple)):
        for item in aggregate_specs:
            if not isinstance(item, dict):
                continue
            for key in ("source_col", "output_col"):
                raw = item.get(key)
                if raw is not None and str(raw).strip():
                    cols.add(str(raw).strip())

    raw_passthrough = meta.get("market_feature_passthrough_cols", []) or []
    if isinstance(raw_passthrough, str):
        cols.update(part.strip() for part in raw_passthrough.split(",") if part.strip())
    elif isinstance(raw_passthrough, (list, tuple)):
        cols.update(str(col).strip() for col in raw_passthrough if col is not None and str(col).strip())
    return cols


def _referenced_df_columns(tree: ast.AST) -> set[str]:
    cols: set[str] = set()
    for _, nodes, aliases in _dataframe_function_scopes(tree):
        for node in nodes:
            if not isinstance(node, ast.Subscript):
                continue
            if not isinstance(node.value, ast.Name) or node.value.id not in aliases:
                continue
            col = _subscript_column_name(node)
            if col:
                cols.add(col)
    return cols


def _is_rank_injection_like_column(col: str) -> bool:
    normalized = str(col or "").strip()
    return (
        normalized in {"market_rank", "market_pct_rank", "market_rank_count"}
        or normalized.endswith("_rank")
        or normalized.endswith("_pct_rank")
        or normalized.endswith("_rank_count")
    )


def _board_codes_configured(raw_board_codes: Any) -> bool:
    if isinstance(raw_board_codes, str):
        return any(part.strip() for part in raw_board_codes.split(","))
    if isinstance(raw_board_codes, (list, tuple, set)):
        return any(str(item).strip() for item in raw_board_codes if item is not None)
    return bool(raw_board_codes)


def _find_strategy_meta_contract_issues(tree: ast.AST, *, path: str) -> list[dict[str, str]]:
    meta = _literal_dict_by_name(tree, "STRATEGY_META")
    if not meta:
        return []

    issues: list[dict[str, str]] = []

    use_market_features = _strategy_meta_flag(meta, "use_market_features")
    rank_specs = meta.get("market_rank_specs", []) or []
    if isinstance(rank_specs, dict):
        rank_specs = [rank_specs]
    aggregate_specs = meta.get("market_aggregate_specs", []) or []
    if isinstance(aggregate_specs, dict):
        aggregate_specs = [aggregate_specs]

    if use_market_features is True and not rank_specs and not aggregate_specs:
        issues.append(
            {
                "severity": "error",
                "code": "market_features_missing_rank_specs",
                "message": (
                    f"{path}: use_market_features=True requires non-empty "
                    "STRATEGY_META['market_rank_specs'] or STRATEGY_META['market_aggregate_specs']"
                ),
            }
        )

    if isinstance(rank_specs, (list, tuple)):
        for item in rank_specs:
            if not isinstance(item, dict):
                continue
            feature_col = str(item.get("feature_col", "")).strip()
            if feature_col == "score":
                issues.append(
                    {
                        "severity": "warning",
                        "code": "market_rank_feature_col_uses_final_score",
                        "message": (
                            f"{path}: market_rank_specs[].feature_col uses 'score'; "
                            "prefer an mf_* source column to avoid mixing market rank sources with final TopN score"
                        ),
                    }
                )

    use_board_timing = _strategy_meta_flag(meta, "use_board_timing")
    require_board_member = _strategy_meta_flag(meta, "require_board_member")
    if (
        use_board_timing is True
        and require_board_member is False
        and not _board_codes_configured(meta.get("board_index_codes", meta.get("board_index_code", [])))
    ):
        issues.append(
            {
                "severity": "error",
                "code": "board_timing_requires_explicit_board_codes",
                "message": (
                    f"{path}: use_board_timing=True with require_board_member=False "
                    "requires explicit STRATEGY_META['board_index_codes']"
                ),
            }
        )

    sort_cols = _sort_spec_columns(meta.get("sort_spec"))
    assigned_cols = _assigned_df_columns(tree)
    declared_market_cols = (
        _declared_market_feature_columns(meta)
        if use_market_features is True
        else set()
    )
    referenced_rank_like = sorted(
        col
        for col in (_referenced_df_columns(tree) | sort_cols)
        if _is_rank_injection_like_column(col) and col not in assigned_cols
    )
    if use_market_features is False and referenced_rank_like:
        issues.append(
            {
                "severity": "error",
                "code": "market_rank_column_without_market_features",
                "message": (
                    f"{path}: rank injection column(s) referenced while use_market_features=False: "
                    f"{referenced_rank_like}"
                ),
            }
        )

    if sort_cols:
        available = assigned_cols | declared_market_cols | COMMON_INPUT_COLUMNS
        missing = sorted(sort_cols - available, key=str.casefold)
        if missing:
            issues.append(
                {
                    "severity": "warning",
                    "code": "sort_spec_column_not_statically_produced",
                    "message": f"{path}: sort_spec column(s) not statically produced or declared: {missing}",
                }
            )

    return issues


def _find_threshold_score_comparisons(tree: ast.AST, *, path: str) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    threshold_names = {"buy_threshold", "sell_threshold"}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        nodes = [node.left, *node.comparators]
        has_score = any(
            isinstance(item, ast.Subscript)
            and isinstance(item.value, ast.Name)
            and item.value.id == "df"
            and _subscript_column_name(item) == "score"
            for item in nodes
        )
        has_threshold = any(isinstance(item, ast.Name) and item.id in threshold_names for item in nodes)
        if has_score and has_threshold:
            issues.append(
                {
                    "severity": "warning",
                    "code": "threshold_compares_final_score",
                    "message": (
                        f"{path}:{getattr(node, 'lineno', '?')} compares buy/sell threshold directly with df['score']; "
                        "thresholds should normally use a declared-scale signal such as signal_strength"
                    ),
                }
            )
    return issues


def _find_complexity_budget_warnings(tree: ast.AST, *, path: str) -> list[dict[str, str]]:
    limits = _literal_dict_by_name(tree, "STRATEGY_LIMITS")
    if not limits:
        return []

    issues: list[dict[str, str]] = []
    rolling_windows: list[int] = []
    rolling_call_count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _call_name(node) == "rolling":
            rolling_call_count += 1
            window = _rolling_window_from_call(node)
            if window is not None:
                rolling_windows.append(window)

    max_rolling_window = _int_limit(limits, "max_rolling_window")
    if max_rolling_window is not None and rolling_windows:
        observed = max(rolling_windows)
        if observed > max_rolling_window:
            issues.append(
                {
                    "severity": "warning",
                    "code": "complexity_rolling_window_exceeds_limit",
                    "message": f"{path}: rolling window {observed} exceeds STRATEGY_LIMITS.max_rolling_window={max_rolling_window}",
                }
            )

    max_rolling_calls = _int_limit(limits, "max_rolling_calls")
    if max_rolling_calls is not None and rolling_call_count > max_rolling_calls:
        issues.append(
            {
                "severity": "warning",
                "code": "complexity_rolling_calls_exceeds_limit",
                "message": f"{path}: rolling call count {rolling_call_count} exceeds STRATEGY_LIMITS.max_rolling_calls={max_rolling_calls}",
            }
        )

    max_indicators = _int_limit(limits, "max_indicators")
    assigned_cols = _assigned_df_columns(tree)
    if max_indicators is not None and len(assigned_cols) > max_indicators:
        issues.append(
            {
                "severity": "warning",
                "code": "complexity_indicator_count_exceeds_limit",
                "message": f"{path}: df column assignment count {len(assigned_cols)} exceeds STRATEGY_LIMITS.max_indicators={max_indicators}",
            }
        )

    max_conditions = _int_limit(limits, "max_conditions")
    condition_count = _assigned_condition_complexity(tree)
    if max_conditions is not None and condition_count > max_conditions:
        issues.append(
            {
                "severity": "warning",
                "code": "complexity_condition_count_exceeds_limit",
                "message": f"{path}: buy/sell condition complexity {condition_count} exceeds STRATEGY_LIMITS.max_conditions={max_conditions}",
            }
        )

    return issues


def _find_unfilled_condition_returns(func: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    source = ast.unparse(func) if hasattr(ast, "unparse") else ""
    warnings: list[str] = []
    for name in ("buy_cond", "sell_cond"):
        if name not in source:
            continue
        marker_1 = f"{name} = {name}.fillna(False)"
        marker_2 = f"{name}.fillna(False)"
        if marker_1 not in source and marker_2 not in source:
            warnings.append(name)
    return warnings


def _assigned_direction_literals(tree: ast.AST) -> set[str]:
    values: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign | ast.AnnAssign):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        target_text = " ".join(ast.dump(target) for target in targets)
        if "direction" not in target_text:
            continue
        value = node.value
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            values.add(value.value)
    return values


def _contains_trade_date_literal(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value.strip().casefold() == "trade_date"
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return any(_contains_trade_date_literal(item) for item in node.elts)
    return False


def _sorts_by_trade_date(node: ast.Call) -> bool:
    if _call_name(node) != "sort_values":
        return False
    by_node = node.args[0] if node.args else _keyword_value(node, "by")
    return by_node is not None and _contains_trade_date_literal(by_node)


def _node_position(node: ast.AST) -> tuple[int, int]:
    return (int(getattr(node, "lineno", -1)), int(getattr(node, "col_offset", -1)))


def _has_sort_before_time_series_calls(
    func: ast.FunctionDef | ast.AsyncFunctionDef,
) -> bool:
    calls = [node for node in _function_body_nodes(func) if isinstance(node, ast.Call)]
    time_series_calls = [
        node
        for node in calls
        if _call_name(node) in {"pct_change", "rolling", "shift"}
    ]
    if not time_series_calls:
        return True
    sort_positions = [_node_position(node) for node in calls if _sorts_by_trade_date(node)]
    return all(
        any(sort_position < _node_position(call) for sort_position in sort_positions)
        for call in time_series_calls
    )


def _has_input_copy(func: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    source = ast.unparse(func) if hasattr(ast, "unparse") else ""
    return ".copy(" in source


def _delegates_to_verified_template_runtime(
    tree: ast.AST,
    func: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    hook_name: str,
    path: str,
) -> bool:
    if (
        hook_name not in PANEL_HOOKS
        or not isinstance(func, ast.FunctionDef)
        or func.decorator_list
    ):
        return False
    args = func.args
    if (
        args.posonlyargs
        or len(args.args) != 1
        or args.vararg is not None
        or args.kwonlyargs
        or args.kwarg is not None
        or args.defaults
        or args.kw_defaults
    ):
        return False
    if _template_runtime_contract_issues(
        tree,
        module_functions=_module_function_defs(tree),
        path=path,
    ):
        return False
    if len(func.body) != 1 or not isinstance(func.body[0], ast.Return):
        return False

    call = func.body[0].value
    parameter_name = args.args[0].arg
    return bool(
        isinstance(call, ast.Call)
        and _attribute_path(call.func) == f"_RUNTIME.{hook_name}"
        and len(call.args) == 1
        and isinstance(call.args[0], ast.Name)
        and call.args[0].id == parameter_name
        and not call.keywords
    )


def check_strategy_source(
    source: str,
    *,
    path: str = "<source>",
    allow_get_config: bool = False,
    expected_editables: tuple[str, ...] = (),
    strict_authoring: bool = False,
) -> dict[str, Any]:
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as exc:
        return {
            "ok": False,
            "path": path,
            "issues": [{"severity": "error", "code": "syntax_error", "message": str(exc)}],
        }

    funcs = _function_defs(tree)
    meta_status, meta = _literal_dict_status(tree, "STRATEGY_META")
    execution_mode = "panel"
    if meta_status == "ok":
        execution_mode = str(meta.get("execution_mode", "panel") or "panel").strip().casefold()
    required_functions = EXECUTION_HOOKS.get(execution_mode, ())
    issues: list[dict[str, str]] = []
    if expected_editables:
        observed = _editable_ids(source)
        expected = list(expected_editables)
        if observed != expected:
            issues.append(
                {
                    "severity": "error",
                    "code": "editable_layout_mismatch",
                    "message": f"{path}: editable layout {observed} does not match expected {expected}",
                }
            )

    missing_functions = [name for name in required_functions if name not in funcs]
    if missing_functions:
        issues.append(
            {
                "severity": "error",
                "code": "missing_function",
                "message": (
                    f"missing required {execution_mode} hook(s): "
                    f"{missing_functions}"
                ),
            }
        )

    for node in ast.walk(tree):
        if allow_get_config:
            break
        if isinstance(node, ast.Call) and _call_name(node) in FORBIDDEN_CALLS:
            issues.append(
                {
                    "severity": "error",
                    "code": "forbidden_global_config",
                    "message": f"{path}:{getattr(node, 'lineno', '?')} calls {_call_name(node)}()",
                }
            )

    issues.extend(
        _find_future_data_calls(
            tree,
            path=path,
            strict_authoring=strict_authoring,
        )
    )
    issues.extend(
        _find_standard_signal_writes(
            tree,
            path=path,
            strict_authoring=strict_authoring,
        )
    )
    issues.extend(_find_removed_meta_keys(tree, path=path))
    issues.extend(_find_strategy_meta_contract_issues(tree, path=path))
    issues.extend(_find_threshold_score_comparisons(tree, path=path))
    issues.extend(_find_complexity_budget_warnings(tree, path=path))
    if strict_authoring:
        issues.extend(
            _find_strict_authoring_issues(
                tree,
                source=source,
                path=path,
            )
        )

    hook_functions: list[
        tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]
    ] = []
    seen_hook_nodes: set[int] = set()
    hook_names = tuple(dict.fromkeys((*required_functions, *PANEL_HOOKS)))
    for name in hook_names:
        func = funcs.get(name)
        if func is None:
            continue
        hook_functions.append((name, func))
        seen_hook_nodes.add(id(func))
    for name, func in hook_functions:
        if name not in PANEL_HOOKS and not _has_sort_before_time_series_calls(func):
            issues.append(
                {
                    "severity": "error",
                    "code": "rolling_without_trade_date_sort",
                    "message": (
                        f"{name}() uses rolling/shift/pct_change before a visible "
                        "trade_date sort_values"
                    ),
                }
            )
        if (
            name in required_functions
            and not _has_input_copy(func)
            and not _delegates_to_verified_template_runtime(
                tree,
                func,
                hook_name=name,
                path=path,
            )
        ):
            issues.append(
                {
                    "severity": "warning",
                    "code": "signal_hook_without_copy",
                    "message": f"{name}() should copy the input frame before assigning columns",
                }
            )
        if name in required_functions:
            for cond_name in _find_unfilled_condition_returns(func):
                issues.append(
                    {
                        "severity": "warning",
                        "code": "condition_without_fillna_false",
                        "message": f"{name}() defines {cond_name} without visible fillna(False)",
                    }
                )

    invalid_directions = sorted(_assigned_direction_literals(tree) - ALLOWED_DIRECTIONS, key=str.casefold)
    if invalid_directions:
        issues.append(
            {
                "severity": "error",
                "code": "invalid_direction_literal",
                "message": f"invalid direction literal(s): {invalid_directions}",
            }
        )

    return {
        "ok": not any(issue["severity"] == "error" for issue in issues),
        "path": path,
        "functions": sorted(funcs, key=str.casefold),
        "has_panel_features": "build_panel_features" in funcs,
        "has_panel_signals": "build_panel_signals" in funcs,
        "issues": issues,
    }


def check_strategy_files(
    paths: Iterable[Path],
    *,
    allow_get_config: bool = False,
    expected_editables: tuple[str, ...] = (),
    strict_authoring: bool = False,
) -> dict[str, Any]:
    reports = [
        check_strategy_source(
            _read_source(path),
            path=str(path),
            allow_get_config=allow_get_config,
            expected_editables=expected_editables,
            strict_authoring=strict_authoring,
        )
        for path in paths
    ]
    return {
        "ok": all(report["ok"] for report in reports),
        "strategy_count": len(reports),
        "reports": reports,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run static quality checks for generated strategy modules.")
    parser.add_argument("paths", nargs="+", help="Strategy .py files to check.")
    parser.add_argument(
        "--allow-get-config",
        action="store_true",
        help="Allow legacy strategies that read config directly; intended only for migration audits.",
    )
    parser.add_argument(
        "--expected-editables",
        default="",
        help=(
            "Comma-separated editable id layout to require, "
            "e.g. feature_engine,market_feature_sources,entry_exit_rules,priority_score,index_timing,board_timing."
        ),
    )
    parser.add_argument(
        "--strict-authoring",
        action="store_true",
        help="Enable hard candidate-authoring checks while preserving legacy defaults.",
    )
    parser.add_argument("--json-out", default="", help="Optional output JSON path.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    payload = check_strategy_files(
        (Path(path) for path in args.paths),
        allow_get_config=bool(args.allow_get_config),
        expected_editables=tuple(
            item.strip()
            for item in str(args.expected_editables or "").split(",")
            if item.strip()
        ),
        strict_authoring=bool(args.strict_authoring),
    )
    if str(args.json_out or "").strip():
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": payload["ok"], "strategy_count": payload["strategy_count"]}, ensure_ascii=True, sort_keys=True))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
