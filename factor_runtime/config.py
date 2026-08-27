"""Authoritative factor ``config.ini`` schema and binding helpers.

The factor source owns the causal graph.  The local config owns the run
contract.  A source declaration may repeat config-owned values for review,
but a mismatch is an Invalid authoring result rather than an opportunity to
silently choose one side.
"""
from __future__ import annotations

import configparser
import json
import math
from dataclasses import dataclass, field, replace
from pathlib import Path
import re
from typing import Any, Mapping

from core.research_identity import sha256_file, stable_hash

from .contracts import FactorDefinition, FactorEvaluationSpec


FACTOR_CONFIG_SCHEMA_VERSION = "factor-config-v1"
_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,79}$")
_UNIVERSE_MODES = frozenset({"static_snapshot"})
_OBSERVATION_TIMES = frozenset({"open", "close", "before_close", "after_close"})
_DECISION_TIMES = frozenset({"same_open", "same_close", "next_open", "next_close"})
_LABEL_PRICES = frozenset({"open", "high", "low", "close", "adj_open", "adj_high", "adj_low", "adj_close"})
_THRESHOLD_KEYS = frozenset(
    {"min_mean_rank_ic", "min_rank_ic_ir", "min_coverage", "min_mean_long_short"}
)
_DEFAULT_UNIVERSE_LABEL = "静态股票快照"


class FactorConfigError(ValueError):
    """Raised when a factor config cannot be used as a run contract."""


def _text(value: Any, *, field_name: str, required: bool = False) -> str:
    result = str(value or "").strip()
    if required and not result:
        raise FactorConfigError(f"{field_name} is required")
    return result


def _parse_int(value: Any, *, field_name: str, default: int | None = None) -> int | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    if isinstance(value, bool):
        raise FactorConfigError(f"{field_name} must be an integer")
    try:
        result = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise FactorConfigError(f"{field_name} must be an integer") from exc
    return result


def _parse_float(value: Any, *, field_name: str) -> float:
    if isinstance(value, bool):
        raise FactorConfigError(f"{field_name} must be a finite number")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise FactorConfigError(f"{field_name} must be a finite number") from exc
    if not math.isfinite(result):
        raise FactorConfigError(f"{field_name} must be a finite number")
    return result


def _parse_bool(value: Any, *, field_name: str, default: bool) -> bool:
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().casefold()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise FactorConfigError(f"{field_name} must be a boolean")


def _csv(value: Any, *, field_name: str) -> tuple[str, ...]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return ()
    if isinstance(value, (list, tuple, set, frozenset)):
        values = list(value)
    else:
        values = str(value).split(",")
    result = tuple(sorted({str(item).strip() for item in values if str(item).strip()}, key=str.casefold))
    if any("\n" in item or "\r" in item for item in result):
        raise FactorConfigError(f"{field_name} contains a line break")
    return result


def _normal_date(value: Any, *, field_name: str) -> str:
    raw = _text(value, field_name=field_name)
    if not raw:
        return ""
    try:
        import pandas as pd

        parsed = pd.to_datetime(raw, errors="raise").normalize()
    except (ImportError, TypeError, ValueError) as exc:
        raise FactorConfigError(f"{field_name} must be a valid date") from exc
    return parsed.strftime("%Y-%m-%d")


def _freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _freeze(item)
            for key, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())
        }
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return tuple(sorted((_freeze(item) for item in value), key=repr))
    return value


def _mapping_value(value: Any, *, field_name: str) -> Mapping[str, Any]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return {}
    if isinstance(value, Mapping):
        return _freeze(value)
    raw = str(value).strip()
    if raw.casefold() in {"none", "off", "disabled", "{}"}:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        parsed = None
    if isinstance(parsed, Mapping):
        return _freeze(parsed)
    result: dict[str, Any] = {}
    for item in raw.split(","):
        if not item.strip():
            continue
        if "=" not in item:
            raise FactorConfigError(f"{field_name} must be JSON object or key=value pairs")
        key, selected = item.split("=", 1)
        result[str(key).strip()] = str(selected).strip()
    if not result:
        raise FactorConfigError(f"{field_name} must be an object")
    return _freeze(result)


def _thresholds(value: Any, *, field_name: str = "qualification_thresholds") -> Mapping[str, float]:
    raw: Mapping[str, Any]
    if value is None or (isinstance(value, str) and not value.strip()):
        raw = {}
    elif isinstance(value, Mapping):
        raw = value
    else:
        text = str(value).strip()
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise FactorConfigError(f"{field_name} must be a JSON object") from exc
        if not isinstance(parsed, Mapping):
            raise FactorConfigError(f"{field_name} must be a JSON object")
        raw = parsed
    normalized: dict[str, float] = {}
    aliases = {
        "mean_rank_ic": "min_mean_rank_ic",
        "rank_ic_ir": "min_rank_ic_ir",
        "coverage": "min_coverage",
        "mean_long_short": "min_mean_long_short",
    }
    for key, selected in raw.items():
        normalized_key = str(key).strip().casefold()
        normalized_key = aliases.get(normalized_key, normalized_key)
        if normalized_key not in _THRESHOLD_KEYS:
            raise FactorConfigError(f"{field_name} contains unsupported threshold: {key}")
        if selected is None or (isinstance(selected, str) and not selected.strip()):
            continue
        normalized[normalized_key] = _parse_float(selected, field_name=f"{field_name}.{normalized_key}")
    if "min_coverage" in normalized and not 0.0 <= normalized["min_coverage"] <= 1.0:
        raise FactorConfigError("qualification_thresholds.min_coverage must be in [0, 1]")
    return _freeze(normalized)


def _as_plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _as_plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_as_plain(item) for item in value]
    return value


@dataclass(frozen=True, slots=True)
class FactorConfig:
    """Canonical, result-changing factor configuration."""

    name: str
    title: str = ""
    family: str = "custom"
    feature: str = ""
    source_file: str = "factor.py"
    universe_mode: str = "static_snapshot"
    universe_prefixes: tuple[str, ...] = ()
    universe_label: str = _DEFAULT_UNIVERSE_LABEL
    start_date: str = ""
    end_date: str = ""
    read_lookback: int = 0
    label_tail: int | None = None
    observation_time: str = "close"
    decision_time: str = "next_open"
    label_price: str = "close"
    horizons: tuple[int, ...] = (1,)
    quantiles: int = 5
    minimum_breadth: int = 2
    direction: int = 1
    preprocessing: tuple[str, ...] = ()
    neutralization: Mapping[str, Any] = field(default_factory=dict)
    tie_policy: str = "average_rank_stable_bucket"
    availability_fields: tuple[str, ...] = ()
    missing_value_policy: str = "drop"
    benchmark: str = ""
    exact_horizon_policy: str = "calendar_exact"
    missing_horizon_policy: str = "nan"
    objective_horizon: int | None = None
    qualification_thresholds: Mapping[str, float] = field(default_factory=dict)
    qualification_comparison: str = "strict"

    def __post_init__(self) -> None:
        name = _text(self.name, field_name="factor.name", required=True)
        if not _NAME_RE.fullmatch(name):
            raise FactorConfigError("factor.name must match [a-z][a-z0-9_]{0,79}")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "title", _text(self.title, field_name="factor.title") or name)
        object.__setattr__(self, "family", _text(self.family, field_name="factor.family") or "custom")
        object.__setattr__(self, "feature", _text(self.feature, field_name="factor.feature"))
        source_file = (_text(self.source_file, field_name="factor.source_file") or "factor.py").replace("\\", "/")
        if "/" in source_file or not source_file.casefold().endswith(".py"):
            raise FactorConfigError("factor.source_file must be one local Python basename")
        object.__setattr__(self, "source_file", source_file)
        universe_mode = _text(self.universe_mode, field_name="universe_mode").casefold()
        if universe_mode not in _UNIVERSE_MODES:
            raise FactorConfigError("universe_mode must be static_snapshot")
        object.__setattr__(self, "universe_mode", universe_mode)
        object.__setattr__(self, "universe_prefixes", _csv(self.universe_prefixes, field_name="universe_prefixes"))
        object.__setattr__(
            self,
            "universe_label",
            _text(self.universe_label, field_name="universe_label") or _DEFAULT_UNIVERSE_LABEL,
        )
        start_date = _normal_date(self.start_date, field_name="start_date")
        end_date = _normal_date(self.end_date, field_name="end_date")
        if start_date and end_date and start_date > end_date:
            raise FactorConfigError("start_date must not be after end_date")
        object.__setattr__(self, "start_date", start_date)
        object.__setattr__(self, "end_date", end_date)
        read_lookback = _parse_int(self.read_lookback, field_name="read_lookback", default=0)
        if read_lookback is None or read_lookback < 0:
            raise FactorConfigError("read_lookback must be non-negative")
        object.__setattr__(self, "read_lookback", read_lookback)
        horizons = _csv(self.horizons, field_name="horizons")
        try:
            normalized_horizons = tuple(sorted({int(item) for item in horizons}))
        except ValueError as exc:
            raise FactorConfigError("horizons must contain positive integers") from exc
        if not normalized_horizons or any(item <= 0 for item in normalized_horizons):
            raise FactorConfigError("horizons must contain positive integers")
        object.__setattr__(self, "horizons", normalized_horizons)
        label_tail = _parse_int(self.label_tail, field_name="label_tail", default=max(normalized_horizons))
        if label_tail is None or label_tail < max(normalized_horizons):
            raise FactorConfigError("label_tail must be at least the maximum horizon")
        object.__setattr__(self, "label_tail", label_tail)
        observation_time = _text(self.observation_time, field_name="observation_time").casefold()
        decision_time = _text(self.decision_time, field_name="decision_time").casefold()
        label_price = _text(self.label_price, field_name="label_price").casefold()
        if observation_time not in _OBSERVATION_TIMES:
            raise FactorConfigError(f"observation_time is unsupported: {observation_time}")
        if decision_time not in _DECISION_TIMES:
            raise FactorConfigError(f"decision_time is unsupported: {decision_time}")
        if label_price not in _LABEL_PRICES:
            raise FactorConfigError(f"label_price is unsupported: {label_price}")
        object.__setattr__(self, "observation_time", observation_time)
        object.__setattr__(self, "decision_time", decision_time)
        object.__setattr__(self, "label_price", label_price)
        quantiles = _parse_int(self.quantiles, field_name="quantiles", default=5)
        minimum_breadth = _parse_int(self.minimum_breadth, field_name="minimum_breadth", default=2)
        if quantiles is None or quantiles < 2:
            raise FactorConfigError("quantiles must be at least 2")
        if minimum_breadth is None or minimum_breadth < 2:
            raise FactorConfigError("minimum_breadth must be at least 2")
        object.__setattr__(self, "quantiles", quantiles)
        object.__setattr__(self, "minimum_breadth", minimum_breadth)
        direction = _parse_int(self.direction, field_name="direction", default=1)
        if direction not in {-1, 1}:
            raise FactorConfigError("direction must be -1 or 1")
        object.__setattr__(self, "direction", direction)
        preprocessing = _csv(self.preprocessing, field_name="preprocessing")
        object.__setattr__(self, "preprocessing", tuple(item.casefold() for item in preprocessing))
        object.__setattr__(self, "neutralization", _mapping_value(self.neutralization, field_name="neutralization"))
        tie_policy = _text(self.tie_policy, field_name="tie_policy") or "average_rank_stable_bucket"
        object.__setattr__(self, "tie_policy", tie_policy)
        object.__setattr__(self, "availability_fields", _csv(self.availability_fields, field_name="availability_fields"))
        missing_policy = _text(self.missing_value_policy, field_name="missing_value_policy") or "drop"
        if missing_policy not in {"drop", "nan", "error"}:
            raise FactorConfigError("missing_value_policy must be drop, nan, or error")
        object.__setattr__(self, "missing_value_policy", missing_policy)
        object.__setattr__(self, "benchmark", _text(self.benchmark, field_name="benchmark"))
        exact_policy = _text(self.exact_horizon_policy, field_name="exact_horizon_policy") or "calendar_exact"
        if exact_policy != "calendar_exact":
            raise FactorConfigError("exact_horizon_policy must be calendar_exact")
        missing_horizon_policy = _text(self.missing_horizon_policy, field_name="missing_horizon_policy") or "nan"
        if missing_horizon_policy not in {"nan", "error"}:
            raise FactorConfigError("missing_horizon_policy must be nan or error")
        object.__setattr__(self, "exact_horizon_policy", exact_policy)
        object.__setattr__(self, "missing_horizon_policy", missing_horizon_policy)
        objective_horizon = _parse_int(self.objective_horizon, field_name="objective_horizon", default=None)
        if objective_horizon is not None and objective_horizon not in normalized_horizons:
            raise FactorConfigError("objective_horizon must be one of horizons")
        object.__setattr__(self, "objective_horizon", objective_horizon)
        object.__setattr__(self, "qualification_thresholds", _thresholds(self.qualification_thresholds))
        comparison = _text(self.qualification_comparison, field_name="qualification_comparison").casefold() or "strict"
        if comparison in {"1", "true", "yes", "on"}:
            comparison = "strict"
        elif comparison in {"0", "false", "no", "off"}:
            comparison = "inclusive"
        if comparison in {"non_strict", "inclusive", "ge"}:
            comparison = "inclusive"
        if comparison not in {"strict", "inclusive"}:
            raise FactorConfigError("qualification_comparison must be strict or inclusive")
        object.__setattr__(self, "qualification_comparison", comparison)

    @property
    def config_canonical_hash(self) -> str:
        return stable_hash(self.to_dict())

    @property
    def canonical_hash(self) -> str:
        return self.config_canonical_hash

    @property
    def config_hash(self) -> str:
        return self.config_canonical_hash

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": FACTOR_CONFIG_SCHEMA_VERSION,
            "name": self.name,
            "title": self.title,
            "family": self.family,
            "feature": self.feature,
            "source_file": self.source_file,
            "universe_mode": self.universe_mode,
            "universe_prefixes": list(self.universe_prefixes),
            "universe_label": self.universe_label,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "read_lookback": self.read_lookback,
            "label_tail": self.label_tail,
            "observation_time": self.observation_time,
            "decision_time": self.decision_time,
            "label_price": self.label_price,
            "horizons": list(self.horizons),
            "quantiles": self.quantiles,
            "minimum_breadth": self.minimum_breadth,
            "direction": self.direction,
            "preprocessing": list(self.preprocessing),
            "neutralization": _as_plain(self.neutralization),
            "tie_policy": self.tie_policy,
            "availability_fields": list(self.availability_fields),
            "missing_value_policy": self.missing_value_policy,
            "benchmark": self.benchmark,
            "exact_horizon_policy": self.exact_horizon_policy,
            "missing_horizon_policy": self.missing_horizon_policy,
            "objective_horizon": self.objective_horizon,
            "qualification_thresholds": _as_plain(self.qualification_thresholds),
            "qualification_comparison": self.qualification_comparison,
        }

    def evaluation_spec(self) -> FactorEvaluationSpec:
        return FactorEvaluationSpec(
            horizons=self.horizons,
            quantiles=self.quantiles,
            minimum_breadth=self.minimum_breadth,
            tie_policy=self.tie_policy,
            availability_fields=self.availability_fields,
        )

    def run_contract_fields(self) -> dict[str, Any]:
        return {
            "config_canonical_hash": self.config_canonical_hash,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "read_lookback": self.read_lookback,
            "label_tail": self.label_tail,
            "observation_time": self.observation_time,
            "decision_time": self.decision_time,
            "label_price": self.label_price,
            "factor_direction": self.direction,
            "universe_prefixes": self.universe_prefixes,
            "preprocessing": {
                "operations": self.preprocessing,
                "missing_value_policy": self.missing_value_policy,
            },
            "neutralization": self.neutralization,
            "grouping": {
                "universe_mode": self.universe_mode,
                "universe_prefixes": self.universe_prefixes,
                "universe_label": self.universe_label,
            },
            "missing_value_policy": self.missing_value_policy,
            "horizons": self.horizons,
            "benchmark": self.benchmark,
            "exact_horizon_policy": self.exact_horizon_policy,
            "missing_horizon_policy": self.missing_horizon_policy,
            "quantiles": self.quantiles,
            "tie_policy": self.tie_policy,
            "minimum_breadth": self.minimum_breadth,
            "metric_definitions": {
                "tie_policy": self.tie_policy,
                "availability_fields": self.availability_fields,
                "ic": "pearson",
                "rank_ic": "spearman_average_rank",
                "ic_ir": "sample_std",
            },
            "qualification_horizon": self.objective_horizon,
            "thresholds": self.qualification_thresholds,
            "comparison": self.qualification_comparison,
        }

    def qualification_objective(self):
        from .objective import QualificationObjective

        thresholds = self.qualification_thresholds
        return QualificationObjective(
            horizon=self.objective_horizon,
            min_mean_rank_ic=thresholds.get("min_mean_rank_ic"),
            min_rank_ic_ir=thresholds.get("min_rank_ic_ir"),
            min_coverage=thresholds.get("min_coverage"),
            min_mean_long_short=thresholds.get("min_mean_long_short"),
            strict=self.qualification_comparison == "strict",
        )

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> "FactorConfig":
        if not isinstance(payload, Mapping):
            raise FactorConfigError("factor config payload must be a mapping")
        flattened: dict[str, Any] = {}
        for key, value in payload.items():
            if isinstance(value, Mapping):
                for nested_key, nested_value in value.items():
                    flattened[str(nested_key).casefold()] = nested_value
            else:
                flattened[str(key).casefold()] = value
        aliases = {
            "mode": "universe_mode",
            "prefixes": "universe_prefixes",
            "label": "universe_label",
            "start": "start_date",
            "end": "end_date",
            "lookback": "read_lookback",
            "tail": "label_tail",
            "strict": "qualification_comparison",
            "thresholds": "qualification_thresholds",
            "source": "source_file",
        }
        normalized = {aliases.get(key, key): value for key, value in flattened.items()}
        comparison = normalized.get("qualification_comparison")
        if isinstance(comparison, bool):
            normalized["qualification_comparison"] = "strict" if comparison else "inclusive"
        return cls(**normalized)


_SECTION_ALLOWED: dict[str, frozenset[str]] = {
    "factor": frozenset(
        {
            "name", "title", "family", "feature", "source_file", "universe_mode", "universe_prefixes",
            "universe_label", "start_date", "end_date", "read_lookback", "label_tail", "observation_time",
            "decision_time", "label_price", "horizons", "quantiles", "minimum_breadth", "direction",
            "preprocessing", "neutralization", "tie_policy", "availability_fields", "missing_value_policy",
            "benchmark", "exact_horizon_policy", "missing_horizon_policy", "objective_horizon",
            "qualification_thresholds", "qualification_comparison", "strict", "source", "prefixes", "mode",
            "label", "start", "end", "lookback", "tail", "thresholds", "min_mean_rank_ic", "min_rank_ic_ir",
            "min_coverage", "min_mean_long_short",
        }
    ),
    "universe": frozenset({"mode", "universe_mode", "prefixes", "universe_prefixes", "label", "universe_label"}),
    "window": frozenset({"start", "start_date", "end", "end_date", "lookback", "read_lookback", "tail", "label_tail"}),
    "time": frozenset({"observation_time", "decision_time", "label_price"}),
    "evaluation": frozenset(
        {
            "horizons", "quantiles", "minimum_breadth", "direction", "preprocessing", "neutralization",
            "tie_policy", "availability_fields", "missing_value_policy", "benchmark", "exact_horizon_policy",
            "missing_horizon_policy",
        }
    ),
    "qualification": frozenset(
        {
            "objective_horizon", "qualification_thresholds", "thresholds", "qualification_comparison", "strict",
            "min_mean_rank_ic", "min_rank_ic_ir", "min_coverage", "min_mean_long_short",
        }
    ),
}


def _parser_values(path: Path) -> dict[str, dict[str, str]]:
    parser = configparser.ConfigParser(
        interpolation=None,
        inline_comment_prefixes=("#", ";"),
        strict=True,
    )
    try:
        with path.open("r", encoding="utf-8") as handle:
            parser.read_file(handle)
    except (OSError, UnicodeError, configparser.Error) as exc:
        raise FactorConfigError(f"cannot parse config.ini: {exc}") from exc
    values: dict[str, dict[str, str]] = {}
    unknown: list[str] = []
    for section in parser.sections():
        normalized_section = section.casefold()
        if normalized_section not in _SECTION_ALLOWED:
            unknown.append(f"[{section}]")
            continue
        values[normalized_section] = {}
        for key, value in parser.items(section):
            normalized_key = key.casefold()
            if normalized_key not in _SECTION_ALLOWED[normalized_section]:
                unknown.append(f"{section}.{key}")
            values[normalized_section][normalized_key] = value
    if unknown:
        raise FactorConfigError(f"unsupported config.ini fields: {sorted(unknown, key=str.casefold)}")
    return values


def _lookup(values: Mapping[str, Mapping[str, Any]], names: tuple[tuple[str, str], ...], default: Any = None) -> Any:
    for section, key in names:
        selected = values.get(section, {}).get(key)
        if selected is not None:
            return selected
    return default


def load_factor_config(path: str | Path, *, expected_name: str | None = None) -> FactorConfig:
    """Load and validate one factor-owned config.ini."""
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise FactorConfigError(f"missing config.ini: {resolved}")
    values = _parser_values(resolved)
    name = _lookup(values, (("factor", "name"),))
    if name is None and expected_name:
        name = expected_name
    if name is None:
        raise FactorConfigError("factor.name is required")
    thresholds: dict[str, Any] = {}
    raw_thresholds = _lookup(
        values,
        (("qualification", "qualification_thresholds"), ("qualification", "thresholds"), ("factor", "qualification_thresholds"), ("factor", "thresholds")),
        None,
    )
    if raw_thresholds is not None:
        thresholds.update(_as_plain(_thresholds(raw_thresholds)))
    for key in _THRESHOLD_KEYS:
        raw_value = _lookup(values, (("qualification", key), ("factor", key)), None)
        if raw_value is not None and str(raw_value).strip():
            thresholds[key] = raw_value
    payload = {
        "name": name,
        "title": _lookup(values, (("factor", "title"),), ""),
        "family": _lookup(values, (("factor", "family"),), "custom"),
        "feature": _lookup(values, (("factor", "feature"),), ""),
        "source_file": _lookup(values, (("factor", "source_file"), ("factor", "source")), "factor.py"),
        "universe_mode": _lookup(values, (("universe", "mode"), ("universe", "universe_mode"), ("factor", "universe_mode"), ("factor", "mode")), "static_snapshot"),
        "universe_prefixes": _lookup(values, (("universe", "prefixes"), ("universe", "universe_prefixes"), ("factor", "universe_prefixes"), ("factor", "prefixes")), ""),
        "universe_label": _lookup(values, (("universe", "label"), ("universe", "universe_label"), ("factor", "universe_label"), ("factor", "label")), _DEFAULT_UNIVERSE_LABEL),
        "start_date": _lookup(values, (("window", "start_date"), ("window", "start"), ("factor", "start_date"), ("factor", "start")), ""),
        "end_date": _lookup(values, (("window", "end_date"), ("window", "end"), ("factor", "end_date"), ("factor", "end")), ""),
        "read_lookback": _lookup(values, (("window", "read_lookback"), ("window", "lookback"), ("factor", "read_lookback"), ("factor", "lookback")), 0),
        "label_tail": _lookup(values, (("window", "label_tail"), ("window", "tail"), ("factor", "label_tail"), ("factor", "tail")), None),
        "observation_time": _lookup(values, (("time", "observation_time"), ("factor", "observation_time")), "close"),
        "decision_time": _lookup(values, (("time", "decision_time"), ("factor", "decision_time")), "next_open"),
        "label_price": _lookup(values, (("time", "label_price"), ("factor", "label_price")), "close"),
        "horizons": _lookup(values, (("evaluation", "horizons"), ("factor", "horizons")), "1"),
        "quantiles": _lookup(values, (("evaluation", "quantiles"), ("factor", "quantiles")), 5),
        "minimum_breadth": _lookup(values, (("evaluation", "minimum_breadth"), ("factor", "minimum_breadth")), 2),
        "direction": _lookup(values, (("evaluation", "direction"), ("factor", "direction")), 1),
        "preprocessing": _lookup(values, (("evaluation", "preprocessing"), ("factor", "preprocessing")), ""),
        "neutralization": _lookup(values, (("evaluation", "neutralization"), ("factor", "neutralization")), ""),
        "tie_policy": _lookup(values, (("evaluation", "tie_policy"), ("factor", "tie_policy")), "average_rank_stable_bucket"),
        "availability_fields": _lookup(values, (("evaluation", "availability_fields"), ("factor", "availability_fields")), ""),
        "missing_value_policy": _lookup(values, (("evaluation", "missing_value_policy"), ("factor", "missing_value_policy")), "drop"),
        "benchmark": _lookup(values, (("evaluation", "benchmark"), ("factor", "benchmark")), ""),
        "exact_horizon_policy": _lookup(values, (("evaluation", "exact_horizon_policy"), ("factor", "exact_horizon_policy")), "calendar_exact"),
        "missing_horizon_policy": _lookup(values, (("evaluation", "missing_horizon_policy"), ("factor", "missing_horizon_policy")), "nan"),
        "objective_horizon": _lookup(values, (("qualification", "objective_horizon"), ("factor", "objective_horizon")), None),
        "qualification_thresholds": thresholds,
        "qualification_comparison": _lookup(values, (("qualification", "qualification_comparison"), ("qualification", "strict"), ("factor", "qualification_comparison"), ("factor", "strict")), "strict"),
    }
    config = FactorConfig(**payload)
    if expected_name and config.name != expected_name:
        raise FactorConfigError(f"config factor.name {config.name!r} does not match {expected_name!r}")
    return config


def factor_config_identity(path: str | Path, *, expected_name: str | None = None) -> dict[str, str]:
    resolved = Path(path).resolve()
    config = load_factor_config(resolved, expected_name=expected_name)
    return {
        "config_sha256": sha256_file(resolved),
        "config_canonical_hash": config.config_canonical_hash,
    }


def resolve_factor_config_path(source_path: str | Path, config_path: str | Path | None = None) -> Path:
    if config_path:
        return Path(config_path).resolve()
    source = Path(source_path).resolve()
    if source.name == "factor.py":
        return source.parent / "config.ini"
    return source.with_suffix(".config.ini")


def factor_definition_config_mismatches(definition: FactorDefinition, config: FactorConfig) -> tuple[str, ...]:
    """Return deterministic mismatches between repeated source declarations and config."""
    checks: list[tuple[str, Any, Any]] = [
        ("name", definition.name, config.name),
        ("family", definition.family, config.family),
        ("universe_prefixes", definition.universe_prefixes, config.universe_prefixes),
        ("direction", definition.direction, config.direction),
        ("preprocessing", definition.preprocessing, config.preprocessing),
        ("neutralization", _as_plain(definition.neutralization), _as_plain(config.neutralization)),
        ("evaluation.horizons", definition.evaluation.horizons, config.horizons),
        ("evaluation.quantiles", definition.evaluation.quantiles, config.quantiles),
        ("evaluation.minimum_breadth", definition.evaluation.minimum_breadth, config.minimum_breadth),
        ("evaluation.tie_policy", definition.evaluation.tie_policy, config.tie_policy),
        ("evaluation.availability_fields", definition.evaluation.availability_fields, config.availability_fields),
    ]
    if definition.title:
        checks.append(("title", definition.title, config.title))
    optional_checks = (
        ("feature", definition.feature, config.feature),
        ("universe_mode", definition.universe_mode, config.universe_mode),
        ("universe_label", definition.universe_label, config.universe_label),
        ("start_date", definition.start_date, config.start_date),
        ("end_date", definition.end_date, config.end_date),
        ("read_lookback", definition.read_lookback, config.read_lookback),
        ("label_tail", definition.label_tail, config.label_tail),
        ("observation_time", definition.observation_time, config.observation_time),
        ("decision_time", definition.decision_time, config.decision_time),
        ("label_price", definition.label_price, config.label_price),
        ("objective_horizon", definition.objective_horizon, config.objective_horizon),
        ("qualification_thresholds", _as_plain(definition.qualification_thresholds), _as_plain(config.qualification_thresholds)),
        ("qualification_comparison", definition.qualification_comparison, config.qualification_comparison),
    )
    checks.extend((name, source, expected) for name, source, expected in optional_checks if source is not None)
    mismatches = [
        f"{name}: source={_as_plain(source)!r} config={_as_plain(expected)!r}"
        for name, source, expected in checks
        if _as_plain(source) != _as_plain(expected)
    ]
    return tuple(sorted(mismatches, key=str.casefold))


def assert_factor_definition_matches_config(definition: FactorDefinition, config: FactorConfig) -> None:
    mismatches = factor_definition_config_mismatches(definition, config)
    if mismatches:
        raise FactorConfigError("source/config mismatch: " + "; ".join(mismatches))


def bind_factor_definition(definition: FactorDefinition, config: FactorConfig) -> FactorDefinition:
    """Bind evaluator behavior to config after source declarations are checked."""
    assert_factor_definition_matches_config(definition, config)
    return replace(
        definition,
        name=config.name,
        title=config.title,
        family=config.family,
        universe_prefixes=config.universe_prefixes,
        direction=config.direction,
        preprocessing=config.preprocessing,
        neutralization=config.neutralization,
        evaluation=config.evaluation_spec(),
        feature=config.feature or definition.feature,
        universe_mode=config.universe_mode,
        universe_label=config.universe_label,
        start_date=config.start_date,
        end_date=config.end_date,
        read_lookback=config.read_lookback,
        label_tail=config.label_tail,
        observation_time=config.observation_time,
        decision_time=config.decision_time,
        label_price=config.label_price,
        objective_horizon=config.objective_horizon,
        qualification_thresholds=config.qualification_thresholds,
        qualification_comparison=config.qualification_comparison,
    )


__all__ = [
    "FACTOR_CONFIG_SCHEMA_VERSION",
    "FactorConfig",
    "FactorConfigError",
    "assert_factor_definition_matches_config",
    "bind_factor_definition",
    "factor_config_identity",
    "factor_definition_config_mismatches",
    "load_factor_config",
    "resolve_factor_config_path",
]
