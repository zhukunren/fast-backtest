"""A small, closed strategy language shared by LLM and non-LLM operators."""

from __future__ import annotations

import hashlib
import json
import random
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

MODULE_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,79}$")
SIGNALS = ("momentum", "mean_reversion", "breakout")
DEFAULT_GRAMMAR: dict[str, Any] = {
    "version": "jshs-eswa-dsl-v1",
    "signals": list(SIGNALS),
    "lookbacks": [5, 10, 20, 40, 60],
    "entry_thresholds": [0.01, 0.02, 0.03, 0.05, 0.08],
    "exit_thresholds": [0.005, 0.01, 0.02, 0.03, 0.05],
    "portfolio_shapes": [[1, 1], [1, 2], [2, 2]],
    "volume_filters": [False, True],
}
_FIELDS = (
    "signal",
    "lookback",
    "entry_threshold",
    "exit_threshold",
    "portfolio_num_j",
    "portfolio_num_i",
    "volume_filter",
)


class DslError(ValueError):
    """Raised when a candidate is outside the frozen strategy language."""


def _number(value: Any, *, field: str, minimum: float = 0.0) -> float:
    if isinstance(value, bool):
        raise DslError(f"{field} must be numeric")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise DslError(f"{field} must be numeric") from exc
    if result < minimum:
        raise DslError(f"{field} must be >= {minimum}")
    return result


def _int(value: Any, *, field: str, minimum: int = 1) -> int:
    if isinstance(value, bool):
        raise DslError(f"{field} must be an integer")
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise DslError(f"{field} must be an integer") from exc
    if result < minimum:
        raise DslError(f"{field} must be >= {minimum}")
    return result


def _grammar_values(grammar: Mapping[str, Any], key: str) -> list[Any]:
    values = grammar.get(key)
    if not isinstance(values, list) or not values:
        raise DslError(f"grammar.{key} must be a non-empty list")
    return list(values)


def validate_grammar(grammar: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(grammar, Mapping):
        raise DslError("grammar must be an object")
    version = str(grammar.get("version") or "").strip()
    if not version:
        raise DslError("grammar.version must not be blank")
    signals = [str(item).strip() for item in _grammar_values(grammar, "signals")]
    if len(set(signals)) != len(signals) or any(item not in SIGNALS for item in signals):
        raise DslError(f"grammar.signals must be drawn from {list(SIGNALS)}")
    lookbacks = [_int(item, field="grammar.lookbacks", minimum=2) for item in _grammar_values(grammar, "lookbacks")]
    entry_thresholds = [
        _number(item, field="grammar.entry_thresholds", minimum=0.0001)
        for item in _grammar_values(grammar, "entry_thresholds")
    ]
    exit_thresholds = [
        _number(item, field="grammar.exit_thresholds", minimum=0.0001)
        for item in _grammar_values(grammar, "exit_thresholds")
    ]
    shapes: list[list[int]] = []
    for item in _grammar_values(grammar, "portfolio_shapes"):
        if not isinstance(item, list) or len(item) != 2:
            raise DslError("grammar.portfolio_shapes values must be [j, i]")
        shapes.append(
            [_int(item[0], field="grammar.portfolio_shapes[j]"), _int(item[1], field="grammar.portfolio_shapes[i]")]
        )
    volume_filters = _grammar_values(grammar, "volume_filters")
    if any(not isinstance(item, bool) for item in volume_filters):
        raise DslError("grammar.volume_filters must contain booleans")
    return {
        "version": version,
        "signals": signals,
        "lookbacks": lookbacks,
        "entry_thresholds": entry_thresholds,
        "exit_thresholds": exit_thresholds,
        "portfolio_shapes": shapes,
        "volume_filters": volume_filters,
    }


@dataclass(frozen=True, slots=True)
class StrategyDslSpec:
    signal: str
    lookback: int
    entry_threshold: float
    exit_threshold: float
    portfolio_num_j: int
    portfolio_num_i: int
    volume_filter: bool

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "StrategyDslSpec":
        if not isinstance(value, Mapping):
            raise DslError("strategy DSL candidate must be an object")
        unknown = sorted(set(value) - set(_FIELDS), key=str.casefold)
        if unknown:
            raise DslError(f"unknown strategy DSL fields: {unknown}")
        signal = str(value.get("signal") or "").strip()
        if signal not in SIGNALS:
            raise DslError(f"signal must be one of {list(SIGNALS)}")
        return cls(
            signal=signal,
            lookback=_int(value.get("lookback"), field="lookback", minimum=2),
            entry_threshold=_number(value.get("entry_threshold"), field="entry_threshold", minimum=0.0001),
            exit_threshold=_number(value.get("exit_threshold"), field="exit_threshold", minimum=0.0001),
            portfolio_num_j=_int(value.get("portfolio_num_j"), field="portfolio_num_j"),
            portfolio_num_i=_int(value.get("portfolio_num_i"), field="portfolio_num_i"),
            volume_filter=bool(value.get("volume_filter")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "signal": self.signal,
            "lookback": self.lookback,
            "entry_threshold": self.entry_threshold,
            "exit_threshold": self.exit_threshold,
            "portfolio_num_j": self.portfolio_num_j,
            "portfolio_num_i": self.portfolio_num_i,
            "volume_filter": self.volume_filter,
        }

    @property
    def sha256(self) -> str:
        text = json.dumps(self.to_dict(), ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode("utf-8")).hexdigest()


def validate_candidate(spec: StrategyDslSpec, grammar: Mapping[str, Any] = DEFAULT_GRAMMAR) -> None:
    resolved = validate_grammar(grammar)
    if spec.signal not in resolved["signals"]:
        raise DslError(f"signal is not allowed by grammar: {spec.signal}")
    if spec.lookback not in resolved["lookbacks"]:
        raise DslError(f"lookback is not allowed by grammar: {spec.lookback}")
    if spec.entry_threshold not in resolved["entry_thresholds"]:
        raise DslError(f"entry_threshold is not allowed by grammar: {spec.entry_threshold}")
    if spec.exit_threshold not in resolved["exit_thresholds"]:
        raise DslError(f"exit_threshold is not allowed by grammar: {spec.exit_threshold}")
    if [spec.portfolio_num_j, spec.portfolio_num_i] not in resolved["portfolio_shapes"]:
        raise DslError("portfolio shape is not allowed by grammar")
    if spec.volume_filter not in resolved["volume_filters"]:
        raise DslError("volume_filter is not allowed by grammar")


def sample_strategy(rng: random.Random, grammar: Mapping[str, Any] = DEFAULT_GRAMMAR) -> StrategyDslSpec:
    resolved = validate_grammar(grammar)
    shape = rng.choice(resolved["portfolio_shapes"])
    spec = StrategyDslSpec(
        signal=rng.choice(resolved["signals"]),
        lookback=rng.choice(resolved["lookbacks"]),
        entry_threshold=rng.choice(resolved["entry_thresholds"]),
        exit_threshold=rng.choice(resolved["exit_thresholds"]),
        portfolio_num_j=int(shape[0]),
        portfolio_num_i=int(shape[1]),
        volume_filter=bool(rng.choice(resolved["volume_filters"])),
    )
    validate_candidate(spec, resolved)
    return spec


def mutate_strategy(
    parent: StrategyDslSpec,
    rng: random.Random,
    grammar: Mapping[str, Any] = DEFAULT_GRAMMAR,
    *,
    feedback: Mapping[str, Any] | None = None,
) -> StrategyDslSpec:
    resolved = validate_grammar(grammar)
    validate_candidate(parent, resolved)
    values = parent.to_dict()
    feedback = feedback if isinstance(feedback, Mapping) else {}
    preferred = str(feedback.get("weakest_metric") or "").strip()
    if preferred in {"max_drawdown", "turnover"}:
        field = "lookback"
    elif preferred in {"trade_count", "win_rate"}:
        field = "entry_threshold"
    else:
        field = rng.choice(list(_FIELDS))
    choices = {
        "signal": resolved["signals"],
        "lookback": resolved["lookbacks"],
        "entry_threshold": resolved["entry_thresholds"],
        "exit_threshold": resolved["exit_thresholds"],
        "portfolio_num_j": [shape[0] for shape in resolved["portfolio_shapes"]],
        "portfolio_num_i": [shape[1] for shape in resolved["portfolio_shapes"]],
        "volume_filter": resolved["volume_filters"],
    }
    alternatives = [item for item in choices[field] if item != values[field]]
    if not alternatives:
        field = rng.choice(list(_FIELDS))
        alternatives = [item for item in choices[field] if item != values[field]]
    values[field] = rng.choice(alternatives)
    if field in {"portfolio_num_j", "portfolio_num_i"}:
        values["portfolio_num_j"], values["portfolio_num_i"] = rng.choice(resolved["portfolio_shapes"])
    candidate = StrategyDslSpec.from_mapping(values)
    validate_candidate(candidate, resolved)
    return candidate


def _source_for(spec: StrategyDslSpec, *, name: str, grammar_version: str) -> str:
    encoded = repr(spec.to_dict())
    meta = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "feature_scope": "stock",
        "name": name,
        "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
        "sort_spec": ["-candidate_priority"],
        "portfolio_num_j": spec.portfolio_num_j,
        "portfolio_num_i": spec.portfolio_num_i,
        "use_market_features": False,
        "market_rank_specs": [],
        "market_aggregate_specs": [],
        "market_feature_passthrough_cols": [],
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
        "board_index_codes": [],
        "hypothesis": f"{spec.signal} with lookback {spec.lookback} under the frozen ESWA DSL.",
        "universe_assumption": {"source": "protocol", "locked": True, "notes": "bound by experiment manifest"},
        "validation": {
            "train_period": ["PROTOCOL_IS_START", "PROTOCOL_IS_END"],
            "test_period": ["PROTOCOL_OOS_START", "PROTOCOL_OOS_END"],
        },
    }
    semantics = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
    return f'''"""Generated candidate compiled from the frozen ESWA strategy DSL."""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, compute_feature_batch, compute_signal_batch

GRAMMAR_VERSION = {grammar_version!r}
STRATEGY_DSL_SPEC = {encoded}
STRATEGY_META = {meta!r}
STRATEGY_SEMANTICS = {semantics!r}
STRATEGY_DESCRIPTION = {{"dsl_sha256": {spec.sha256!r}, "grammar_version": GRAMMAR_VERSION}}
STRATEGY_LIMITS = {{}}


def _rolling_mean(df: pd.DataFrame, column: str, window: int) -> pd.Series:
    return df.groupby("stock_code", sort=False)[column].transform(
        lambda values: values.rolling(window, min_periods=window).mean()
    )


def _rolling_max_previous(df: pd.DataFrame, column: str, window: int) -> pd.Series:
    return df.groupby("stock_code", sort=False)[column].transform(
        lambda values: values.rolling(window, min_periods=window).max().shift(1)
    )


def _rolling_median(df: pd.DataFrame, column: str, window: int) -> pd.Series:
    return df.groupby("stock_code", sort=False)[column].transform(
        lambda values: values.rolling(window, min_periods=window).median()
    )


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    close = out["close"].astype(float)
    grouped_close = out.groupby("stock_code", sort=False)["close"]
    momentum = grouped_close.pct_change({spec.lookback})
    if {spec.signal!r} == "momentum":
        score = momentum
    elif {spec.signal!r} == "mean_reversion":
        mean = _rolling_mean(out, "close", {spec.lookback})
        score = close / mean - 1.0
    else:
        previous_high = _rolling_max_previous(out, "high", {spec.lookback})
        score = close / previous_high - 1.0
    out["dsl_score"] = pd.to_numeric(score, errors="coerce")
    if {spec.volume_filter!r}:
        out["dsl_volume_ok"] = out["volume"].astype(float) > _rolling_median(out, "volume", {spec.lookback})
    else:
        out["dsl_volume_ok"] = True
    out["candidate_priority"] = out["dsl_score"].replace([np.inf, -np.inf], np.nan).fillna(0.0)
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = _compute_panel_features(df)
    score = out["dsl_score"]
    volume_ok = out["dsl_volume_ok"].fillna(False).astype(bool)
    if {spec.signal!r} == "mean_reversion":
        buy = (score <= -{spec.entry_threshold!r}) & volume_ok
        sell = score >= {spec.exit_threshold!r}
    elif {spec.signal!r} == "breakout":
        buy = (score >= {spec.entry_threshold!r}) & volume_ok
        sell = score <= -{spec.exit_threshold!r}
    else:
        buy = (score >= {spec.entry_threshold!r}) & volume_ok
        sell = score <= -{spec.exit_threshold!r}
    return buy.fillna(False).astype(bool), sell.fillna(False).astype(bool), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
'''


def compile_strategy(
    spec: StrategyDslSpec | Mapping[str, Any],
    target: str | Path,
    *,
    name: str | None = None,
    grammar: Mapping[str, Any] = DEFAULT_GRAMMAR,
) -> Path:
    candidate = spec if isinstance(spec, StrategyDslSpec) else StrategyDslSpec.from_mapping(spec)
    resolved = validate_grammar(grammar)
    validate_candidate(candidate, resolved)
    target_path = Path(target).expanduser().resolve()
    module_name = str(name or target_path.stem).strip()
    if not MODULE_NAME_RE.fullmatch(module_name):
        raise DslError(f"invalid generated module name: {module_name}")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(
        _source_for(candidate, name=module_name, grammar_version=resolved["version"]), encoding="utf-8"
    )
    return target_path


__all__ = [
    "DEFAULT_GRAMMAR",
    "DslError",
    "SIGNALS",
    "StrategyDslSpec",
    "compile_strategy",
    "mutate_strategy",
    "sample_strategy",
    "validate_candidate",
    "validate_grammar",
]
