"""REFERENCE_ONLY: typed structure search, not a preferred investment method."""

from strategies.api import stock_pct_change, stock_rolling

from strategy_lab.api import CompositionSignalStrategy, Operator


def mean(context, inputs, parameters):
    return stock_rolling(inputs[0], context.stock_ids, parameters["window"])


def returns(context, inputs, parameters):
    return stock_pct_change(inputs[0], context.stock_ids, parameters["periods"])


OPERATORS = {
    "mean": Operator(("number",), "number", mean, parameter_names=("window",), scope="stock"),
    "returns": Operator(("number",), "number", returns, parameter_names=("periods",), scope="stock"),
}

BATCH_SPEC = {
    "schema_version": 2,
    "name": "composition_reference",
    "description": "Explicit reference grammar; freely replace operators, expressions and search productions.",
    "capabilities": ["panel_features", "panel_signals", "time_series_rules", "typed_parameters"],
    "parameter_grid": {"window": [10, 20, 40], "periods": [5, 10, 20], "threshold": [0.0, 0.05, 0.1]},
    "search": {
        "buy": {"ref": "entry"},
        "sell": {"ref": "condition"},
        "score": {"ref": "feature"},
        "rules": {
            "price": [{"field": "close"}, {"field": "open"}, {"field": "high"}, {"field": "low"}],
            "feature": [
                {"ref": "price"},
                {"op": "mean", "args": [{"ref": "price"}], "params": {"window": {"param": "window"}}},
                {"op": "returns", "args": [{"ref": "price"}], "params": {"periods": {"param": "periods"}}},
                {
                    "op": "divide",
                    "args": [
                        {"ref": "price"},
                        {"op": "mean", "args": [{"ref": "price"}], "params": {"window": {"param": "window"}}},
                    ],
                },
            ],
            "condition": [
                {"op": "greater", "args": [{"ref": "feature"}, {"param": "threshold"}]},
                {"op": "less", "args": [{"ref": "feature"}, {"param": "threshold"}]},
                {"op": "greater", "args": [{"ref": "feature"}, {"ref": "feature"}]},
            ],
            "entry": [
                {"ref": "condition"},
                {"op": "all", "args": [{"ref": "condition"}, {"ref": "condition"}]},
                {"op": "any", "args": [{"ref": "condition"}, {"ref": "condition"}]},
            ],
        },
    },
}


class Strategy(CompositionSignalStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "feature_scope": "stock",
        "name": "composition_reference",
        "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
        "sort_spec": ["-composition_score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "strategy_parameter_specs": {
            "window": {"type": "int", "default": 20, "min": 2, "max": 250},
            "periods": {"type": "int", "default": 10, "min": 1, "max": 250},
            "threshold": {"type": "float", "default": 0.05, "min": -1.0, "max": 2.0},
        },
    }
