"""Shared enums for the Engine V2 contract surface."""
from __future__ import annotations

from enum import Enum


class Frequency(str, Enum):
    DAILY = "daily"
    INTRADAY = "intraday"


class ExecutionTiming(str, Enum):
    NEXT_OPEN = "next_open"
    CLOSE = "close"
    CUSTOM = "custom"


class IntentSide(str, Enum):
    LONG = "long"
    SHORT = "short"
    EXIT_LONG = "exit_long"
    EXIT_SHORT = "exit_short"


class ExecutionSide(str, Enum):
    BUY = "buy"
    SELL = "sell"
    SHORT_SELL = "short_sell"
    BUY_TO_COVER = "buy_to_cover"


class OrderType(str, Enum):
    MARKET = "market"
    LIMIT = "limit"


class TimeInForce(str, Enum):
    DAY = "day"
    IOC = "ioc"
    FOK = "fok"
    GTC = "gtc"


class PositionSide(str, Enum):
    LONG = "long"
    SHORT = "short"
