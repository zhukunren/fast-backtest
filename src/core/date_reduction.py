"""Preserve the date reductions imported by frozen strategy sources."""

import sys

from core.numerics import date_reduction

sys.modules[__name__] = date_reduction
