"""Public detached account DTOs; never transport a broker or callable."""

from dataclasses import asdict, dataclass
from types import MappingProxyType

import pandas as pd

from .frame_codec import frame_payload, received_frame

_MAPPINGS = (
    "previous_weights",
    "parameters",
    "actual_weights",
    "last_target_weights",
    "positions",
    "sellable_quantities",
    "average_costs",
    "mark_prices",
)


@dataclass(frozen=True)
class PublicPortfolioPolicy:
    max_gross_exposure: float
    cash_buffer: float
    max_single_weight: float
    max_positions: int
    max_turnover: float | None

    def to_dict(self):
        return asdict(self)


class TargetWeightContext:
    def __init__(self, payload):
        self.trade_date = pd.Timestamp(payload["trade_date"])
        self.execution_date = None if payload["execution_date"] is None else pd.Timestamp(payload["execution_date"])
        self.cash, self.equity = payload["cash"], payload["equity"]
        self._market_slice = received_frame(payload["market_slice"])
        for name in _MAPPINGS:
            setattr(self, name, MappingProxyType(dict(payload[name])))
        self.policy = None if payload["policy"] is None else PublicPortfolioPolicy(**payload["policy"])
        self.execution_feedback = tuple(MappingProxyType(dict(item)) for item in payload["execution_feedback"])

    @property
    def market_slice(self):
        return self._market_slice.copy(deep=True)

    @property
    def decision_date(self):
        return self.trade_date

    @property
    def as_of(self):
        return self.trade_date


def context_payload(context):
    return {
        "trade_date": context.trade_date.isoformat(),
        "execution_date": None if context.execution_date is None else context.execution_date.isoformat(),
        "cash": context.cash,
        "equity": context.equity,
        "market_slice": frame_payload(context.market_slice),
        "policy": None if context.policy is None else context.policy.to_dict(),
        **{name: dict(getattr(context, name)) for name in _MAPPINGS},
        "execution_feedback": [dict(item) for item in context.execution_feedback],
    }
