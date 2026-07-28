from __future__ import annotations

import os

import pytest

from strategies.spec import get_strategy_spec
from strategies.api import load_strategy


pytestmark = pytest.mark.unit

MODULE = "strategy_library.validated.codex_volatility_squeeze_reversal_2x2"
PARAM_ENV = "CVSR_SQUEEZE_QUANTILE"


def test_strategy_reload_refreshes_and_records_runtime_parameters() -> None:
    original = os.environ.get(PARAM_ENV)
    try:
        os.environ[PARAM_ENV] = "0.11"
        first = load_strategy(MODULE, reload_module=True)
        first_spec = get_strategy_spec(module=first)

        os.environ[PARAM_ENV] = "0.77"
        second = load_strategy(MODULE, reload_module=True)
        second_spec = get_strategy_spec(module=second)

        assert first_spec.runtime_parameters["squeeze_quantile"] == pytest.approx(0.11)
        assert second_spec.runtime_parameters["squeeze_quantile"] == pytest.approx(0.77)
        assert second_spec.to_dict()["runtime_parameters"]["squeeze_quantile"] == pytest.approx(0.77)
    finally:
        if original is None:
            os.environ.pop(PARAM_ENV, None)
        else:
            os.environ[PARAM_ENV] = original
        load_strategy(MODULE, reload_module=True)
