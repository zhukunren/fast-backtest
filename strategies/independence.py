"""Public signal-logic identity helpers shared by strategy audits."""
from __future__ import annotations

import ast


STRATEGY_CLUSTER_SIMILARITY_LIMIT = 0.92
ALPHA_LOGIC_MARKERS = (
    "buy",
    "candidate",
    "entry",
    "priority",
    "rank",
    "score",
    "sell",
    "signal",
)
ALPHA_WRAPPER_NAMES = frozenset(
    {
        "build_board_time_ok",
        "build_board_timing_signal",
        "build_index_timing_signal",
        "build_time_ok",
        "compute_features",
        "compute_signals",
        "prepare_panel",
        "restore_panel_order",
    }
)


def _contains_alpha_marker(node: ast.AST) -> bool:
    for child in ast.walk(node):
        values: tuple[str, ...] = ()
        if isinstance(child, ast.Name):
            values = (child.id,)
        elif isinstance(child, ast.Attribute):
            values = (child.attr,)
        elif isinstance(child, ast.Constant) and isinstance(child.value, str):
            values = (child.value,)
        if any(
            marker in value.casefold()
            for value in values
            for marker in ALPHA_LOGIC_MARKERS
        ):
            return True
    return False


def normalized_signal_logic_tokens(tree: ast.AST) -> tuple[str, ...]:
    """Return deterministic AST tokens for strategy signal-logic comparison."""

    tokens: list[str] = []
    functions = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name not in ALPHA_WRAPPER_NAMES
        and _contains_alpha_marker(node)
    ]
    for function in sorted(functions, key=lambda node: int(node.lineno)):
        for node in ast.walk(function):
            tokens.append(type(node).__name__)
            if isinstance(node, ast.Attribute):
                tokens.append(f"attr:{node.attr.casefold()}")
            elif isinstance(node, ast.Constant):
                if isinstance(node.value, str):
                    tokens.append(f"str:{node.value.casefold()}")
                elif isinstance(node.value, bool) or node.value is None:
                    tokens.append(f"literal:{node.value!r}")
                elif isinstance(node.value, (int, float, complex)):
                    tokens.append("number")
            elif isinstance(node, ast.keyword):
                tokens.append(f"keyword:{str(node.arg).casefold()}")
    return tuple(tokens)


__all__ = [
    "STRATEGY_CLUSTER_SIMILARITY_LIMIT",
    "normalized_signal_logic_tokens",
]
