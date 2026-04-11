"""Research execution surface for Engine V3."""
from .engine import FixtureResearchEngine
from .expression import UnsafeExpressionError, evaluate_expression

__all__ = [
    "FixtureResearchEngine",
    "UnsafeExpressionError",
    "evaluate_expression",
]

