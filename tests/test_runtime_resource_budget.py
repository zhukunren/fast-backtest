from __future__ import annotations

import pytest

from app.runtime_host import ResourceBudgetError
from app.runtime_request import ResourceRequest
from app.runtime_resources import ResourceBudget


def test_resource_expansion_counts_resident_memory_without_double_counting() -> None:
    budget = ResourceBudget(memory_bytes=100, cpu_tokens=2)
    reservation = budget.reserve(
        ResourceRequest(memory_bytes=40, cpu_tokens=1), run_id="resident-expansion",
    )
    hold = reservation.promote(key="snapshot", memory_bytes=30)
    assert hold is not None
    before = budget.snapshot()

    with pytest.raises(ResourceBudgetError, match="available_memory=60"):
        reservation.expand(memory_bytes=61, cpu_tokens=1)
    assert budget.snapshot() == before
    assert reservation.memory_bytes == 10
    assert reservation.cpu_tokens == 1

    reservation.expand(memory_bytes=60, cpu_tokens=1)
    full = budget.snapshot()
    assert full.active_memory_bytes == 70
    assert full.resident_memory_bytes == 30
    assert full.used_memory_bytes == 100
    assert full.available_memory_bytes == 0
    assert full.active_cpu_tokens == 2

    reservation.release()
    assert budget.snapshot().active_memory_bytes == 0
    assert budget.snapshot().resident_memory_bytes == 30
    assert budget.snapshot().active_cpu_tokens == 0
    hold.release()
    assert budget.snapshot().used_memory_bytes == 0
