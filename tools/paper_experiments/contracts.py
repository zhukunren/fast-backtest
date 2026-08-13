from __future__ import annotations

from collections.abc import Callable, Mapping
from types import SimpleNamespace

import numpy as np
import pandas as pd

from backtest.panel_native import (
    ColumnStore,
    FeatureBatch,
    PanelView,
    PricePanel,
    SignalBatch,
    precheck_tradable_rows,
)
from core.exceptions import DataValidationError, StrategyError
from strategies.advanced import AdvancedStrategySpec
from strategies.authoring.behavioral import (
    BehavioralProbeInputs,
    probe_strategy_behavior,
)
from strategies.static_check import check_strategy_source
from trading.market_rules import register_st_codes

from .common import (
    PaperExperimentError,
    canonical_json_bytes,
    environment_identity,
    git_identity,
    load_protocol,
    sha256_bytes,
    wilson_interval,
    write_json,
)


CONTRACT_REPORT_SCHEMA_VERSION = 1


def _outcome(
    detected: bool,
    endpoint: str,
    evidence: Mapping[str, object] | None = None,
) -> dict[str, object]:
    return {
        "detected": bool(detected),
        "endpoint": str(endpoint),
        "evidence": dict(evidence or {}),
    }


def _source_frame() -> pd.DataFrame:
    dates = pd.bdate_range("2024-01-02", periods=16)
    close = np.linspace(10.0, 11.5, len(dates))
    return pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": "600000.SH",
            "open": close - 0.02,
            "high": close + 0.05,
            "low": close - 0.05,
            "close": close,
            "volume": np.arange(len(dates), dtype=np.float64) + 1000.0,
        }
    )


def _static_source(*, score_expression: str, mutation: str = "") -> str:
    mutation_line = f"        {mutation}\n" if mutation else ""
    return (
        "from strategies.api import BaseStrategy, finalize_signals\n\n"
        "STRATEGY_META = {\n"
        "    'strategy_contract_version': '2.0',\n"
        "    'execution_mode': 'single',\n"
        "    'sort_spec': ['-score'],\n"
        "    'portfolio_num_j': 1,\n"
        "    'portfolio_num_i': 1,\n"
        "}\n\n"
        "class Strategy(BaseStrategy):\n"
        "    STRATEGY_META = STRATEGY_META\n\n"
        "    def build_single_signals(self, df):\n"
        "        out = df.sort_values('trade_date', kind='mergesort').copy()\n"
        f"        out['score'] = ({score_expression}).fillna(0.0)\n"
        "        buy_cond = out['score'].gt(0.0).fillna(False)\n"
        "        sell_cond = out['score'].lt(0.0).fillna(False)\n"
        f"{mutation_line}"
        "        return finalize_signals(out, buy_cond, sell_cond)\n"
    )


def _run_source_once(source: str) -> dict[str, object]:
    namespace: dict[str, object] = {}
    try:
        exec(compile(source, "<paper-contract-case>", "exec"), namespace)
        strategy_type = namespace["Strategy"]
        strategy = strategy_type()  # type: ignore[operator]
        result = strategy.build_single_signals(_source_frame())
        if not isinstance(result, pd.DataFrame) or len(result) != len(_source_frame()):
            raise TypeError("strategy execution returned an invalid frame")
    except Exception as exc:
        return _outcome(
            True,
            "python_compile_and_one_execution",
            {"error_type": type(exc).__name__, "message": str(exc)},
        )
    return _outcome(False, "python_compile_and_one_execution", {"executed": True})


def _static_treatment(source: str, target_codes: set[str]) -> dict[str, object]:
    report = check_strategy_source(source, path="<paper-contract-case>")
    observed_codes = sorted(
        {
            str(issue.get("code"))
            for issue in report["issues"]
            if isinstance(issue, Mapping) and issue.get("code")
        },
        key=str.casefold,
    )
    detected = bool(target_codes.intersection(observed_codes))
    return _outcome(
        detected,
        "strategy_static_check_issue_code",
        {"target_codes": sorted(target_codes), "observed_codes": observed_codes},
    )


def _future_data_case(is_fault: bool, index: int) -> tuple[dict[str, object], str, set[str]]:
    if is_fault:
        methods = ("shift", "pct_change", "diff")
        method = methods[index // 4]
        periods = (-1, -2, -3, -5)[index % 4]
        expression = f"out['close'].{method}(periods={periods})"
        code = f"future_data_{method}"
    else:
        expressions = (
            "out['close'].shift(1)",
            "out['close'].shift(periods=2)",
            "out['close'].pct_change(1)",
            "out['close'].pct_change(periods=2)",
            "out['close'].diff(1)",
            "out['close'].diff(periods=2)",
        )
        expression = expressions[index]
        code = ""
    source = _static_source(score_expression=expression)
    spec = {
        "expression": expression,
        "expected_code": code,
        "source_sha256": sha256_bytes(source.encode("utf-8")),
    }
    return spec, source, {code} if code else {
        "future_data_shift",
        "future_data_pct_change",
        "future_data_diff",
    }


def _centered_rolling_case(
    is_fault: bool,
    index: int,
) -> tuple[dict[str, object], str, set[str]]:
    window = index + 2
    if is_fault:
        expression = f"out['close'].rolling({window}, center=True).mean()"
    else:
        center = ", center=False" if index % 2 else ""
        expression = f"out['close'].rolling({window}{center}).mean()"
    source = _static_source(score_expression=expression)
    return (
        {
            "expression": expression,
            "expected_code": "future_data_centered_rolling" if is_fault else "",
            "source_sha256": sha256_bytes(source.encode("utf-8")),
        },
        source,
        {"future_data_centered_rolling"},
    )


def _signal_ownership_case(
    is_fault: bool,
    index: int,
) -> tuple[dict[str, object], str, set[str]]:
    framework_columns = (
        "direction",
        "buy_signal_raw",
        "sell_signal_raw",
        "buy_signal",
        "sell_signal",
        "next_up_limit_ok",
    )
    if is_fault:
        column = framework_columns[index // 2]
        value = "buy_cond" if index % 2 == 0 else "sell_cond"
    else:
        column = f"author_metric_{index + 1}"
        value = "buy_cond"
    mutation = f"out[{column!r}] = {value}"
    source = _static_source(
        score_expression="out['close'].pct_change(1)",
        mutation=mutation,
    )
    return (
        {
            "column": column,
            "mutation": mutation,
            "expected_code": "direct_standard_signal_write" if is_fault else "",
            "source_sha256": sha256_bytes(source.encode("utf-8")),
        },
        source,
        {"direct_standard_signal_write"},
    )


def _evaluate_static_family(
    family: str,
    is_fault: bool,
    index: int,
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    builders: dict[
        str,
        Callable[[bool, int], tuple[dict[str, object], str, set[str]]],
    ] = {
        "future_data_ast": _future_data_case,
        "centered_rolling_ast": _centered_rolling_case,
        "signal_ownership_ast": _signal_ownership_case,
    }
    spec, source, target_codes = builders[family](is_fault, index)
    return spec, _run_source_once(source), _static_treatment(source, target_codes)


def _behavior_panel_frame() -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for stock_index, stock_code in enumerate(("600000.SH", "600001.SH", "600002.SH")):
        for day_index, trade_date in enumerate(pd.bdate_range("2024-01-02", periods=8)):
            close = 10.0 + stock_index * 3.0 + day_index * 0.2
            rows.append(
                {
                    "stock_code": stock_code,
                    "trade_date": trade_date,
                    "open": close - 0.02,
                    "high": close + 0.05,
                    "low": close - 0.05,
                    "close": close,
                    "volume": 1000.0 + day_index,
                }
            )
    return pd.DataFrame(rows)


def _descriptor(strategy: object) -> SimpleNamespace:
    return SimpleNamespace(
        strategy=strategy,
        advanced=AdvancedStrategySpec(),
        spec=SimpleNamespace(use_market_features=False),
    )


class _PrefixStrategy:
    STRATEGY_META = {"execution_mode": "panel"}

    def __init__(self, *, fault: bool, variant: int) -> None:
        self.fault = fault
        self.variant = variant

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        close = np.asarray(panel.column("close"), dtype=np.float64)
        scale = float(self.variant + 1)
        if self.fault:
            score = np.full(panel.row_count, close[-1] * scale, dtype=np.float64)
        else:
            score = close * scale
        return FeatureBatch(columns={"score": score})

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return SignalBatch(
            buy_raw=np.zeros(panel.row_count, dtype=bool),
            sell_raw=np.zeros(panel.row_count, dtype=bool),
            columns={},
        )


class _OrderStrategy:
    STRATEGY_META = {"execution_mode": "single"}

    def __init__(self, *, fault: bool, variant: int) -> None:
        self.fault = fault
        self.variant = variant

    def build_single_signals(self, frame: pd.DataFrame) -> pd.DataFrame:
        out = frame.copy(deep=True)
        scale = float(self.variant + 1)
        if self.fault:
            out["score"] = np.arange(len(out), dtype=np.float64) * scale
        else:
            out["score"] = out["close"].to_numpy(dtype=np.float64) * scale
        return out


def _run_panel_strategy_once(strategy: _PrefixStrategy, frame: pd.DataFrame) -> None:
    panel = PricePanel.from_frame(frame)
    store = ColumnStore(panel)
    store.register_features(strategy.compute_features(PanelView(panel, store)))
    store.register_signals(strategy.compute_signals(PanelView(panel, store)))


def _evaluate_behavior_family(
    family: str,
    is_fault: bool,
    index: int,
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    frame = _behavior_panel_frame()
    if family == "prefix_causality":
        strategy: object = _PrefixStrategy(fault=is_fault, variant=index)
        try:
            _run_panel_strategy_once(strategy, frame)  # type: ignore[arg-type]
            baseline = _outcome(False, "one_successful_strategy_execution", {"executed": True})
        except Exception as exc:
            baseline = _outcome(
                True,
                "one_successful_strategy_execution",
                {"error_type": type(exc).__name__, "message": str(exc)},
            )
        target_code = "panel_signal_prefix_causality"
        inputs = BehavioralProbeInputs(
            single_stock_frame=frame.loc[frame["stock_code"].eq("600000.SH")].copy(),
            panel_frame=frame,
            prefix_rows=9,
        )
    else:
        strategy = _OrderStrategy(fault=is_fault, variant=index)
        single = frame.loc[frame["stock_code"].eq("600000.SH")].copy()
        try:
            strategy.build_single_signals(single)  # type: ignore[attr-defined]
            baseline = _outcome(False, "one_successful_strategy_execution", {"executed": True})
        except Exception as exc:
            baseline = _outcome(
                True,
                "one_successful_strategy_execution",
                {"error_type": type(exc).__name__, "message": str(exc)},
            )
        target_code = "single_signal_order_invariance"
        inputs = BehavioralProbeInputs(
            single_stock_frame=single,
            check_order_invariance=True,
            check_prefix_causality=True,
        )
    report = probe_strategy_behavior(_descriptor(strategy), inputs)
    checks = {check.code: check.to_dict() for check in report.checks}
    target = checks.get(target_code, {})
    treatment = _outcome(
        target.get("status") == "fail",
        target_code,
        {"target_check": target, "all_statuses": {key: value["status"] for key, value in checks.items()}},
    )
    return (
        {
            "variant": index + 1,
            "injection": (
                "future_suffix_dependency"
                if family == "prefix_causality" and is_fault
                else "causal_current_row"
                if family == "prefix_causality"
                else "row_position_dependency"
                if is_fault
                else "key_value_dependency"
            ),
        },
        baseline,
        treatment,
    )


def _panel_frame(stocks: int = 3, dates: int = 5) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    calendar = pd.bdate_range("2024-02-01", periods=dates)
    for stock_index in range(stocks):
        code = f"600{stock_index:03d}.SH"
        for day_index, trade_date in enumerate(calendar):
            close = 10.0 + stock_index + day_index * 0.1
            rows.append(
                {
                    "stock_code": code,
                    "trade_date": trade_date,
                    "open": close,
                    "high": close + 0.1,
                    "low": close - 0.1,
                    "close": close,
                    "volume": 1000.0 + day_index,
                }
            )
    return pd.DataFrame(rows)


def _mutate_panel_keys(frame: pd.DataFrame, index: int) -> tuple[pd.DataFrame, str]:
    out = frame.copy(deep=True)
    if index == 0:
        return out.drop(columns="stock_code"), "missing_stock_code"
    if index == 1:
        return out.drop(columns="trade_date"), "missing_trade_date"
    if index in {2, 3}:
        out.loc[index - 2, "stock_code"] = ""
        return out, "blank_stock_code"
    if index in {4, 5}:
        out.loc[index - 4, "trade_date"] = pd.NaT
        return out, "nat_trade_date"
    if index in {6, 7}:
        start = (index - 6) * 5
        out.loc[start + 1, "trade_date"] = out.loc[start, "trade_date"]
        return out, "duplicate_stock_date"
    if index in {8, 9}:
        start = (index - 7) * 5
        first = out.loc[start, "trade_date"]
        out.loc[start, "trade_date"] = out.loc[start + 1, "trade_date"]
        out.loc[start + 1, "trade_date"] = first
        return out, "descending_stock_dates"
    if index == 10:
        order = [*range(10, 15), *range(5, 10), *range(0, 5)]
        return out.iloc[order].reset_index(drop=True), "descending_stock_blocks"
    order = [*range(0, 3), *range(5, 10), *range(3, 5), *range(10, 15)]
    return out.iloc[order].reset_index(drop=True), "noncontiguous_stock_blocks"


def _evaluate_panel_keys(
    is_fault: bool,
    index: int,
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    frame = _panel_frame()
    mutation = "canonical_stock_major_keys"
    if is_fault:
        frame, mutation = _mutate_panel_keys(frame, index)
    baseline = _outcome(
        False,
        "dataframe_one_execution",
        {"rows": len(frame), "columns": sorted(map(str, frame.columns), key=str.casefold)},
    )
    try:
        panel = PricePanel.from_frame(frame)
    except DataValidationError as exc:
        treatment = _outcome(
            True,
            "price_panel_key_and_order_contract",
            {"error_type": type(exc).__name__, "message": str(exc)},
        )
    else:
        treatment = _outcome(
            False,
            "price_panel_key_and_order_contract",
            {"row_count": panel.row_count},
        )
    return {"mutation": mutation, "variant": index + 1}, baseline, treatment


def _alignment_payload(
    is_fault: bool,
    index: int,
    row_count: int,
) -> tuple[str, np.ndarray, str]:
    if not is_fault:
        if index < 3:
            return "feature", np.arange(row_count, dtype=np.float64) + index, "valid_feature"
        return "signal", np.zeros(row_count, dtype=bool), "valid_bool_signal"
    if index == 0:
        return "feature", np.arange(row_count - 1, dtype=np.float64), "short_feature"
    if index == 1:
        return "feature", np.arange(row_count + 1, dtype=np.float64), "long_feature"
    if index == 2:
        return "feature", np.zeros((row_count, 1), dtype=np.float64), "matrix_feature"
    if index == 3:
        return "signal", np.zeros(row_count - 1, dtype=bool), "short_signal"
    if index == 4:
        return "signal", np.zeros(row_count + 1, dtype=bool), "long_signal"
    if index == 5:
        return "signal", np.zeros((row_count, 1), dtype=bool), "matrix_signal"
    dtypes = (np.int8, np.float64, object, np.uint8, np.int64, str)
    return "signal", np.zeros(row_count, dtype=dtypes[index - 6]), "non_bool_signal"


def _evaluate_alignment(
    is_fault: bool,
    index: int,
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    panel = PricePanel.from_frame(_panel_frame())
    mode, values, mutation = _alignment_payload(is_fault, index, panel.row_count)
    np.asarray(values)
    baseline = _outcome(
        False,
        "numpy_array_one_execution",
        {"shape": list(values.shape), "dtype": str(values.dtype)},
    )
    store = ColumnStore(panel)
    try:
        if mode == "feature":
            store.register_features(FeatureBatch(columns={"factor": values}))
        else:
            store.register_signals(
                SignalBatch(
                    buy_raw=values,
                    sell_raw=np.zeros(panel.row_count, dtype=bool),
                    columns={},
                )
            )
    except (StrategyError, ValueError) as exc:
        treatment = _outcome(
            True,
            "column_alignment_and_signal_dtype_contract",
            {"error_type": type(exc).__name__, "message": str(exc)},
        )
    else:
        treatment = _outcome(False, "column_alignment_and_signal_dtype_contract")
    return {"mutation": mutation, "variant": index + 1}, baseline, treatment


def _evaluate_ownership(
    is_fault: bool,
    index: int,
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    panel = PricePanel.from_frame(_panel_frame())
    values = np.arange(panel.row_count, dtype=np.float64)
    protected = (
        "close",
        "open",
        "trade_date",
        "stock_code",
        "buy_signal_raw",
        "direction",
    )
    mutation = "independent_author_column"
    name = f"author_factor_{index + 1}"
    baseline_store: dict[str, np.ndarray] = {}
    store = ColumnStore(panel)
    try:
        if not is_fault:
            baseline_store[name] = values
            store.register(name, values.copy(), owner="compute_features")
        elif index < 6:
            name = protected[index]
            mutation = "framework_owned_name"
            baseline_store[name] = values
            store.register(name, values.copy(), owner="compute_features")
        elif index == 6:
            mutation = "duplicate_derived_name"
            baseline_store["factor"] = values
            baseline_store["factor"] = values + 1.0
            store.register("factor", values.copy(), owner="compute_features")
            store.register("factor", values + 1.0, owner="compute_signals")
        elif index in {7, 8}:
            mutation = "base_column_alias"
            alias = panel.columns["close"] if index == 7 else panel.columns["close"][::1]
            baseline_store["alias"] = alias
            store.register("alias", alias, owner="compute_features")
        elif index in {9, 10}:
            mutation = "derived_column_alias"
            existing = store.register("factor", values.copy(), owner="compute_features")
            alias = existing if index == 9 else existing[::1]
            baseline_store["factor"] = existing
            baseline_store["alias"] = alias
            store.register("alias", alias, owner="compute_signals")
        else:
            name = ""
            mutation = "blank_column_name"
            baseline_store[name] = values
            store.register(name, values.copy(), owner="compute_features")
    except StrategyError as exc:
        treatment = _outcome(
            True,
            "column_ownership_and_aliasing_contract",
            {"error_type": type(exc).__name__, "message": str(exc)},
        )
    else:
        treatment = _outcome(False, "column_ownership_and_aliasing_contract")
    baseline = _outcome(
        False,
        "python_mapping_one_execution",
        {"stored_names": sorted(baseline_store, key=str.casefold)},
    )
    return {"mutation": mutation, "column": name, "variant": index + 1}, baseline, treatment


def _tradability_frame(is_fault: bool, index: int) -> tuple[pd.DataFrame, str]:
    frame = pd.DataFrame(
        {
            "stock_code": ["600000.SH", "600000.SH"],
            "trade_date": pd.to_datetime(["2024-03-01", "2024-03-04"]),
            "open": [10.0, 10.1],
            "high": [10.2, 10.2],
            "low": [9.9, 10.0],
            "close": [10.0, 10.1],
            "volume": [1000.0, 1100.0],
        }
    )
    if not is_fault:
        adjustment = index * 0.005
        frame.loc[1, ["open", "close"]] = 10.05 + adjustment
        frame.loc[1, "high"] = 10.15 + adjustment
        frame.loc[1, "low"] = 9.95 + adjustment
        return frame, "tradable_next_bar"
    if index == 0:
        return frame.iloc[:1].copy(), "missing_next_bar"
    field_by_index = {1: "open", 2: "high", 3: "low", 4: "close"}
    if index in field_by_index:
        field = field_by_index[index]
        frame.loc[1, field] = np.nan
        return frame, f"nonfinite_next_{field}"
    if index == 5:
        frame.loc[1, "volume"] = 0.0
        return frame, "zero_next_volume"
    if index == 6:
        frame.loc[1, "volume"] = np.nan
        return frame, "nonfinite_next_volume"
    zero_fields = {7: "open", 8: "high", 9: "low", 10: "close"}
    if index in zero_fields:
        field = zero_fields[index]
        frame.loc[1, field] = 0.0
        return frame, f"zero_next_{field}"
    frame.loc[1, ["open", "high", "low", "close"]] = 11.0
    return frame, "limit_up_locked_next_bar"


def _evaluate_tradability(
    is_fault: bool,
    index: int,
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    frame, mutation = _tradability_frame(is_fault, index)
    current_close = float(frame.iloc[0]["close"])
    baseline = _outcome(
        not (np.isfinite(current_close) and current_close > 0),
        "current_bar_only_execution",
        {"current_close": current_close},
    )
    register_st_codes(set())
    panel = PricePanel.from_frame(frame)
    cfg = SimpleNamespace(
        run=SimpleNamespace(precheck_tradable_topn=True),
        trade_constraints=SimpleNamespace(
            require_next_bar=True,
            enable_no_trade_day=True,
            enable_limit=True,
            limit_up_pct=0.1,
            limit_down_pct=0.1,
        ),
    )
    kept, diagnostics = precheck_tradable_rows(
        panel.quote_store(),
        np.array([0], dtype=np.int64),
        cfg=cfg,
        execution_policy=SimpleNamespace(buy_timing="next_open"),
        end_eval=pd.Timestamp("2024-03-04"),
    )
    treatment = _outcome(
        len(kept) == 0,
        "tradability_and_next_bar_state_transition",
        {"kept_rows": kept.tolist(), "diagnostics": diagnostics},
    )
    return {"mutation": mutation, "variant": index + 1}, baseline, treatment


def evaluate_contract_sample(
    family: str,
    *,
    is_fault: bool,
    index: int,
) -> dict[str, object]:
    if family in {"future_data_ast", "centered_rolling_ast", "signal_ownership_ast"}:
        spec, baseline, treatment = _evaluate_static_family(family, is_fault, index)
    elif family in {"prefix_causality", "input_order_invariance"}:
        spec, baseline, treatment = _evaluate_behavior_family(family, is_fault, index)
    elif family == "price_panel_keys_and_order":
        spec, baseline, treatment = _evaluate_panel_keys(is_fault, index)
    elif family == "column_alignment_and_dtype":
        spec, baseline, treatment = _evaluate_alignment(is_fault, index)
    elif family == "column_ownership_and_aliasing":
        spec, baseline, treatment = _evaluate_ownership(is_fault, index)
    elif family == "tradability_and_next_bar":
        spec, baseline, treatment = _evaluate_tradability(is_fault, index)
    else:
        raise PaperExperimentError(f"unsupported contract family: {family}")
    label = "fault" if is_fault else "clean"
    sample_id = f"{family}_{label}_{index + 1:02d}"
    identity = sha256_bytes(
        canonical_json_bytes(
            {"family": family, "is_fault": is_fault, "index": index, "spec": spec}
        )
    )
    return {
        "sample_id": sample_id,
        "sample_sha256": identity,
        "family": family,
        "label": label,
        "expected_detected": bool(is_fault),
        "variant": spec,
        "baseline": baseline,
        "treatment": treatment,
        "completed": True,
    }


def _arm_summary(samples: list[dict[str, object]], arm: str) -> dict[str, object]:
    true_positive = false_positive = true_negative = false_negative = 0
    for sample in samples:
        expected = bool(sample["expected_detected"])
        detected = bool(sample[arm]["detected"])
        if expected and detected:
            true_positive += 1
        elif expected:
            false_negative += 1
        elif detected:
            false_positive += 1
        else:
            true_negative += 1
    fault_total = true_positive + false_negative
    clean_total = true_negative + false_positive
    sensitivity_interval = wilson_interval(true_positive, fault_total)
    specificity_interval = wilson_interval(true_negative, clean_total)
    return {
        "true_positive": true_positive,
        "false_positive": false_positive,
        "true_negative": true_negative,
        "false_negative": false_negative,
        "sensitivity": true_positive / fault_total if fault_total else None,
        "sensitivity_ci_lower": sensitivity_interval[0],
        "sensitivity_ci_upper": sensitivity_interval[1],
        "specificity": true_negative / clean_total if clean_total else None,
        "specificity_ci_lower": specificity_interval[0],
        "specificity_ci_upper": specificity_interval[1],
        "accuracy": (true_positive + true_negative) / len(samples) if samples else None,
    }


def _summaries(samples: list[dict[str, object]]) -> dict[str, object]:
    families = sorted({str(sample["family"]) for sample in samples}, key=str.casefold)
    by_family: dict[str, object] = {}
    for family in families:
        selected = [sample for sample in samples if sample["family"] == family]
        by_family[family] = {
            "sample_count": len(selected),
            "baseline": _arm_summary(selected, "baseline"),
            "treatment": _arm_summary(selected, "treatment"),
        }
    return {
        "overall": {
            "sample_count": len(samples),
            "baseline": _arm_summary(samples, "baseline"),
            "treatment": _arm_summary(samples, "treatment"),
        },
        "by_family": by_family,
    }


def run_contract_experiment(
    *,
    protocol_path,
    output_dir,
) -> dict[str, object]:
    protocol, resolved_protocol, protocol_sha256 = load_protocol(protocol_path)
    config = protocol["contracts"]
    fault_count = int(config["variants_per_fault_family"])
    clean_count = int(config["clean_controls_per_family"])
    families = [str(item) for item in config["families"]]
    samples: list[dict[str, object]] = []
    failures: list[dict[str, object]] = []
    for family in families:
        for is_fault, count in ((True, fault_count), (False, clean_count)):
            for index in range(count):
                try:
                    samples.append(
                        evaluate_contract_sample(
                            family,
                            is_fault=is_fault,
                            index=index,
                        )
                    )
                except Exception as exc:
                    failures.append(
                        {
                            "sample_id": f"{family}_{'fault' if is_fault else 'clean'}_{index + 1:02d}",
                            "error_type": type(exc).__name__,
                            "message": str(exc),
                        }
                    )
    expected_count = len(families) * (fault_count + clean_count)
    report: dict[str, object] = {
        "schema_version": CONTRACT_REPORT_SCHEMA_VERSION,
        "experiment_id": protocol["experiment_id"],
        "protocol": str(resolved_protocol),
        "protocol_sha256": protocol_sha256,
        "baseline": config["baseline"],
        "treatment": config["treatment"],
        "endpoint": config["endpoint"],
        "family_order": families,
        "expected_sample_count": expected_count,
        "completed_sample_count": len(samples),
        "valid": len(samples) == expected_count and not failures,
        "samples": samples,
        "failures": failures,
        "summary": _summaries(samples),
        "environment": environment_identity(),
        "git": git_identity(),
    }
    write_json(output_dir / "report.json", report)
    return report


__all__ = [
    "CONTRACT_REPORT_SCHEMA_VERSION",
    "evaluate_contract_sample",
    "run_contract_experiment",
]
