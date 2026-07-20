from __future__ import annotations

import json

from tools.paper_natural_corpus_audit import (
    AUDIT_PROTOCOL_PATH,
    _evaluator_identity,
    _runtime_environment_identity,
    inspect_v1_interface,
    repository_strategy_paths,
)


def test_interface_inspection_accepts_canonical_v1_binding() -> None:
    source = '''
from strategies.factory import create_strategy_class

STRATEGY_META = {"sort_spec": ["-score"]}

def trade_function(df):
    return df

Strategy = create_strategy_class(trade_function=trade_function, strategy_meta=STRATEGY_META)
'''
    result = inspect_v1_interface(source)

    assert result["syntax_ok"] is True
    assert result["v1_strategy_binding_present"] is True
    assert result["sort_spec_shape_valid"] is True
    assert result["unresolved_import_modules"] == []
    assert result["interface_binding_gate"] is True


def test_interface_inspection_rejects_observed_prompt_only_shape() -> None:
    source = '''
from strategy_helpers import finalize_signals, preprocess_ohlcv

STRATEGY_META = {"sort_spec": {"column": "score", "ascending": False}}

def trade_function(df):
    return finalize_signals(preprocess_ohlcv(df), False, False)
'''
    result = inspect_v1_interface(source)

    assert result["syntax_ok"] is True
    assert result["v1_strategy_binding_present"] is False
    assert result["sort_spec_shape_valid"] is False
    assert result["unresolved_import_modules"] == ["strategy_helpers"]
    assert result["interface_binding_gate"] is False


def test_interface_inspection_reads_class_level_strategy_meta() -> None:
    source = '''
from strategies.base import BaseStrategy

class Strategy(BaseStrategy):
    STRATEGY_META = {"sort_spec": ["-score"]}

    def trade_function(self, df):
        return df
'''
    result = inspect_v1_interface(source)

    assert result["v1_strategy_binding_present"] is True
    assert result["sort_spec_shape_valid"] is True
    assert result["unresolved_import_modules"] == []
    assert result["interface_binding_gate"] is True


def test_interface_inspection_reads_sort_spec_beside_dynamic_metadata() -> None:
    source = '''
from strategies.factory import create_strategy_class

PARAMS = {"portfolio_num_j": 2}
STRATEGY_META = {
    "sort_spec": ["-score"],
    "portfolio_num_j": max(2, PARAMS["portfolio_num_j"]),
    "runtime_parameters": dict(PARAMS),
}

def trade_function(df):
    return df

Strategy = create_strategy_class(trade_function=trade_function, strategy_meta=STRATEGY_META)
'''
    result = inspect_v1_interface(source)

    assert result["v1_strategy_binding_present"] is True
    assert result["sort_spec_shape_valid"] is True
    assert result["unresolved_import_modules"] == []
    assert result["interface_binding_gate"] is True


def test_repository_strategy_control_paths_are_sorted_and_exclude_helpers() -> None:
    paths = repository_strategy_paths()
    relative = [path.relative_to(path.parents[2]).as_posix() for path in paths]

    assert paths
    assert relative == sorted(relative, key=str.casefold)
    assert all(path.name not in {"__init__.py", "common.py"} for path in paths)
    assert all(not path.name.startswith("_") for path in paths)


def test_retrospective_audit_protocol_and_evaluator_identity_are_explicit() -> None:
    protocol = json.loads(AUDIT_PROTOCOL_PATH.read_text(encoding="utf-8"))
    identity = _evaluator_identity()
    paths = [row["path"] for row in identity["files"]]

    assert protocol["status"] == "post_hoc_specification"
    assert protocol["corpus"]["expected_source_count"] == 120
    assert AUDIT_PROTOCOL_PATH.relative_to(AUDIT_PROTOCOL_PATH.parents[2]).as_posix() in paths
    assert paths == sorted(paths, key=str.casefold)
    assert all(len(row["sha256"]) == 64 for row in identity["files"])


def test_runtime_environment_identity_has_no_absolute_executable_path() -> None:
    identity = _runtime_environment_identity()

    assert identity["python_version"]
    assert identity["python_implementation"]
    assert set(identity["dependencies"]) == {"numpy", "pandas"}
    assert "executable" not in identity
