from __future__ import annotations

from core.exceptions import DataValidationError


VALID_FORCE_CLOSE_MODES = ("mark_to_market", "tradable_only", "force")


def resolve_force_close_mode(cfg, *, default: str = "force") -> str:
    """Resolve the canonical portfolio window-end mode.

    Lightweight callers may explicitly rely on the historical ``force``
    default when they do not carry a full loaded portfolio config.  Values
    that are supplied, however, must use one of the canonical mode names.
    """
    portfolio = getattr(cfg, "portfolio", None)
    raw = getattr(portfolio, "force_close_mode", None)
    mode = str(raw if raw is not None else default).strip().lower()
    if mode not in VALID_FORCE_CLOSE_MODES:
        expected = "/".join(VALID_FORCE_CLOSE_MODES)
        raise DataValidationError(f"portfolio.force_close_mode invalid: {mode!r} (expected {expected})")
    return mode


__all__ = ["VALID_FORCE_CLOSE_MODES", "resolve_force_close_mode"]
