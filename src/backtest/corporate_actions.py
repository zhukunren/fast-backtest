"""Once-per-run event schedule and account-owned gross dividend/share entitlements."""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from types import MappingProxyType

import pandas as pd

from core.exceptions import DataValidationError

_CENT = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class CorporateAction:
    event_id: str
    code: str
    record: str
    ex: str
    pay: str
    credit: str
    tradable: str
    cash: Decimal
    bonus: Decimal
    pay_at_open: bool

    def dividend(self, quantity: int) -> Decimal:
        return (quantity * self.cash).quantize(_CENT, rounding=ROUND_HALF_UP)

    def bonus_quantity(self, quantity: int) -> int:
        exact = quantity * self.bonus
        if exact != exact.to_integral_value():
            raise DataValidationError(f"fractional share entitlement needs custodian allocation: {self.event_id}")
        return int(exact)


def _date(value: object) -> str:
    date = pd.Timestamp(str(value))
    if pd.isna(date) or date.tzinfo is not None or date != date.normalize():
        raise DataValidationError(f"invalid corporate action date: {value!r}")
    return date.date().isoformat()


@dataclass(frozen=True, slots=True)
class CorporateActionSchedule:
    records: Mapping[str, tuple[CorporateAction, ...]]
    openings: Mapping[str, tuple[tuple[str, CorporateAction], ...]]
    dates_by_code: Mapping[str, frozenset[pd.Timestamp]]
    closing_payments: Mapping[str, tuple[CorporateAction, ...]]

    @classmethod
    def compile(
        cls, frame: pd.DataFrame, trade_days: Iterable[object], stock_codes: Iterable[str]
    ) -> CorporateActionSchedule | None:
        days = tuple(sorted({_date(x) for x in trade_days}))
        required = {
            "stock_code",
            "event_id",
            "available_at",
            "effective_from",
            "record_date",
            "ex_date",
            "pay_date",
            "share_credit_date",
            "share_trade_date",
            "cash_per_share",
            "bonus_per_share",
        }
        if required.difference(frame.columns):
            raise DataValidationError(f"corporate action dataset lacks {sorted(required.difference(frame.columns))}")
        if not days:
            return None
        calendar = set(days)
        records: dict[str, list[CorporateAction]] = defaultdict(list)
        openings: dict[str, list[tuple[str, CorporateAction]]] = defaultdict(list)
        closing_payments: dict[str, list[CorporateAction]] = defaultdict(list)
        eligible = frame.loc[frame.stock_code.isin(set(stock_codes))]
        unique: dict[str, CorporateAction] = {}
        for row in eligible.itertuples(index=False):
            visible = max(_date(row.available_at), _date(row.effective_from))
            if visible > days[-1]:
                continue
            record = _date(row.record_date)
            if record < days[0] or record > days[-1]:
                continue
            try:
                cash, bonus = Decimal(str(row.cash_per_share)), Decimal(str(row.bonus_per_share))
            except InvalidOperation as exc:
                raise DataValidationError("invalid corporate action rate") from exc
            if not all(x.is_finite() and x >= 0 for x in (cash, bonus)) or not (cash or bonus):
                raise DataValidationError("corporate action rates must be finite, nonnegative and nonzero in total")
            ex = _date(row.ex_date)
            event_id = str(row.event_id).strip()
            if pd.isna(row.event_id) or not event_id:
                raise DataValidationError("corporate action event_id is required")
            phase_value = getattr(row, "cash_available_phase", None)
            pay_phase = "after_close" if pd.isna(phase_value) else str(phase_value).strip()
            if pay_phase not in {"open", "after_close"}:
                raise DataValidationError(f"unknown cash availability phase: {event_id}")
            event = CorporateAction(
                event_id,
                str(row.stock_code),
                record,
                ex,
                _date(row.pay_date) if cash else ex,
                _date(row.share_credit_date) if bonus else ex,
                _date(row.share_trade_date) if bonus else ex,
                cash,
                bonus,
                pay_phase == "open",
            )
            if not (visible <= record < ex <= event.pay and ex <= event.credit <= event.tradable):
                raise DataValidationError(f"unconfirmed or out-of-order corporate action: {event_id}")
            if event_id in unique and unique[event_id] != event:
                raise DataValidationError(f"conflicting implementation terms: {event_id}")
            unique[event_id] = event
        for event in sorted(unique.values(), key=lambda item: (item.record, item.code, item.event_id)):
            if event.record not in calendar:
                raise DataValidationError(f"corporate action record date missing from trading calendar: {event.record}")
            records[event.record].append(event)
            phases = [("ex", event.ex)]
            if event.cash:
                phases.append(("pay", event.pay))
            if event.bonus:
                phases.extend((("credit", event.credit), ("tradable", event.tradable)))
            for phase, date in phases:
                pos = bisect_left(days, date)
                if pos < len(days):
                    if phase == "pay" and days[pos] == date and not event.pay_at_open:
                        closing_payments[date].append(event)
                    else:
                        openings[days[pos]].append((phase, event))
        if not records:
            return None
        dates_by_code: dict[str, set[pd.Timestamp]] = defaultdict(set)
        for day, items in records.items():
            for item in items:
                dates_by_code[item.code].add(pd.Timestamp(day))
        for day, phases_on_day in openings.items():
            for _, item in phases_on_day:
                dates_by_code[item.code].add(pd.Timestamp(day))
        for day, items in closing_payments.items():
            for item in items:
                dates_by_code[item.code].add(pd.Timestamp(day))
        return cls(
            MappingProxyType({k: tuple(v) for k, v in records.items()}),
            MappingProxyType({k: tuple(v) for k, v in openings.items()}),
            MappingProxyType({code: frozenset(dates) for code, dates in dates_by_code.items()}),
            MappingProxyType({k: tuple(v) for k, v in closing_payments.items()}),
        )


@dataclass(slots=True)
class CorporateActionAccount:
    schedule: CorporateActionSchedule
    registered: dict[str, int] = field(default_factory=dict)
    locked: dict[str, int] = field(default_factory=dict)
    pending_credit: dict[str, int] = field(default_factory=dict)
    receivable: Decimal = Decimal(0)
    journal: list[dict] = field(default_factory=list)
    _last_open: str = ""
    _last_close: str = ""

    def close_day(self, date: str, quantity: Callable[[str], int]) -> float:
        if date == self._last_close:
            return 0.0
        if date < self._last_close:
            raise DataValidationError("corporate action account dates must increase")
        payment = Decimal(0)
        for event in self.schedule.closing_payments.get(date, ()):
            shares = self.registered.get(event.event_id, 0)
            if shares:
                cash = event.dividend(shares)
                self.receivable -= cash
                payment += cash
                self._record(date, event, "pay", shares, cash=cash)
        for event in self.schedule.records.get(date, ()):
            shares = quantity(event.code)
            if shares:
                event.bonus_quantity(shares)
                self.registered[event.event_id] = shares
                self._record(date, event, "register", shares)
        self._last_close = date
        return float(payment)

    def open_day(self, date: str, add_bonus: Callable[[CorporateAction, int], None]) -> float:
        if date == self._last_open:
            return 0.0
        if date < self._last_open:
            raise DataValidationError("corporate action account dates must increase")
        payment = Decimal(0)
        for phase, event in self.schedule.openings.get(date, ()):
            shares = self.registered.get(event.event_id, 0)
            if not shares:
                continue
            cash = event.dividend(shares)
            bonus = event.bonus_quantity(shares)
            if phase == "ex":
                add_bonus(event, bonus)
                self.receivable += cash
                self.locked[event.code] = self.locked.get(event.code, 0) + bonus
                self.pending_credit[event.code] = self.pending_credit.get(event.code, 0) + bonus
            elif phase == "pay":
                self.receivable -= cash
                payment += cash
            elif phase == "credit":
                self.pending_credit[event.code] -= bonus
            elif phase == "tradable":
                self.locked[event.code] -= bonus
            self._record(date, event, phase, shares, bonus=bonus, cash=cash)
        self._last_open = date
        return float(payment)

    def _record(self, date, event, phase, shares, *, bonus=0, cash=Decimal(0)):
        self.journal.append(
            {
                "trade_date": date,
                "event_id": event.event_id,
                "stock_code": event.code,
                "phase": phase,
                "registered_qty": shares,
                "bonus_qty": bonus if phase == "ex" else 0,
                "credited_qty": bonus if phase == "credit" else 0,
                "unlocked_qty": bonus if phase == "tradable" else 0,
                "dividend_income": float(cash) if phase == "ex" else 0.0,
                "cash_paid": float(cash) if phase == "pay" else 0.0,
            }
        )
