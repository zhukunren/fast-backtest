"""Minimal ranking kernel for Engine V3 fixture research."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from engine_v3.api import StrategyIR
from engine_v3.data import TabularPanel

from .expression import evaluate_expression


def _normalize_date_key(value: str) -> str:
    return "".join(ch for ch in str(value or "").strip() if ch.isdigit())


def _within_window(trade_date: str, start_date: str, end_date: str) -> bool:
    trade_key = _normalize_date_key(trade_date)
    start_key = _normalize_date_key(start_date)
    end_key = _normalize_date_key(end_date)
    if not trade_key:
        return False
    if start_key and trade_key < start_key:
        return False
    if end_key and trade_key > end_key:
        return False
    return True


@dataclass(frozen=True, slots=True)
class RankingDay:
    trade_date: str
    candidate_count: int
    passed_count: int
    selected_count: int
    day_return: float
    top_stock_codes: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["top_stock_codes"] = list(self.top_stock_codes)
        return payload


@dataclass(frozen=True, slots=True)
class RankingTrace:
    strategy_id: str
    forward_return_field: str
    trade_dates: tuple[str, ...]
    days: tuple[RankingDay, ...]
    total_candidate_count: int
    total_passed_count: int
    total_selected_count: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "strategy_id": self.strategy_id,
            "forward_return_field": self.forward_return_field,
            "trade_dates": list(self.trade_dates),
            "days": [day.as_dict() for day in self.days],
            "total_candidate_count": self.total_candidate_count,
            "total_passed_count": self.total_passed_count,
            "total_selected_count": self.total_selected_count,
        }


def run_fixture_ranking(
    panel: TabularPanel,
    strategy_ir: StrategyIR,
    *,
    start_date: str,
    end_date: str,
    forward_return_field: str = "next_ret_1",
) -> RankingTrace:
    days: list[RankingDay] = []
    trade_dates: list[str] = []
    total_candidate_count = 0
    total_passed_count = 0
    total_selected_count = 0

    for trade_date, day_rows in panel.iter_days():
        if not _within_window(trade_date, start_date, end_date):
            continue
        candidate_count = len(day_rows)
        passed_rows: list[dict[str, Any]] = []
        for row in day_rows:
            passed = True
            for expression in strategy_ir.filter_expressions:
                if not bool(evaluate_expression(expression, row)):
                    passed = False
                    break
            if not passed:
                continue
            score = float(evaluate_expression(strategy_ir.score_expression, row))
            enriched = dict(row)
            enriched["score"] = score
            passed_rows.append(enriched)

        passed_rows.sort(key=lambda row: (-float(row["score"]), str(row.get(panel.asset_field) or "")))
        selected_rows = passed_rows[: strategy_ir.top_k]
        if selected_rows:
            try:
                day_return = sum(float(row[forward_return_field]) for row in selected_rows) / len(selected_rows)
            except KeyError as exc:
                raise ValueError(
                    f"dataset {panel.dataset_id} is missing forward return field: {forward_return_field}"
                ) from exc
        else:
            day_return = 0.0

        day = RankingDay(
            trade_date=trade_date,
            candidate_count=candidate_count,
            passed_count=len(passed_rows),
            selected_count=len(selected_rows),
            day_return=day_return,
            top_stock_codes=tuple(str(row.get(panel.asset_field) or "") for row in selected_rows),
        )
        days.append(day)
        trade_dates.append(trade_date)
        total_candidate_count += candidate_count
        total_passed_count += len(passed_rows)
        total_selected_count += len(selected_rows)

    return RankingTrace(
        strategy_id=strategy_ir.strategy_id,
        forward_return_field=forward_return_field,
        trade_dates=tuple(trade_dates),
        days=tuple(days),
        total_candidate_count=total_candidate_count,
        total_passed_count=total_passed_count,
        total_selected_count=total_selected_count,
    )
