from __future__ import annotations

from core.exceptions import DataValidationError


MARK_TO_MARKET_MODE = "mark_to_market"
VALID_FORCE_CLOSE_MODES = (MARK_TO_MARKET_MODE,)


def resolve_force_close_mode(cfg, *, default: str = MARK_TO_MARKET_MODE) -> str:
    """Validate the compatibility setting for the single terminal mark mode."""
    portfolio = getattr(cfg, "portfolio", None)
    raw = getattr(portfolio, "force_close_mode", None)
    mode = str(raw if raw is not None else default).strip().lower() or MARK_TO_MARKET_MODE
    if mode not in VALID_FORCE_CLOSE_MODES:
        expected = "/".join(VALID_FORCE_CLOSE_MODES)
        raise DataValidationError(f"portfolio.force_close_mode invalid: {mode!r} (expected {expected})")
    return MARK_TO_MARKET_MODE


__all__ = ["MARK_TO_MARKET_MODE", "VALID_FORCE_CLOSE_MODES", "resolve_force_close_mode"]
