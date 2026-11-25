"""The single declarative contract for framework-owned cross-sectional operations."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from numbers import Integral

from .authoring.fields import is_reserved_field
from .cross_section_policy import CrossSectionSampleSpec, cross_section_groups, validate_rank_policy

_COMMON_FIELDS = frozenset({"source_col", "output_col", "method", "group_by", "sample", "min_samples"})
_METHOD_FIELDS = {
    "rank": {"pct_col", "count_col", "rank_method", "ascending", "denominator"},
    "mean": {"weight_col", "denominator"},
    "sum": {"weight_col"},
    "std": {"ddof"},
    "median": set(),
    "count": set(),
    "min": set(),
    "max": set(),
    "winsorize": {"lower_quantile", "upper_quantile"},
    "zscore": {"ddof"},
    "winsorized_zscore": {"lower_quantile", "upper_quantile", "ddof"},
    "neutralize": {"weight_col", "exposure_cols", "categorical_exposure_cols", "rank_deficiency", "fit_intercept"},
}
METHODS = frozenset(_METHOD_FIELDS)


@dataclass(frozen=True, slots=True)
class CrossSectionSpec:
    source_col: str
    output_col: str
    method: str
    pct_col: str = ""
    count_col: str = ""
    group_by: tuple[str, ...] = ()
    sample: CrossSectionSampleSpec = field(default_factory=CrossSectionSampleSpec)
    rank_method: str = "average"
    ascending: bool = False
    denominator: str = "valid"
    ddof: int = 0
    lower_quantile: float = 0.01
    upper_quantile: float = 0.99
    weight_col: str = ""
    exposure_cols: tuple[str, ...] = ()
    categorical_exposure_cols: tuple[str, ...] = ()
    min_samples: int | None = None
    rank_deficiency: str = "nan"
    fit_intercept: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "sample", CrossSectionSampleSpec.from_value(self.sample))
        object.__setattr__(self, "group_by", cross_section_groups(self.group_by))
        self._normalize_columns()
        if self.method not in METHODS or not self.source_col:
            raise ValueError("cross_section_specs requires a source_col and a supported method")
        method_fields = _METHOD_FIELDS[self.method]
        self._validate_outputs(method_fields)
        self._validate_statistical_options(method_fields)
        self._validate_exposures(method_fields)

    def _normalize_columns(self) -> None:
        for name in ("source_col", "output_col", "pct_col", "count_col", "weight_col"):
            value = getattr(self, name)
            if not isinstance(value, str):
                raise ValueError(f"cross-section {name} must be a column name")
            object.__setattr__(self, name, value.strip())
        for name in ("exposure_cols", "categorical_exposure_cols"):
            value = getattr(self, name)
            if not isinstance(value, (list, tuple)) or any(
                not isinstance(col, str) or not col.strip() for col in value
            ):
                raise ValueError(f"cross-section {name} must contain column names")
            if len(set(value)) != len(value):
                raise ValueError(f"duplicate {name}")
            object.__setattr__(self, name, tuple(value))

    def _validate_outputs(self, method_fields: set[str]) -> None:
        outputs = self.output_names
        if not outputs:
            raise ValueError("cross-section operation must declare an output")
        if "pct_col" not in method_fields and (not self.output_col or self.pct_col or self.count_col):
            raise ValueError("pct_col/count_col and an omitted output_col are only valid for rank")
        if len({name.casefold() for name in outputs}) != len(outputs):
            raise ValueError("cross-section outputs must be distinct")
        if any(is_reserved_field(name) for name in outputs):
            raise ValueError("cross-section outputs cannot use framework-owned names")
        if set(outputs).intersection(self.input_names):
            raise ValueError("cross-section outputs cannot overwrite their inputs")

    def _validate_statistical_options(self, method_fields: set[str]) -> None:
        if not isinstance(self.ascending, bool) or not isinstance(self.fit_intercept, bool):
            raise ValueError("ascending and fit_intercept must be bool")
        if isinstance(self.ddof, bool) or not isinstance(self.ddof, Integral) or self.ddof < 0:
            raise ValueError("ddof must be a non-negative integer")
        if self.ddof and "ddof" not in method_fields:
            raise ValueError("ddof applies only to standard deviations and z-scores")
        if not 0 <= self.lower_quantile < self.upper_quantile <= 1:
            raise ValueError("cross-section quantiles must satisfy 0 <= lower < upper <= 1")
        if "lower_quantile" not in method_fields and (self.lower_quantile, self.upper_quantile) != (0.01, 0.99):
            raise ValueError("quantile bounds apply only to winsorization")
        if "ascending" not in method_fields and self.ascending:
            raise ValueError("ascending applies only to rank")
        if "rank_method" in method_fields:
            validate_rank_policy(self.rank_method, self.denominator)
        elif self.rank_method != "average":
            raise ValueError("rank_method applies only to rank")
        if self.denominator not in {"valid", "population", "weight_sum"}:
            raise ValueError("denominator must be valid, population or weight_sum")
        if "denominator" not in method_fields and self.denominator != "valid":
            raise ValueError("denominator applies only to rank percentiles and means")
        if self.weight_col and "weight_col" not in method_fields:
            raise ValueError("weight_col applies only to mean, sum and neutralize")
        if self.method == "mean" and bool(self.weight_col) != (self.denominator == "weight_sum"):
            raise ValueError("weighted mean requires weight_col and denominator=weight_sum")
        if self.min_samples is not None and (
            isinstance(self.min_samples, bool) or not isinstance(self.min_samples, Integral) or self.min_samples < 1
        ):
            raise ValueError("min_samples must be a positive integer")

    def _validate_exposures(self, method_fields: set[str]) -> None:
        if self.rank_deficiency not in {"allow", "nan", "error"}:
            raise ValueError("rank_deficiency must be allow, nan or error")
        exposures = (*self.exposure_cols, *self.categorical_exposure_cols)
        if (
            len(set(exposures)) != len(exposures)
            or self.source_col in exposures
            or (self.weight_col and self.weight_col in exposures)
        ):
            raise ValueError("source, weight and numeric/categorical exposure columns must be distinct")
        if "exposure_cols" in method_fields:
            if not exposures:
                raise ValueError("neutralize requires numeric or categorical exposure columns")
            if not self.sample.finite_only:
                raise ValueError("neutralize requires sample.finite_only=True")
        elif exposures or self.rank_deficiency != "nan" or not self.fit_intercept:
            raise ValueError("regression options apply only to neutralize")

    @property
    def output_names(self) -> tuple[str, ...]:
        return tuple(name for name in (self.output_col, self.pct_col, self.count_col) if name)

    @property
    def input_names(self) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                name
                for name in (
                    self.source_col,
                    *self.group_by,
                    *self.exposure_cols,
                    *self.categorical_exposure_cols,
                    self.weight_col,
                    self.sample.mask_col,
                )
                if name
            )
        )

    @classmethod
    def from_value(cls, value: object, *, index: int = 0) -> CrossSectionSpec:
        if isinstance(value, cls):
            return value
        if not isinstance(value, Mapping):
            raise ValueError(f"cross_section_specs[{index}] must be a mapping")
        allowed = _COMMON_FIELDS | _METHOD_FIELDS.get(value.get("method"), set())
        unknown = set(value) - allowed
        if unknown:
            raise ValueError(f"unknown cross_section_specs fields: {sorted(unknown, key=str.casefold)}")
        raw = dict(value)
        raw.setdefault("output_col", "")
        return cls(**raw)

    def to_dict(self) -> dict:
        allowed = _COMMON_FIELDS | _METHOD_FIELDS[self.method]
        result = {name: getattr(self, name) for name in self.__dataclass_fields__ if name in allowed}
        result["sample"] = self.sample.to_dict()
        for name in ("group_by", "exposure_cols", "categorical_exposure_cols"):
            if name in result:
                result[name] = list(result[name])
        return result


def parse_cross_section_specs(raw: object) -> tuple[CrossSectionSpec, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, (tuple, list)):
        raise ValueError("cross_section_specs must be a sequence")
    specs = tuple(CrossSectionSpec.from_value(value, index=index) for index, value in enumerate(raw))
    names = [name.casefold() for spec in specs for name in spec.output_names]
    if len(set(names)) != len(names):
        raise ValueError("cross_section_specs output names must be unique")
    return specs
