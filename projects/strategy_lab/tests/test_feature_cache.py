from __future__ import annotations

import numpy as np
import pytest
from strategies.api import FeatureBatch

from strategy_lab.feature_cache import FeatureBank


class Panel:
    def __init__(self, close=(1.0, 2.0, 3.0), eligible=None):
        self.values = {"close": np.asarray(close), "trade_date": np.arange(len(close))}
        self.column_names = tuple(self.values)
        self.row_count = len(close)
        self.universe_eligible = eligible

    def column(self, name):
        return self.values[name]


def test_features_reuse_only_for_same_inputs_parameters_and_source():
    bank = FeatureBank(1024)
    calls = []

    def builder(panel, params):
        calls.append(dict(params))
        return FeatureBatch(columns={"signal_input": panel.column("close") * params["scale"]})

    def run(panel, parameters=None, source="source", context="data"):
        return bank.get_or_compute(
            panel=panel,
            context_identity=context,
            source_identity=source,
            parameters=parameters or {"scale": 2},
            builder=builder,
        )

    panel = Panel()
    first = run(panel)
    again = run(panel)
    assert len(calls) == 1 and bank.stats()["hits"] == 1
    np.testing.assert_array_equal(first.columns["signal_input"], again.columns["signal_input"])
    assert not first.columns["signal_input"].flags.writeable
    with pytest.raises(ValueError):
        first.columns["signal_input"][0] = 99
    run(panel, parameters={"scale": 3})
    run(panel, source="another_source")
    run(panel, context="another_data_version")
    panel.values["close"][0] = 10
    changed = run(panel)
    assert changed.columns["signal_input"][0] == 20
    run(Panel(eligible=np.array([True, False, True])))
    assert len(calls) == 6


def test_budget_and_shape_validation_are_preserved():
    bank = FeatureBank(8)
    panel = Panel()
    parameters = {}

    def builder(panel, _parameters):
        return FeatureBatch(columns={"feature": panel.column("close") * 2})

    for _ in range(2):
        bank.get_or_compute(
            panel=panel, context_identity="data", source_identity="source", parameters=parameters, builder=builder
        )
    assert bank.stats()["oversize"] == 2 and bank.stats()["bytes"] == 0
    with pytest.raises(ValueError, match="aligned"):
        bank.get_or_compute(
            panel=panel,
            context_identity="data",
            source_identity="source",
            parameters=parameters,
            builder=lambda *_: FeatureBatch(columns={"feature": np.zeros(4)}),
        )
    with pytest.raises(ValueError, match="new"):
        bank.get_or_compute(
            panel=panel,
            context_identity="data",
            source_identity="source",
            parameters=parameters,
            builder=lambda *_: FeatureBatch(columns={"close": np.zeros(3)}),
        )


def test_empty_feature_results_still_have_a_bounded_entry_count():
    bank = FeatureBank(1024, max_entries=2)
    panel = Panel()
    for index in range(5):
        bank.get_or_compute(
            panel=panel,
            context_identity="data",
            source_identity="source",
            parameters={"index": index},
            builder=lambda *_: FeatureBatch(columns={}),
        )
    assert bank.stats()["entries"] == 2
    assert bank.stats()["evictions"] == 3


def test_readonly_view_of_writable_storage_cannot_reuse_a_stale_fingerprint():
    panel = Panel()
    backing = panel.values["close"]
    readonly = backing.view()
    readonly.flags.writeable = False
    panel.values["close"] = readonly
    bank = FeatureBank(1024)

    def run():
        return bank.get_or_compute(
            panel=panel,
            context_identity="data",
            source_identity="source",
            parameters={},
            builder=lambda view, _: FeatureBatch(columns={"value": view.column("close") * 2}),
        )

    assert run().columns["value"][0] == 2
    backing[0] = 10
    assert run().columns["value"][0] == 20
    assert bank.stats()["misses"] == 2 and bank.stats()["identity_hits"] == 0


def test_sealed_input_reuses_its_digest_without_hashing_the_columns_again():
    panel = Panel()
    for values in panel.values.values():
        values.flags.writeable = False
    bank = FeatureBank(1024)

    def run():
        return bank.get_or_compute(
            panel=panel,
            context_identity="data",
            source_identity="source",
            parameters={},
            builder=lambda view, _: FeatureBatch(columns={"value": view.column("close") * 2}),
        )

    run()
    hashed = bank.stats()["identity_hashed_bytes"]
    run()
    assert hashed == sum(value.nbytes for value in panel.values.values())
    assert bank.stats()["identity_hashed_bytes"] == hashed
    assert bank.stats()["identity_hits"] == 1 and bank.stats()["hits"] == 1


def _object_panel(value):
    import pandas as pd
    from backtest.panel_native import ColumnStore, PanelView, PricePanel

    frame = pd.DataFrame(
        {
            "stock_code": ["300001.SZ"] * 3,
            "trade_date": pd.date_range("2025-01-02", periods=3),
            "open": [10.0, 11.0, 12.0],
            "high": [11.0, 12.0, 13.0],
            "low": [9.0, 10.0, 11.0],
            "close": [10.0, 11.0, 12.0],
            "volume": [100.0] * 3,
        }
    )
    labels = np.empty(3, dtype=object)
    labels[:] = value
    frame["label"] = labels
    base = PricePanel.from_frame(frame)
    return PanelView(base, ColumnStore(base))


def test_real_panel_object_missing_types_never_reuse_another_value():
    bank = FeatureBank(1024**2)

    def builder(panel, _):
        return FeatureBatch(columns={"is_none": np.array([v is None for v in panel.column("label")])})

    def compute(bank, panel):
        return bank.get_or_compute(
            panel=panel, context_identity="same", source_identity="same", parameters={}, builder=builder
        ).columns["is_none"]

    a, b = _object_panel(None), _object_panel(float("nan"))
    np.testing.assert_array_equal(compute(bank, a), [True] * 3)
    np.testing.assert_array_equal(compute(bank, b), compute(FeatureBank(0), b))
    assert bank.stats()["misses"] == 2
    assert bank._panel_key(a) != bank._panel_key(b)


def test_mutable_object_payload_bypasses_feature_and_composition_node_caches():
    panel = Panel(close=(1.0,))
    payload = [1]
    objects = np.empty(1, dtype=object)
    objects[0] = payload
    objects.flags.writeable = False
    panel.values["label"] = objects
    panel.column_names = tuple(panel.values)
    bank = FeatureBank(1024)

    def compute():
        return bank.get_or_compute(
            panel=panel,
            context_identity="same",
            source_identity="same",
            parameters={},
            builder=lambda p, _: FeatureBatch(columns={"length": np.array([len(p.column("label")[0])])}),
        )

    assert compute().columns["length"][0] == 1
    payload.append(2)
    assert compute().columns["length"][0] == 2
    assert bank.stats()["entries"] == 0 and bank.stats()["identity_unavailable"] == 2
    calls = []
    for _ in range(2):
        bank.get_node(
            context="same",
            source="same",
            panel_key=None,
            node="x",
            row_count=1,
            output_type="number",
            compute=lambda: (calls.append(1), np.ones(1))[1],
        )
    assert len(calls) == 2 and bank.stats()["entries"] == 0


def test_object_encoding_optimizations_preserve_float_bits_and_late_values():
    from core.caching.array_identity import ArrayFingerprintMemo

    memo = ArrayFingerprintMemo()
    positive, negative = _object_panel(0.0), _object_panel(-0.0)
    bank = FeatureBank(1024)
    assert bank._panel_key(positive) != bank._panel_key(negative)
    values = np.array([str(n) for n in range(6000)] + [None, float("nan"), 1, True, 1.0], dtype=object)
    first = memo.fingerprint({"v": values})
    assert first == memo.fingerprint({"v": values.copy()})
    values[5000] = "changed after bounded encoding cache rollover"
    assert first != memo.fingerprint({"v": values})
