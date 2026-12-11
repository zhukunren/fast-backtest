"""Shared factor configuration read contract; evaluation stays with its owner."""

from __future__ import annotations

import configparser
import json
import math
import re
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Mapping

from core.research_identity import stable_hash

FACTOR_CONFIG_SCHEMA_VERSION = "factor-config-v1"
_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,79}$")
_UNIVERSE_MODES = frozenset({"static_snapshot"})
_OBSERVATION_TIMES = frozenset({"open", "close", "before_close", "after_close"})
_DECISION_TIMES = frozenset({"same_open", "same_close", "next_open", "next_close"})
_LABEL_PRICES = frozenset({"open", "high", "low", "close", "adj_open", "adj_high", "adj_low", "adj_close"})
_THRESHOLD_KEYS = frozenset({"min_mean_rank_ic", "min_rank_ic_ir", "min_coverage", "min_mean_long_short"})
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


def _at_least_int(value: Any, *, field_name: str, minimum: int, default: int, error: str) -> int:
    result = _parse_int(value, field_name=field_name, default=default)
    if result is None or result < minimum:
        raise FactorConfigError(error)
    return result


def _choice(
    value: Any,
    *,
    field_name: str,
    choices: set[str] | frozenset[str],
    default: str = "",
    lowercase: bool = False,
    error: str = "",
) -> str:
    selected = _text(value, field_name=field_name) or default
    if lowercase:
        selected = selected.casefold()
    if selected not in choices:
        raise FactorConfigError(error or f"{field_name} is unsupported: {selected}")
    return selected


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
            str(key): _freeze(item) for key, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())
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
    for key, selected in raw.items():
        normalized_key = str(key).strip().casefold()
        if normalized_key not in _THRESHOLD_KEYS:
            raise FactorConfigError(f"{field_name} contains unsupported threshold: {key}")
        if selected is None or (isinstance(selected, str) and not selected.strip()):
            continue
        normalized[normalized_key] = _parse_float(selected, field_name=f"{field_name}.{normalized_key}")
    if "min_coverage" in normalized and not 0.0 <= normalized["min_coverage"] <= 1.0:
        raise FactorConfigError("qualification_thresholds.min_coverage must be in [0, 1]")
    return _freeze(normalized)


def plain_config_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): plain_config_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain_config_value(item) for item in value]
    return value


@dataclass(frozen=True, slots=True)
class FactorConfigData:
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
        universe_mode = _choice(
            self.universe_mode,
            field_name="universe_mode",
            choices=_UNIVERSE_MODES,
            lowercase=True,
            error="universe_mode must be static_snapshot",
        )
        object.__setattr__(self, "universe_mode", universe_mode)
        object.__setattr__(self, "universe_prefixes", _csv(self.universe_prefixes, field_name="universe_prefixes"))
        object.__setattr__(
            self, "universe_label", _text(self.universe_label, field_name="universe_label") or _DEFAULT_UNIVERSE_LABEL
        )
        start_date = _normal_date(self.start_date, field_name="start_date")
        end_date = _normal_date(self.end_date, field_name="end_date")
        if start_date and end_date and start_date > end_date:
            raise FactorConfigError("start_date must not be after end_date")
        object.__setattr__(self, "start_date", start_date)
        object.__setattr__(self, "end_date", end_date)
        read_lookback = _at_least_int(
            self.read_lookback,
            field_name="read_lookback",
            minimum=0,
            default=0,
            error="read_lookback must be non-negative",
        )
        object.__setattr__(self, "read_lookback", read_lookback)
        horizons = _csv(self.horizons, field_name="horizons")
        try:
            normalized_horizons = tuple(sorted({int(item) for item in horizons}))
        except ValueError as exc:
            raise FactorConfigError("horizons must contain positive integers") from exc
        if not normalized_horizons or any(item <= 0 for item in normalized_horizons):
            raise FactorConfigError("horizons must contain positive integers")
        object.__setattr__(self, "horizons", normalized_horizons)
        for field_name, choices in (
            ("observation_time", _OBSERVATION_TIMES),
            ("decision_time", _DECISION_TIMES),
            ("label_price", _LABEL_PRICES),
        ):
            value = _choice(getattr(self, field_name), field_name=field_name, choices=choices, lowercase=True)
            object.__setattr__(self, field_name, value)
        observation_phase = ("open", "before_close", "close", "after_close").index(self.observation_time)
        decision_phase = {"same_open": 0, "same_close": 2, "next_open": 4, "next_close": 6}[self.decision_time]
        if decision_phase < observation_phase:
            raise FactorConfigError("decision_time cannot precede observation_time")
        longest = max(normalized_horizons)
        required_tail = max(longest, self.label_target_offset(longest))
        label_tail = _at_least_int(
            self.label_tail,
            field_name="label_tail",
            minimum=required_tail,
            default=required_tail,
            error="label_tail must cover the maximum horizon from the decision time",
        )
        object.__setattr__(self, "label_tail", label_tail)
        quantiles = _at_least_int(
            self.quantiles, field_name="quantiles", minimum=2, default=5, error="quantiles must be at least 2"
        )
        minimum_breadth = _at_least_int(
            self.minimum_breadth,
            field_name="minimum_breadth",
            minimum=2,
            default=2,
            error="minimum_breadth must be at least 2",
        )
        object.__setattr__(self, "quantiles", quantiles)
        object.__setattr__(self, "minimum_breadth", minimum_breadth)
        direction = _parse_int(self.direction, field_name="direction", default=1)
        if direction not in {-1, 1}:
            raise FactorConfigError("direction must be -1 or 1")
        object.__setattr__(self, "direction", direction)
        preprocessing = _csv(self.preprocessing, field_name="preprocessing")
        object.__setattr__(self, "preprocessing", tuple(item.casefold() for item in preprocessing))
        neutralization = _mapping_value(self.neutralization, field_name="neutralization")
        rank_deficiency = str(neutralization.get("rank_deficiency", "nan")).casefold()
        if rank_deficiency not in {"nan", "zero", "allow"}:
            raise FactorConfigError("neutralization.rank_deficiency must be nan, zero, or allow")
        object.__setattr__(self, "neutralization", neutralization)
        tie_policy = _choice(
            self.tie_policy,
            field_name="tie_policy",
            choices={"average_rank_stable_bucket"},
            default="average_rank_stable_bucket",
            lowercase=True,
            error=f"unsupported tie_policy: {_text(self.tie_policy, field_name='tie_policy').casefold()}",
        )
        object.__setattr__(self, "tie_policy", tie_policy)
        object.__setattr__(
            self, "availability_fields", _csv(self.availability_fields, field_name="availability_fields")
        )
        missing_policy = _choice(
            self.missing_value_policy,
            field_name="missing_value_policy",
            choices={"drop", "nan", "error"},
            default="drop",
            error="missing_value_policy must be drop, nan, or error",
        )
        object.__setattr__(self, "missing_value_policy", missing_policy)
        object.__setattr__(self, "benchmark", _text(self.benchmark, field_name="benchmark"))
        exact_policy = _choice(
            self.exact_horizon_policy,
            field_name="exact_horizon_policy",
            choices={"calendar_exact"},
            default="calendar_exact",
            error="exact_horizon_policy must be calendar_exact",
        )
        missing_horizon_policy = _choice(
            self.missing_horizon_policy,
            field_name="missing_horizon_policy",
            choices={"nan", "error"},
            default="nan",
            error="missing_horizon_policy must be nan or error",
        )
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
            **{item.name: plain_config_value(getattr(self, item.name)) for item in fields(FactorConfigData)},
        }

    @property
    def label_entry_price(self) -> str:
        return self.decision_time.rsplit("_", 1)[1]

    @property
    def label_entry_offset(self) -> int:
        return int(self.decision_time.startswith("next_"))

    def label_target_offset(self, horizon: int) -> int:
        exit_after_open = self.label_price.removeprefix("adj_") != "open"
        same_session = self.label_entry_price == "open" and exit_after_open
        return self.label_entry_offset + horizon - int(same_session)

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
            "preprocessing": {"operations": self.preprocessing, "missing_value_policy": self.missing_value_policy},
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

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> "FactorConfigData":
        if not isinstance(payload, Mapping):
            raise FactorConfigError("factor config payload must be a mapping")
        flattened: dict[str, Any] = {}
        for key, value in payload.items():
            if isinstance(value, Mapping):
                for nested_key, nested_value in value.items():
                    flattened[str(nested_key).casefold()] = nested_value
            else:
                flattened[str(key).casefold()] = value
        allowed = {item.name for item in fields(cls)}
        unknown = sorted(set(flattened) - allowed, key=str.casefold)
        if unknown:
            raise FactorConfigError(f"unsupported factor config fields: {unknown}")
        comparison = flattened.get("qualification_comparison")
        if isinstance(comparison, bool):
            flattened["qualification_comparison"] = "strict" if comparison else "inclusive"
        return cls(**flattened)


_SECTION_ALLOWED: dict[str, frozenset[str]] = {
    "factor": frozenset(item.name for item in fields(FactorConfigData)) | _THRESHOLD_KEYS,
    "universe": frozenset({"universe_mode", "universe_prefixes", "universe_label"}),
    "window": frozenset({"start_date", "end_date", "read_lookback", "label_tail"}),
    "time": frozenset({"observation_time", "decision_time", "label_price"}),
    "evaluation": frozenset(
        {
            "horizons",
            "quantiles",
            "minimum_breadth",
            "direction",
            "preprocessing",
            "neutralization",
            "tie_policy",
            "availability_fields",
            "missing_value_policy",
            "benchmark",
            "exact_horizon_policy",
            "missing_horizon_policy",
        }
    ),
    "qualification": frozenset(
        {
            "objective_horizon",
            "qualification_thresholds",
            "qualification_comparison",
            "min_mean_rank_ic",
            "min_rank_ic_ir",
            "min_coverage",
            "min_mean_long_short",
        }
    ),
}


def _parser_values(path: Path) -> dict[str, dict[str, str]]:
    parser_kwargs = {"interpolation": None, "inline_comment_prefixes": ("#", ";")}
    parser = configparser.ConfigParser(**parser_kwargs, strict=True)
    duplicate_section_error: configparser.DuplicateSectionError | None = None
    try:
        with path.open("r", encoding="utf-8") as handle:
            parser.read_file(handle)
    except configparser.DuplicateSectionError as exc:
        # Parse a duplicate-section file once in diagnostic mode so an
        # obsolete field is reported as such. A duplicate section containing
        # only supported fields still fails closed below.
        diagnostic = configparser.ConfigParser(**parser_kwargs, strict=False)
        try:
            with path.open("r", encoding="utf-8") as handle:
                diagnostic.read_file(handle)
        except (OSError, UnicodeError, configparser.Error):
            raise FactorConfigError(f"cannot parse config.ini: {exc}") from exc
        parser = diagnostic
        duplicate_section_error = exc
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
    if duplicate_section_error is not None:
        raise FactorConfigError(f"cannot parse config.ini: {duplicate_section_error}") from duplicate_section_error
    return values


def load_factor_config(
    path: str | Path, *, expected_name: str | None = None, config_type: type[FactorConfigData] = FactorConfigData
) -> FactorConfigData:
    """Load and validate one factor-owned config.ini."""
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise FactorConfigError(f"missing config.ini: {resolved}")
    values = _parser_values(resolved)
    # Specific sections override [factor]; blank entries retain dataclass defaults.
    merged = {
        key: value
        for section in _SECTION_ALLOWED
        for key, value in values.get(section, {}).items()
        if str(value).strip()
    }
    name = merged.get("name", expected_name)
    if name is None:
        raise FactorConfigError("factor.name is required")
    thresholds = dict(_thresholds(merged.get("qualification_thresholds")))
    thresholds.update({key: merged[key] for key in _THRESHOLD_KEYS if key in merged})
    field_names = {item.name for item in fields(FactorConfigData)}
    payload = {key: value for key, value in merged.items() if key in field_names}
    payload.update(name=name, qualification_thresholds=thresholds)
    config = config_type(**payload)
    if expected_name and config.name != expected_name:
        raise FactorConfigError(f"config factor.name {config.name!r} does not match {expected_name!r}")
    return config


__all__ = [
    "FACTOR_CONFIG_SCHEMA_VERSION",
    "FactorConfigData",
    "FactorConfigError",
    "load_factor_config",
    "plain_config_value",
]
