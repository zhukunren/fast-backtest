"""Classify NAV and drawdown observations against a resolved risk policy."""

from __future__ import annotations

from enum import Enum, auto

from strategies.spec import RiskControlSpec

DEFAULT_RISK_RATIOS = (1.0, 0.8, 0.5, 0.3)


class RiskState(Enum):
    """NAV risk threshold reached by the observation."""

    NORMAL = auto()
    REDUCE_80 = auto()
    REDUCE_50 = auto()
    CLEAR = auto()


class DrawdownState(Enum):
    """Drawdown risk threshold reached by the observation."""

    NORMAL = auto()
    WARNING = auto()
    DANGER = auto()
    LOCK = auto()


def _configured_ratios(config: object, field: str) -> tuple[float, float, float, float]:
    normal, warning, danger, terminal = (float(value) for value in getattr(config, field, DEFAULT_RISK_RATIOS))
    return normal, warning, danger, terminal


def risk_spec_from_config(config: object, *, enable_nv: bool, enable_dd: bool) -> RiskControlSpec:
    """Resolve legacy risk configuration attributes to the runtime policy."""
    return RiskControlSpec(
        enable_nv=enable_nv,
        enable_dd=enable_dd,
        warn_dd=float(getattr(config, "warn_dd", -0.10)),
        danger_dd=float(getattr(config, "danger_dd", -0.20)),
        lock_dd=float(getattr(config, "lock_dd", -0.30)),
        nv_warn=float(getattr(config, "nv_warn", 0.9)),
        nv_danger=float(getattr(config, "nv_danger", 0.8)),
        nv_clear=float(getattr(config, "nv_clear", 0.5)),
        nv_ratios=_configured_ratios(config, "nv_ratios"),
        dd_ratios=_configured_ratios(config, "dd_ratios"),
    )


def _nav_limit(nav: float, policy: RiskControlSpec) -> tuple[RiskState, float]:
    if not policy.enable_nv:
        return RiskState.NORMAL, 1.0
    normal, warning, danger, clear = policy.nv_ratios
    if nav < policy.nv_clear:
        return RiskState.CLEAR, clear
    if nav < policy.nv_danger:
        return RiskState.REDUCE_50, danger
    if nav < policy.nv_warn:
        return RiskState.REDUCE_80, warning
    return RiskState.NORMAL, normal


def _drawdown_limit(drawdown: float, policy: RiskControlSpec) -> tuple[DrawdownState, float]:
    if not policy.enable_dd:
        return DrawdownState.NORMAL, 1.0
    normal, warning, danger, lock = policy.dd_ratios
    if drawdown <= policy.lock_dd:
        return DrawdownState.LOCK, lock
    if drawdown <= policy.danger_dd:
        return DrawdownState.DANGER, danger
    if drawdown <= policy.warn_dd:
        return DrawdownState.WARNING, warning
    return DrawdownState.NORMAL, normal


def evaluate_risk_limits(
    policy: RiskControlSpec, *, nav: float, drawdown: float
) -> tuple[RiskState, float, DrawdownState, float]:
    """Return both states and their configured position limits."""
    nv_state, nv_ratio = _nav_limit(nav, policy)
    dd_state, dd_ratio = _drawdown_limit(drawdown, policy)
    return nv_state, nv_ratio, dd_state, dd_ratio
