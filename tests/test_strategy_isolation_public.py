"""Public author API contracts; these unit fixtures do not prove OS isolation."""

import builtins
import io
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from strategies.isolation import public_api as api
from strategies.isolation import public_timing as timing
from strategies.isolation import worker
from strategies.isolation.protocol import MessageAssembler, message_frames
from strategies.isolation.target_context import TargetWeightContext, context_payload


def _transport(value):
    assembler = MessageAssembler(max_array_bytes=1024**2)
    result = None
    for frame in message_frames(value):
        result = assembler.feed(frame)
    return result


@pytest.fixture
def panel():
    return api.PanelView(
        {
            "stock_code": np.array(["A", "A", "B", "B"]),
            "trade_date": np.array(["2025-01-02", "2025-01-03"] * 2, dtype="datetime64[ns]"),
            "close": np.array([10.0, 12.0, 8.0, 7.0]),
        },
        np.array([0, 0, 1, 1], dtype=np.int64),
        np.array([0, 1, 0, 1], dtype=np.int64),
    )


def test_public_batches_keep_input_ownership_and_signal_alignment(panel):
    batch = api.compute_feature_batch(panel, lambda frame: frame.assign(score=frame.close * 2), strategy_meta={})
    np.testing.assert_array_equal(batch.columns["score"], [20, 24, 16, 14])
    batch.columns["score"][0] = 99
    np.testing.assert_array_equal(panel.column("close"), [10, 12, 8, 7])
    signal = api.compute_signal_batch(panel, lambda frame: (frame.close > 9, frame.close < 9, frame))
    np.testing.assert_array_equal(signal.buy_raw, [True, True, False, False])
    result = api.finalize_signals(api._frame(panel), signal.buy_raw, signal.sell_raw)
    assert result.direction.tolist() == ["buy", "buy", "sell", "sell"]
    assert panel.stock_slice(1) == slice(2, 4)
    np.testing.assert_array_equal(panel.date_rows(1), [1, 3])
    assert not panel.date_rows(0).flags.writeable
    assert panel.series("close").name == "close"
    with pytest.raises(TypeError):
        panel._columns["private"] = np.ones(4)
    with pytest.raises(IndexError):
        panel.stock_slice(99)
    with pytest.raises(IndexError):
        panel.date_rows(99)
    panel.stock_id_by_row = np.array([0, 1, 0, 1])
    with pytest.raises(IndexError):
        panel.stock_slice(0)


@pytest.mark.parametrize("mutation", ["price", "keys", "rows", "duplicate", "type"])
def test_feature_builder_cannot_rewrite_prices_keys_or_row_count(panel, mutation):
    def build(frame):
        if mutation == "price":
            return frame.assign(close=0)
        if mutation == "keys":
            return frame.drop(columns=["stock_code"])
        if mutation == "rows":
            return frame.iloc[:-1]
        if mutation == "duplicate":
            return pd.concat([frame, frame[["close"]]], axis=1)
        return {}

    with pytest.raises(ValueError):
        api.compute_feature_batch(panel, build, strategy_meta={})


@pytest.mark.parametrize("condition", [[1, 0, 1, 0], [True], [[True] * 4], pd.Series([True] * 4, index=[4, 5, 6, 7])])
def test_signal_and_timing_flags_reject_lossy_dtype_or_index_coercion(panel, condition):
    frame = api._frame(panel)
    with pytest.raises(ValueError):
        api.compute_signal_batch(panel, lambda _: (condition, np.zeros(4, dtype=bool), frame))
    with pytest.raises(ValueError):
        api.finalize_signals(frame.copy(), condition, np.zeros(4, dtype=bool))
    with pytest.raises(ValueError):
        timing._flags(condition, frame.index)


def test_signal_builder_requires_a_three_part_result(panel):
    with pytest.raises(ValueError):
        api.compute_signal_batch(panel, lambda frame: frame)


@pytest.mark.parametrize(
    "spec,override",
    [
        ({"type": "int", "default": 2}, True),
        ({"type": "int", "default": 2, "min": 1}, 0),
        ({"type": "float", "default": 2.0, "max": 3}, 4),
        ({"type": "str", "default": "a", "choices": ["a"]}, "b"),
        ({"type": "choice", "default": "a", "choices": []}, "a"),
        ({"type": "unknown", "default": 1}, 1),
    ],
)
def test_public_parameters_reject_undeclared_types_and_bounds(spec, override):
    with pytest.raises(ValueError):
        api.resolve_declared_parameters(
            {"strategy_parameter_specs": {"x": spec}, "runtime_parameters": {"x": override}}
        )


def test_public_parameters_are_explicit_and_immutable():
    value = api.resolve_declared_parameters(
        {
            "strategy_parameter_specs": {
                "period": {"type": "int", "default": 3},
                "mode": {"type": "choice", "choices": ["a"], "default": "a"},
            }
        }
    )
    assert dict(value) == {"period": 3, "mode": "a"}
    with pytest.raises(TypeError):
        value["period"] = 4
    with pytest.raises(ValueError):
        api.resolve_declared_parameters({"runtime_parameters": {"unknown": 4}})


def test_timing_inputs_are_scoped_copied_and_cleared_after_errors():
    frame = pd.DataFrame({"trade_date": pd.date_range("2025-01-01", periods=2), "close": [1.0, 2.0]})
    with timing.timing_input("index", "399006.SZ", frame):
        output = timing.build_index_time_ok(
            strategy_meta={}, build_index_timing_signal=lambda data: data.close > 1, stock_code="A"
        )
        assert output.time_ok.tolist() == [False, True]
        output.loc[0, "close"] = 99
        assert frame.close.tolist() == [1, 2]
        with pytest.raises(ValueError):
            timing.read_board_timing_frame("board")
        with timing.timing_input("board", "board", frame):
            board = timing.build_board_time_ok(
                strategy_meta={}, build_board_timing_signal=lambda data: data.close > 0, board_code="board"
            )
            assert board.board_time_ok.tolist() == [True, True]
        assert list(timing.read_index_timing_frame("399006.SZ", "A", columns=["trade_date"])) == ["trade_date"]
    with pytest.raises(ValueError):
        timing.read_index_timing_frame("399006.SZ", "A")


def test_account_context_has_detached_data_and_readonly_mappings():
    from strategies.isolation.target_context import _MAPPINGS, PublicPortfolioPolicy

    original = SimpleNamespace(
        trade_date=pd.Timestamp("2025-01-02"),
        execution_date=pd.Timestamp("2025-01-03"),
        cash=10,
        equity=20,
        market_slice=pd.DataFrame({"close": [10.0]}),
        policy=PublicPortfolioPolicy(1, 0, 1, 2, None),
        execution_feedback=[{"filled": 1}],
        **{name: {"A": 1} for name in _MAPPINGS},
    )
    context = TargetWeightContext(_transport(context_payload(original)))
    assert context.as_of == context.decision_date == original.trade_date
    assert context.execution_date == original.execution_date
    detached = context.market_slice
    detached.loc[0, "close"] = 99
    assert context.market_slice.close.tolist() == [10]
    with pytest.raises(TypeError):
        context.positions["A"] = 10
    original.execution_date = original.policy = None
    assert TargetWeightContext(_transport(context_payload(original))).execution_date is None


def test_public_worker_stream_rejects_invalid_operations_and_preserves_typed_batches(monkeypatch, panel):
    # Closed, repository-owned unit fixture only. Actual candidate loading is
    # separately verified inside Docker by the external-evidence suite.
    source = """import numpy as np
from strategies.api import BaseStrategy, FeatureBatch, SignalBatch, build_shared_panel_feature_graph
class Strategy(BaseStrategy):
    FEATURE_GRAPH = build_shared_panel_feature_graph(None, graph_id='unit', input_names=('close',), output_names=('score',))
    def compute_features(self, panel):
        return FeatureBatch({'score': panel.column('close') * 2})
    def compute_signals(self, panel):
        return SignalBatch(panel.column('close') > 9, panel.column('close') < 9)
"""
    payload = {
        "rows": 4,
        "columns": dict(panel._columns),
        "stock_ids": panel.stock_id_by_row,
        "date_ids": panel.date_id_by_row,
    }
    requests = [
        {"op": "load", "source": source},
        {"op": "features", **payload},
        {"op": "signals", **payload},
        {"op": "reset"},
        {"op": "experiment", "code": "result={'sum':sum([1,2,3])}"},
        {"op": "unknown"},
        {"op": "close"},
    ]
    encoded = b"".join(
        frame
        for index, request in enumerate(requests)
        for frame in message_frames({"version": 2, "id": str(index), **request})
    )
    output = io.BytesIO()
    original_open = builtins.open
    monkeypatch.setattr(
        builtins,
        "open",
        lambda path, *args, **kwargs: io.StringIO(str(512 * 1024**2))
        if path == "/sys/fs/cgroup/memory.max"
        else original_open(path, *args, **kwargs),
    )
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(encoded)))
    monkeypatch.setattr(sys, "stdout", SimpleNamespace(buffer=output))
    for name in ("strategies", "strategies.api"):
        monkeypatch.setitem(sys.modules, name, sys.modules.get(name))
    assert worker.main() == 0
    assembler = MessageAssembler(max_array_bytes=1024**2)
    replies = [
        result for line in output.getvalue().splitlines(keepends=True) if (result := assembler.feed(line)) is not None
    ]
    assert [item["ok"] for item in replies] == [True] * 5 + [False]
    np.testing.assert_array_equal(replies[1]["result"]["columns"]["score"], [20, 24, 16, 14])
    np.testing.assert_array_equal(replies[2]["result"]["buy_raw"], [True, True, False, False])
    assert replies[4]["result"] == {"sum": 6}
    assert replies[5]["diagnostic"] == {"code": "candidate_execution_failed"}
