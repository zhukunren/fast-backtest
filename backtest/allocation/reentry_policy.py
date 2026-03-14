"""
Empty-slot reentry policy for legacy/slot trade segment allocation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from core.constants import COL_STOCK_CODE
from core.normalizers import is_empty_value


def _build_slot_groups(num_j: int, num_i: int) -> tuple[int, ...]:
    groups: list[int] = []
    for j in range(1, num_j + 1):
        groups.extend([j] * num_i)
    return tuple(groups)


@dataclass
class EmptyReentryController:
    mode: str
    num_j: int
    num_i: int
    _slot_groups: tuple[int, ...] = field(init=False, repr=False)
    _idle_ready: bool = field(default=False, init=False, repr=False)
    _ramp_start_day_idx: int | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        mode = str(self.mode or "").strip().lower() or "fill_all"
        self.mode = mode if mode in {"fill_all", "staggered"} else "fill_all"
        self._slot_groups = _build_slot_groups(int(self.num_j), int(self.num_i))

    def eligible_open_slots(
        self,
        *,
        day_idx: int,
        signals_present: bool,
        slots_to_process: Sequence[int],
        rows_list: Sequence[list[dict]],
    ) -> set[int]:
        slots = sorted(int(slot_idx) for slot_idx in slots_to_process)
        if not slots:
            return set()
        if self.mode == "fill_all":
            return set(slots)

        all_empty_available = self._all_slots_empty_available(slots, rows_list)

        if self._ramp_start_day_idx is None:
            if all_empty_available:
                self._idle_ready = True
            if self._idle_ready and signals_present:
                self._ramp_start_day_idx = day_idx
                self._idle_ready = False
                return {slot_idx for slot_idx in slots if self._slot_groups[slot_idx] <= 1}
            return set(slots)

        release_level = min(day_idx - self._ramp_start_day_idx + 1, self.num_j)
        eligible = {slot_idx for slot_idx in slots if self._slot_groups[slot_idx] <= release_level}
        if release_level >= self.num_j:
            self._ramp_start_day_idx = None
            self._idle_ready = all_empty_available and not signals_present
        return eligible

    def _all_slots_empty_available(self, slots: Sequence[int], rows_list: Sequence[list[dict]]) -> bool:
        if len(slots) != len(self._slot_groups):
            return False
        return all(is_empty_value(rows_list[slot_idx][-1].get(COL_STOCK_CODE)) for slot_idx in slots)


__all__ = ["EmptyReentryController"]
