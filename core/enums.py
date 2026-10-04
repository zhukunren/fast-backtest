"""
Core enums for type-safe primitive values.

Replaces string literals for run_mode, engine_id, and status values
throughout the codebase to reduce primitive obsession and improve type safety.
"""

from __future__ import annotations

from enum import Enum


def normalize_portfolio_engine(value: object) -> str:
    """Normalize a configured portfolio engine identifier."""

    return str(value or "").strip().lower() or EngineId.LEGACY.value


class RunMode(str, Enum):
    """Backtest run modes."""

    CURVE = "curve"
    ASSESS = "assess"
    SINGLE = "single"

    def __str__(self) -> str:
        return self.value


class EngineId(str, Enum):
    """Portfolio engine identifiers."""

    LEGACY = "legacy"
    SLOT = "slot"
    SLOT_BROKER = "slot_broker"
    BROKER = "broker"
    FIXED_REBALANCE = "fixed_rebalance"
    TARGET_WEIGHT = "target_weight"

    def __str__(self) -> str:
        return self.value


class ExecutionStatus(str, Enum):
    """Backtest execution status."""

    COMPLETED = "completed"
    FAILED = "failed"
    RUNNING = "running"
    PENDING = "pending"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"

    def __str__(self) -> str:
        return self.value


class CacheStatus(str, Enum):
    """Strategy cache status."""

    VALID = "valid"
    INVALID = "invalid"
    MISSING = "missing"
    FAILED = "failed"
    VERIFIED = "verified"
    STALE = "stale"

    def __str__(self) -> str:
        return self.value


class HealthStatus(str, Enum):
    """Health check status."""

    OK = "ok"
    ERROR = "error"
    WARNING = "warning"

    def __str__(self) -> str:
        return self.value


class CheckStatus(str, Enum):
    """Validation check status."""

    PASS = "pass"
    FAIL = "fail"
    SKIPPED = "skipped"
    WARN = "warn"
    MISSING = "missing"

    def __str__(self) -> str:
        return self.value


class OrderStatus(str, Enum):
    """Order execution status."""

    FILLED = "filled"
    REJECTED = "rejected"
    PENDING = "pending"

    def __str__(self) -> str:
        return self.value


class AuditStatus(str, Enum):
    """Research audit status."""

    PASS = "pass"
    FAIL = "fail"
    WARN = "warn"
    MISSING = "missing"

    def __str__(self) -> str:
        return self.value


class MeasurementStatus(str, Enum):
    """Performance measurement status."""

    MEASURED = "measured"
    UNMEASURED = "unmeasured"
    FAILED = "failed"

    def __str__(self) -> str:
        return self.value


class MetaStatus(str, Enum):
    """Strategy metadata validation status."""

    OK = "ok"
    MISSING = "missing"
    INVALID = "invalid"

    def __str__(self) -> str:
        return self.value


class ConstraintStatus(str, Enum):
    """Experiment constraint status."""

    PASSED = "passed"
    UNMET = "unmet"
    INVALID = "invalid"

    def __str__(self) -> str:
        return self.value


class CandidateStatus(str, Enum):
    """Experiment candidate status."""

    EVALUATED = "evaluated"
    INVALID = "invalid"
    FAILED = "failed"

    def __str__(self) -> str:
        return self.value


class ValidationStatus(str, Enum):
    """External validation status."""

    DEFERRED_EXTERNAL_DATA = "deferred_external_data"
    COMPLETED = "completed"
    FAILED = "failed"

    def __str__(self) -> str:
        return self.value


__all__ = [
    "AuditStatus",
    "CacheStatus",
    "CandidateStatus",
    "CheckStatus",
    "ConstraintStatus",
    "EngineId",
    "ExecutionStatus",
    "HealthStatus",
    "MeasurementStatus",
    "MetaStatus",
    "normalize_portfolio_engine",
    "OrderStatus",
    "RunMode",
    "ValidationStatus",
]
