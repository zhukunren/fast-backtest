from __future__ import annotations

import numpy as np
import pytest
from types import SimpleNamespace

from backtest.engine_batch import _validate_panel_context
from core.panel_contracts import DecisionBatch, FeatureBatch, SignalBatch
from core.exceptions import ConfigurationError
from strategies.migration_contracts import DecisionProgram, FeaturePlan


pytestmark = pytest.mark.unit


def test_feature_plan_and_decision_program_are_typed_and_read_only() -> None:
    feature = FeaturePlan("web/strategy_library/demo/strategy.py", lambda _panel: FeatureBatch({}))
    program = DecisionProgram(
        "web/strategy_library/demo/strategy.py",
        lambda _panel: SignalBatch(
            buy_raw=np.array([True]),
            sell_raw=np.array([False]),
            columns={},
        ),
    )

    assert feature.to_dict() == {
        "owner": "web/strategy_library/demo/strategy.py",
        "contract": "feature_plan_v1",
    }
    assert program.to_dict() == {
        "owner": "web/strategy_library/demo/strategy.py",
        "contract": "decision_program_v1",
    }
    with pytest.raises(AttributeError):
        program.__dict__


def test_decision_batch_coerces_boolean_masks() -> None:
    batch = DecisionBatch(
        buy_raw=np.array([1, 0], dtype=np.int8),
        sell_raw=np.array([0, 1], dtype=np.int8),
        columns={},
    )

    assert batch.buy_raw.dtype == np.dtype(bool)
    assert batch.sell_raw.dtype == np.dtype(bool)
    assert not batch.buy_raw.flags.writeable
    assert not batch.sell_raw.flags.writeable


def test_web_batch_context_rejects_missing_typed_contract_without_fallback() -> None:
    strategy = SimpleNamespace(
        STRATEGY_META={"execution_mode": "panel"},
        compute_features=lambda _panel: FeatureBatch({}),
        compute_signals=lambda _panel: SignalBatch(
            buy_raw=np.array([], dtype=bool),
            sell_raw=np.array([], dtype=bool),
            columns={},
        ),
    )
    descriptor = SimpleNamespace(
        strategy=strategy,
        source_path="D:/repo/web/strategy_library/demo/strategy.py",
        feature_plan=None,
        decision_program=None,
    )

    with pytest.raises(ConfigurationError, match="descriptor-owned"):
        _validate_panel_context(SimpleNamespace(strategy_descriptor=descriptor, strategy=strategy))
