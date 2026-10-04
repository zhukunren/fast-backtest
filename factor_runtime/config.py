"""Factor-owned binding of the shared configuration read contract."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from core.factor_config import FACTOR_CONFIG_SCHEMA_VERSION, FactorConfigData, FactorConfigError
from core.factor_config import load_factor_config as _load_factor_config
from core.factor_config import plain_config_value as _as_plain
from core.research_identity import sha256_file

from .contracts import FactorDefinition, FactorEvaluationSpec


class FactorConfig(FactorConfigData):
    __slots__ = ()

    def evaluation_spec(self) -> FactorEvaluationSpec:
        return FactorEvaluationSpec(
            horizons=self.horizons,
            quantiles=self.quantiles,
            minimum_breadth=self.minimum_breadth,
            tie_policy=self.tie_policy,
            availability_fields=self.availability_fields,
        )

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


def load_factor_config(path: str | Path, *, expected_name: str | None = None) -> FactorConfig:
    return _load_factor_config(path, expected_name=expected_name, config_type=FactorConfig)


def factor_config_identity(path: str | Path, *, expected_name: str | None = None) -> dict[str, str]:
    resolved = Path(path).resolve()
    config = load_factor_config(resolved, expected_name=expected_name)
    return {"config_sha256": sha256_file(resolved), "config_canonical_hash": config.config_canonical_hash}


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
        (
            "qualification_thresholds",
            _as_plain(definition.qualification_thresholds),
            _as_plain(config.qualification_thresholds),
        ),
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
