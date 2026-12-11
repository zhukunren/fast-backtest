"""Preserve the numerical helpers imported by frozen strategy sources."""

import sys

from core.numerics import array_ops

sys.modules[__name__] = array_ops
