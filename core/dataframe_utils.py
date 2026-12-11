"""Preserve the DataFrame helpers imported by frozen strategy sources."""

import sys

from core.frames import utils

sys.modules[__name__] = utils
