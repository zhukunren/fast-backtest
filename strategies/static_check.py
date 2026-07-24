"""Static guardrails for template-generated strategy modules."""
from __future__ import annotations

import argparse
import ast
import json
import re
from pathlib import Path
from typing import Any, Iterable


REQUIRED_FUNCTIONS = ("trade_function",)
OPTIONAL_PANEL_HOOKS = ("build_panel_features", "build_panel_signals")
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
EDITABLE_OPEN_RE = re.compile(r"<editable\s+id=[\"']([^\"']+)[\"']")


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


def _target_signal_columns(target: ast.AST) -> set[str]:
    columns: set[str] = set()
    nodes = [target]
    if isinstance(target, (ast.Tuple, ast.List)):
        nodes.extend(target.elts)
    for node in ast.walk(target):
        if isinstance(node, ast.Subscript):
            col = _subscript_column_name(node)
            if col in STANDARD_SIGNAL_COLUMNS or col in STANDARD_SIGNAL_CONSTANTS:
                columns.add(str(col))
    return columns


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


def _find_future_data_calls(tree: ast.AST, *, path: str) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    scopes = _function_scope_by_node(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        legacy_writer = scopes.get(node, "") in LEGACY_SIGNAL_WRITER_FUNCTIONS
        severity = "warning" if legacy_writer else "error"
        name = _call_name(node)
        if name == "shift" and node.args:
            period_node = node.args[0]
            for keyword in node.keywords:
                if keyword.arg == "periods":
                    period_node = keyword.value
                    break
            value = _literal_number(period_node)
            if value is not None and value < 0:
                issues.append(
                    {
                        "severity": severity,
                        "code": "future_data_shift",
                        "message": f"{path}:{getattr(node, 'lineno', '?')} uses shift({value})",
                    }
                )
        elif name == "shift":
            for keyword in node.keywords:
                if keyword.arg != "periods":
                    continue
                value = _literal_number(keyword.value)
                if value is not None and value < 0:
                    issues.append(
                        {
                            "severity": severity,
                            "code": "future_data_shift",
                            "message": f"{path}:{getattr(node, 'lineno', '?')} uses shift({value})",
                        }
                    )
        if name == "pct_change":
            pct_period_node: ast.expr | None = node.args[0] if node.args else None
            for keyword in node.keywords:
                if keyword.arg == "periods":
                    pct_period_node = keyword.value
                    break
            if pct_period_node is None:
                continue
            value = _literal_number(pct_period_node)
            if value is not None and value < 0:
                issues.append(
                    {
                        "severity": severity,
                        "code": "future_data_pct_change",
                        "message": f"{path}:{getattr(node, 'lineno', '?')} uses pct_change({value})",
                    }
                )
        if name == "rolling":
            for keyword in node.keywords:
                if keyword.arg == "center" and isinstance(keyword.value, ast.Constant) and keyword.value.value is True:
                    issues.append(
                        {
                            "severity": severity,
                            "code": "future_data_centered_rolling",
                            "message": f"{path}:{getattr(node, 'lineno', '?')} uses rolling(center=True)",
                        }
                    )
    return issues


def _find_standard_signal_writes(tree: ast.AST, *, path: str) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    scopes = _function_scope_by_node(tree)
    for node in ast.walk(tree):
        targets: list[ast.AST] = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        elif isinstance(node, ast.AugAssign):
            targets = [node.target]
        if not targets:
            continue
        func_name = scopes.get(node, "")
        legacy_writer = func_name in LEGACY_SIGNAL_WRITER_FUNCTIONS
        columns: set[str] = set()
        for target in targets:
            columns.update(_target_signal_columns(target))
        if columns:
            issues.append(
                {
                    "severity": "warning" if legacy_writer else "error",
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


def _int_limit(limits: dict[str, Any], key: str) -> int | None:
    raw = limits.get(key)
    if raw is None:
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _is_df_column_target(node: ast.AST) -> str | None:
    if not isinstance(node, ast.Subscript):
        return None
    if not isinstance(node.value, ast.Name) or node.value.id != "df":
        return None
    col = _subscript_column_name(node)
    if col in STANDARD_SIGNAL_COLUMNS or col in STANDARD_SIGNAL_CONSTANTS:
        return None
    return col


def _assigned_df_columns(tree: ast.AST) -> set[str]:
    cols: set[str] = set()
    for node in ast.walk(tree):
        targets: list[ast.AST] = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        elif isinstance(node, ast.AugAssign):
            targets = [node.target]
        for target in targets:
            for child in ast.walk(target):
                col = _is_df_column_target(child)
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
    for node in ast.walk(tree):
        if not isinstance(node, ast.Subscript):
            continue
        if not isinstance(node.value, ast.Name) or node.value.id != "df":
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

    use_market_features = bool(meta.get("use_market_features", False))
    rank_specs = meta.get("market_rank_specs", []) or []
    if isinstance(rank_specs, dict):
        rank_specs = [rank_specs]
    aggregate_specs = meta.get("market_aggregate_specs", []) or []
    if isinstance(aggregate_specs, dict):
        aggregate_specs = [aggregate_specs]

    if use_market_features and not rank_specs and not aggregate_specs:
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

    if (
        bool(meta.get("use_board_timing", False))
        and not bool(meta.get("require_board_member", False))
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
    declared_market_cols = _declared_market_feature_columns(meta) if use_market_features else set()
    referenced_rank_like = sorted(
        col
        for col in (_referenced_df_columns(tree) | sort_cols)
        if _is_rank_injection_like_column(col) and col not in assigned_cols
    )
    if not use_market_features and referenced_rank_like:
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


def _has_sort_before_rolling(func: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    source = ast.unparse(func) if hasattr(ast, "unparse") else ""
    if "rolling(" not in source and ".rolling" not in source and ".shift(" not in source:
        return True
    return "sort_values" in source and "trade_date" in source


def _has_input_copy(func: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    source = ast.unparse(func) if hasattr(ast, "unparse") else ""
    return ".copy(" in source


def check_strategy_source(
    source: str,
    *,
    path: str = "<source>",
    allow_get_config: bool = False,
    expected_editables: tuple[str, ...] = (),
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

    if not any(name in funcs for name in REQUIRED_FUNCTIONS):
        issues.append(
            {
                "severity": "error",
                "code": "missing_function",
                "message": "missing trade_function()",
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

    issues.extend(_find_future_data_calls(tree, path=path))
    issues.extend(_find_standard_signal_writes(tree, path=path))
    issues.extend(_find_removed_meta_keys(tree, path=path))
    issues.extend(_find_strategy_meta_contract_issues(tree, path=path))
    issues.extend(_find_threshold_score_comparisons(tree, path=path))
    issues.extend(_find_complexity_budget_warnings(tree, path=path))

    for name in ("trade_function", *OPTIONAL_PANEL_HOOKS):
        func = funcs.get(name)
        if func is None:
            continue
        if not _has_sort_before_rolling(func):
            issues.append(
                {
                    "severity": "error",
                    "code": "rolling_without_trade_date_sort",
                    "message": f"{name}() uses rolling/shift without visible trade_date sort_values",
                }
            )
        if name == "trade_function" and not _has_input_copy(func):
            issues.append(
                {
                    "severity": "warning",
                    "code": "trade_function_without_copy",
                    "message": "trade_function() should copy the input frame before assigning columns",
                }
            )
        if name == "trade_function":
            for cond_name in _find_unfilled_condition_returns(func):
                issues.append(
                    {
                        "severity": "warning",
                        "code": "condition_without_fillna_false",
                        "message": f"trade_function() defines {cond_name} without visible fillna(False)",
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
) -> dict[str, Any]:
    reports = [
        check_strategy_source(
            _read_source(path),
            path=str(path),
            allow_get_config=allow_get_config,
            expected_editables=expected_editables,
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
    )
    if str(args.json_out or "").strip():
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": payload["ok"], "strategy_count": payload["strategy_count"]}, ensure_ascii=True, sort_keys=True))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
