from __future__ import annotations

import copy
import json
import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from strategy_lab.checks import check_program
from strategy_lab.cli import fixture, scaffold
from strategy_lab.engine import EngineSession, load_profile
from strategy_lab.expressions import ExpressionSpace, normalize, structural_shape
from strategy_lab.generation import generate, read_batch
from strategy_lab.identity import canonical
from strategy_lab.operators import BUILTIN_OPERATORS
from strategy_lab.program import BatchProgram


def authored(tmp_path):
    source = tmp_path / "batch.py"
    scaffold("composition", source)
    return source


def records(path):
    with sqlite3.connect(path / "candidates.sqlite") as db:
        return list(db.execute("SELECT candidate_id,parameters_json,logic_id FROM candidates ORDER BY seq"))


def fixed_logic():
    mean = {"op": "mean", "args": [{"field": "close"}], "params": {"window": {"param": "window"}}}
    ret = {"op": "returns", "args": [{"field": "close"}], "params": {"periods": {"param": "periods"}}}
    return {
        "buy": {
            "op": "all",
            "args": [
                {"op": "greater", "args": [{"field": "close"}, mean]},
                {"op": "greater", "args": [ret, {"param": "threshold"}]},
            ],
        },
        "sell": {"op": "less", "args": [ret, {"constant": 0.0}]},
        "score": ret,
    }


def test_boolean_normalization_keeps_numeric_and_role_semantics():
    a = {"op": "greater", "args": [{"field": "close"}, {"param": "threshold"}]}
    b = {"op": "less", "args": [{"field": "open"}, {"constant": 0.0}]}
    expected = normalize({"op": "all", "args": [a, b]})
    assert expected == normalize({"op": "all", "args": [b, a, {"op": "all", "args": [a, b]}]})
    assert normalize({"op": "not", "args": [{"op": "not", "args": [a]}]}) == a
    assert normalize({"op": "all", "args": [a, {"constant": False}]}) == {"constant": False}
    specs = {"threshold": {"type": "float"}, "renamed": {"type": "float"}}
    assert structural_shape(a, specs) == structural_shape(
        {"op": "greater", "args": [{"field": "close"}, {"param": "renamed"}]}, specs
    )
    assert structural_shape(a, specs) != structural_shape({**a, "op": "less"}, specs)


@pytest.mark.parametrize(
    "change,message",
    [
        (lambda spec: spec["rules"].update(price=[{"ref": "feature"}]), "cyclic"),
        (lambda spec: spec.update(score={"ref": "condition"}), "score expression"),
        (lambda spec: spec["rules"].update(price=[{"field": "unknown"}]), "required_fields"),
        (lambda spec: spec.update(buy={"op": "not", "args": [{"field": "close"}]}), "incompatible"),
    ],
)
def test_typed_grammar_rejects_invalid_sources(tmp_path, change, message):
    program = BatchProgram(authored(tmp_path))
    search = copy.deepcopy(program.spec["search"])
    change(search)
    with pytest.raises(ValueError, match=message):
        ExpressionSpace(
            search,
            operators=program.composition.operators,
            fields=program.metadata["required_fields"],
            parameter_specs=program.parameter_specs,
            feature_scope="stock",
        )


def test_structure_generation_resume_and_variants_are_separate_counts(tmp_path):
    source = authored(tmp_path)
    first = generate(source, tmp_path / "resumed", count=40, seed=19, variants_per_logic=2, max_proposals=17)
    assert first["status"] == "interrupted" and first["counts"]["logic_accepted"] <= 17
    result = generate(source, tmp_path / "resumed", count=40, seed=19, variants_per_logic=2, resume=True)
    generate(source, tmp_path / "whole", count=40, seed=19, variants_per_logic=2)
    assert result["counts"]["logic_accepted"] == 40 and result["counts"]["accepted"] == 80
    assert records(tmp_path / "whole") == records(tmp_path / "resumed")
    rows = records(tmp_path / "whole")
    assert len({row[0] for row in rows}) == 80 and len({row[2] for row in rows}) == 40
    _, program = read_batch(tmp_path / "whole")
    payload = json.loads(rows[0][1])
    changed = copy.deepcopy(payload)
    name = next(iter(changed["values"]))
    changed["values"][name] = program.composition.grid[name][-1]
    if changed["values"] != payload["values"]:
        assert program.logic_id(changed) == program.logic_id(payload)
        assert program.candidate_id(changed) != program.candidate_id(payload)
    with pytest.raises(ValueError, match="changed"):
        generate(source, tmp_path / "resumed", count=40, seed=19, variants_per_logic=3, resume=True)


def test_parameter_variants_cannot_pad_duplicate_logic_count(tmp_path):
    source = authored(tmp_path)
    program = BatchProgram(source)
    a = {"op": "greater", "args": [{"field": "close"}, {"param": "threshold"}]}
    b = {"op": "greater", "args": [{"field": "close"}, {"field": "open"}]}
    search = {
        "buy": {"ref": "entry"},
        "sell": {"constant": False},
        "score": {"field": "close"},
        "rules": {"entry": [{"op": "all", "args": [a, b]}, {"op": "all", "args": [b, a]}]},
    }
    spec = {**program.spec, "search": search}
    source.write_text(source.read_text(encoding="utf-8") + "\nBATCH_SPEC = " + repr(spec), encoding="utf-8")
    with pytest.raises(ValueError, match="structure space exhausted at 1/2"):
        generate(source, tmp_path / "out", count=2, variants_per_logic=2)
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["counts"]["logic_accepted"] == 1 and manifest["counts"]["accepted"] == 2


def test_live_expression_validation_does_not_accumulate_a_million_node_cache(tmp_path):
    program = BatchProgram(authored(tmp_path))
    initial = len(program.composition.space._nodes)
    for index in range(150):
        program.composition.validate(program.proposal(index, seed=99))
    assert len(program.composition.space._nodes) == initial


@pytest.mark.parametrize("engine", ["legacy", "slot", "slot_broker", "broker"])
def test_composed_strategy_cached_execution_is_financially_exact(tmp_path, engine):
    source = authored(tmp_path)
    program = BatchProgram(source)
    logic = {role: normalize(node) for role, node in fixed_logic().items()}
    parameters = {"logic": logic, "values": {"window": 10, "periods": 5, "threshold": 0.0}}
    profile = Path(fixture(tmp_path / "data")["profile"])
    profile_json = json.loads(profile.read_text(encoding="utf-8"))
    profile_json["config_overrides"]["portfolio.engine"] = engine
    profile.write_text(json.dumps(profile_json))
    cfg, _ = load_profile(profile, output_root=tmp_path / "runtime")
    cached = EngineSession(cfg, program, tmp_path / "cached", feature_cache_bytes=1024**2, raw_cache_bytes=1024**2)
    plain = EngineSession(
        cfg, program, tmp_path / "plain", feature_cache_bytes=0, raw_cache_bytes=1024**2, use_raw_cache=False
    )
    try:
        for threshold in (0.0, 0.05):
            parameters["values"]["threshold"] = threshold
            candidate = {"parameters": parameters, "candidate_id": program.candidate_id(parameters)}
            actual = cached.execute(candidate, include_result=True)
            expected = plain.execute(candidate, include_result=True)
            assert actual["metrics"] == expected["metrics"]
            pd.testing.assert_frame_equal(
                actual["_run_result"].payload.equity_curve,
                expected["_run_result"].payload.equity_curve,
                check_exact=True,
            )
            assert (
                actual["strategy_evidence"]["signal_fingerprint"] == expected["strategy_evidence"]["signal_fingerprint"]
            )
            assert actual["strategy_evidence"]["logic_id"] == program.logic_id(parameters)
        assert cached.features.stats()["hits"] >= 2
        assert cached.features.stats()["misses"] == 2
        assert cached.features.bytes <= cached.features.max_bytes
    finally:
        cached.close()
        plain.close()


def test_plan_identity_contains_actual_composition_not_only_adapter_source(tmp_path):
    source = authored(tmp_path)
    report = check_program(source, samples=3)
    assert report["ok"] and len({sample["plan_hash"] for sample in report["samples"]}) == 3


def test_logic_catalog_tampering_is_rejected(tmp_path):
    source = authored(tmp_path)
    generate(source, tmp_path / "out", count=3)
    with sqlite3.connect(tmp_path / "out" / "candidates.sqlite") as db:
        db.execute("UPDATE logics SET structure_json='{}'")
    with pytest.raises(ValueError, match="logic structure catalog"):
        read_batch(tmp_path / "out")


def test_numeric_operations_are_not_reordered_or_rewritten():
    left = {"field": "close"}
    right = {"field": "open"}
    a = {"op": "add", "args": [left, right]}
    b = {"op": "add", "args": [right, left]}
    assert canonical(normalize(a)) != canonical(normalize(b))
    assert structural_shape(a, {}) == structural_shape(b, {})
    space = ExpressionSpace(
        {"buy": {"constant": True}, "sell": {"constant": False}, "score": a, "rules": {}},
        operators=BUILTIN_OPERATORS,
        fields=["close", "open"],
        parameter_specs={},
        feature_scope="stock",
    )
    assert space.capacity == 1


def test_mid_transaction_failure_resumes_without_orphan_candidates(tmp_path, monkeypatch):
    from strategy_lab import composition_generation

    source = authored(tmp_path)
    original = composition_generation._extend_logic
    calls = 0

    def crash(previous, row):
        nonlocal calls
        calls += 1
        if calls == 3:
            raise RuntimeError("simulated crash before cursor commit")
        return original(previous, row)

    monkeypatch.setattr(composition_generation, "_extend_logic", crash)
    with pytest.raises(RuntimeError, match="simulated crash"):
        generate(source, tmp_path / "interrupted", count=10, seed=9)
    monkeypatch.setattr(composition_generation, "_extend_logic", original)
    generate(source, tmp_path / "interrupted", count=10, seed=9, resume=True)
    generate(source, tmp_path / "whole", count=10, seed=9)
    assert records(tmp_path / "interrupted") == records(tmp_path / "whole")


@pytest.mark.parametrize("engine", ["legacy", "slot", "slot_broker", "broker"])
def test_composed_expression_matches_independent_handwritten_strategy(tmp_path, engine):
    from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result

    source = authored(tmp_path)
    composed = BatchProgram(source)
    payload = {
        "logic": {role: normalize(node) for role, node in fixed_logic().items()},
        "values": {"window": 10, "periods": 5, "threshold": 0.0},
    }
    oracle_source = tmp_path / "oracle.py"
    oracle_source.write_text(
        """
import numpy as np
from strategies.api import FeatureBatch, SignalBatch, stock_rolling, stock_pct_change
from strategy_lab.api import BatchSignalStrategy
BATCH_SPEC = {"schema_version": 1, "name": "oracle", "description": "independent handwritten oracle",
              "capabilities": ["panel_features", "panel_signals"], "parameter_grid": {}, "feature_parameters": []}
class Strategy(BatchSignalStrategy):
    STRATEGY_META = __ORACLE_META__
    @staticmethod
    def build_features(panel, feature_parameters):
        close = panel.column("close")
        ids = panel.stock_id_by_row
        return FeatureBatch(columns={"oracle_mean": stock_rolling(close, ids, 10),
                                     "oracle_ret": stock_pct_change(close, ids, 5)})
    def compute_signals(self, panel):
        close = panel.column("close")
        mean = panel.column("oracle_mean")
        ret = panel.column("oracle_ret")
        valid = np.isfinite(ret) & np.isfinite(mean) & np.isfinite(close)
        return SignalBatch(buy_raw=valid & (close > mean) & (ret > 0.0),
                           sell_raw=np.isfinite(ret) & (ret < 0.0),
                           columns={"composition_score": np.where(np.isfinite(ret), ret, 0.0)})
""".replace("__ORACLE_META__", repr({**composed.metadata, "strategy_parameter_specs": {}})),
        encoding="utf-8",
    )
    oracle = BatchProgram(oracle_source)
    profile = Path(fixture(tmp_path / "data")["profile"])
    raw = json.loads(profile.read_text(encoding="utf-8"))
    raw["config_overrides"]["portfolio.engine"] = engine
    profile.write_text(json.dumps(raw))
    cfg, _ = load_profile(profile, output_root=tmp_path / "runtime")
    actual_session = EngineSession(
        cfg, composed, tmp_path / "actual", feature_cache_bytes=1024**2, raw_cache_bytes=1024**2
    )
    oracle_session = EngineSession(cfg, oracle, tmp_path / "oracle", feature_cache_bytes=0, raw_cache_bytes=1024**2)
    try:
        actual = actual_session.execute(
            {"candidate_id": composed.candidate_id(payload), "parameters": payload}, include_result=True
        )
        expected = oracle_session.execute(
            {"candidate_id": oracle.candidate_id({}), "parameters": {}}, include_result=True
        )
        assert (
            financial_digest_from_result(actual["_run_result"])[0]
            == financial_digest_from_result(expected["_run_result"])[0]
        )
    finally:
        actual_session.close()
        oracle_session.close()


def test_selected_candidate_replays_through_real_resident_worker(tmp_path):
    from strategy_lab.authoring import coverage
    from strategy_lab.executor import run_batch
    from strategy_lab.reporting import report_run

    source = authored(tmp_path)
    batch = tmp_path / "batch"
    generate(source, batch, count=2, seed=42)
    profile = Path(fixture(tmp_path / "data")["profile"])
    original = run_batch(batch, profile, tmp_path / "run", worker_memory_mb=768, feature_cache_mb=8)
    if original["status"] == "blocked_memory":
        pytest.skip(f"resident worker admission blocked by actual host memory: {original}")
    assert original["counts"]["done"] == 2 and original["counts"]["failed"] == 0
    candidate_id = records(batch)[0][0]
    replay = run_batch(
        batch, profile, tmp_path / "replay", candidate_id=candidate_id, worker_memory_mb=768, feature_cache_mb=8
    )
    assert replay["total"] == replay["counts"]["done"] == 1
    summaries = []
    for name in ("run", "replay"):
        with sqlite3.connect(tmp_path / name / "run.sqlite") as db:
            summaries.append(
                json.loads(
                    db.execute("SELECT result_json FROM tasks WHERE candidate_id=?", (candidate_id,)).fetchone()[0]
                )
            )
    assert summaries[0]["metrics"] == summaries[1]["metrics"]
    assert (
        summaries[0]["strategy_evidence"]["signal_fingerprint"]
        == summaries[1]["strategy_evidence"]["signal_fingerprint"]
    )
    report = report_run(tmp_path / "run", export_csv=tmp_path / "summary.csv")
    assert report["diversity"]["distinct_logic_count"] == 2
    assert report["diversity"]["distinct_raw_signal_count"] >= 1
    assert coverage([tmp_path / "run"])["diversity"]["distinct_logic_count"] == 2


def test_replay_selection_ledger_keeps_complete_catalog_binding(tmp_path):
    from strategy_lab.ledger import RunLedger

    source = authored(tmp_path)
    batch = tmp_path / "batch"
    generate(source, batch, count=3)
    selected = records(batch)[1][0]
    ledger = RunLedger(
        tmp_path / "replay",
        identity={"input": "fixed"},
        candidates=batch / "candidates.sqlite",
        expected_count=1,
        selected_candidate_id=selected,
    )
    try:
        task = ledger.claim()
        assert task["candidate_id"] == selected and ledger.claim() is None
        ledger.complete(task, {"candidate_id": selected, "status": "completed"})
        binding = json.loads((tmp_path / "replay" / "run_manifest.json").read_text(encoding="utf-8"))["binding"]
        assert binding["candidate_catalog"]["count"] == 3
        assert binding["selected_candidate_id"] == selected
    finally:
        ledger.close()
    with pytest.raises(ValueError, match="identity changed"):
        RunLedger(
            tmp_path / "replay",
            identity={"input": "fixed"},
            candidates=batch / "candidates.sqlite",
            expected_count=1,
            selected_candidate_id=records(batch)[0][0],
            resume=True,
        )


def test_fill_fingerprints_keep_instrument_and_slot_identity():
    from strategy_lab.behavior import frame_fingerprint

    original = pd.DataFrame({"stock_id": [1], "slot_id": [2], "order_id": ["first"], "qty": [100]})
    key = frame_fingerprint(original, drop_ids=True)
    assert key == frame_fingerprint(original.assign(order_id="different"), drop_ids=True)
    assert key != frame_fingerprint(original.assign(stock_id=3), drop_ids=True)
    assert key != frame_fingerprint(original.assign(slot_id=4), drop_ids=True)


def test_diversity_does_not_invent_context_for_old_or_missing_evidence():
    from strategy_lab.behavior import Diversity

    diversity = Diversity()
    try:
        diversity.add(None)
        diversity.add("legacy malformed evidence")
        diversity.add({"signal_fingerprint": "unbound", "logic_id": "unknown"})
        report = diversity.report()
        assert report["observed_rows"] == report["rows_without_raw_signal_evidence"] == 3
        assert report["distinct_logic_count"] == report["distinct_raw_signal_count"] == 0
    finally:
        diversity.close()


def test_operator_parameter_names_do_not_collide_with_expression_keywords(tmp_path):
    from strategy_lab.composition_runtime import _bound

    source = authored(tmp_path)
    program = BatchProgram(source)
    text = source.read_text(encoding="utf-8")
    text += """
def keyword_parameters(context, inputs, parameters):
    return inputs[0] * parameters["param"]
OPERATORS["keyword_parameters"] = Operator(("number",), "number", keyword_parameters, parameter_names=("param", "ref"))
"""
    score = {"op": "keyword_parameters", "args": [{"field": "close"}], "params": {"param": 2, "ref": "fixed"}}
    spec = {
        **program.spec,
        "search": {"buy": {"constant": True}, "sell": {"constant": False}, "score": score, "rules": {}},
    }
    source.write_text(text + "\nBATCH_SPEC = " + repr(spec), encoding="utf-8")
    program = BatchProgram(source)
    payload = program.proposal(0, seed=0)
    assert payload["values"] == {}
    program.make_strategy(payload)
    assert _bound(payload["logic"]["score"], {})["params"] == {"param": 2, "ref": "fixed"}


def test_literals_renaming_and_parameter_bindings_do_not_inflate_logic_count():
    a = {"op": "greater", "args": [{"field": "close"}, {"param": "a"}]}
    b = {"op": "greater", "args": [{"field": "close"}, {"param": "b"}]}
    original = {"buy": normalize({"op": "all", "args": [a, b]}), "sell": b, "score": {"param": "a"}}
    renamed = json.loads(json.dumps(original).replace('"a"', '"z"').replace('"b"', '"y"'))
    renamed["buy"] = normalize(renamed["buy"])
    assert structural_shape(original, {}) == structural_shape(renamed, {})
    assert structural_shape(a, {}) == structural_shape(
        {"op": "greater", "args": [{"field": "close"}, {"constant": 123.0}]}, {}
    )
    mean = {"op": "mean", "args": [{"field": "close"}], "params": {"window": {"param": "a"}}}
    literal = {**mean, "params": {"window": 999}}
    assert structural_shape(mean, {}) == structural_shape(literal, {})


def test_hardcoded_threshold_changes_cannot_pad_structure_target(tmp_path):
    source = authored(tmp_path)
    program = BatchProgram(source)
    conditions = [{"op": "greater", "args": [{"field": "close"}, {"constant": value}]} for value in (1.0, 2.0, 3.0)]
    spec = {
        **program.spec,
        "search": {
            "buy": {"ref": "thresholds"},
            "sell": {"constant": False},
            "score": {"field": "close"},
            "rules": {"thresholds": conditions},
        },
    }
    source.write_text(source.read_text(encoding="utf-8") + "\nBATCH_SPEC = " + repr(spec), encoding="utf-8")
    with pytest.raises(ValueError, match="structure space exhausted at 1/2"):
        generate(source, tmp_path / "out", count=2)


def test_numeric_string_fields_are_not_coerced_to_valid_scores():
    from types import SimpleNamespace

    import numpy as np

    from strategy_lab.composition_runtime import Evaluator
    from strategy_lab.feature_cache import FeatureBank

    panel = SimpleNamespace(
        row_count=2,
        stock_id_by_row=np.array([0, 0]),
        date_id_by_row=np.array([0, 1]),
        universe_eligible=None,
        column=lambda name: np.array(["1.0", "2.0"]),
    )
    strategy = SimpleNamespace(parameters={}, _composition_operators=BUILTIN_OPERATORS, _feature_bank=FeatureBank(0))
    evaluator = Evaluator(strategy, panel, feature_stage=False)
    with pytest.raises(TypeError, match="without string/bool coercion"):
        evaluator.evaluate({"field": "close"})


def test_integer_score_precision_and_constant_memory_are_preserved():
    from types import SimpleNamespace

    import numpy as np

    from strategy_lab.composition_runtime import CompositionSignalStrategy, Evaluator
    from strategy_lab.feature_cache import FeatureBank

    values = np.array([2**53 + 1, 2**53], dtype=np.int64)
    panel = SimpleNamespace(
        row_count=2,
        stock_id_by_row=np.array([0, 0]),
        date_id_by_row=np.array([0, 1]),
        universe_eligible=None,
        column=lambda name: values,
    )
    strategy = SimpleNamespace(
        parameters={},
        _composition_operators=BUILTIN_OPERATORS,
        _feature_bank=FeatureBank(0),
        _composition_logic={"buy": {"constant": True}, "sell": {"constant": False}, "score": {"field": "close"}},
    )
    evaluator = Evaluator(strategy, panel, feature_stage=False)
    constant = evaluator.evaluate({"constant": 0.1})
    assert constant.strides == (0,) and not constant.flags.writeable
    signals = CompositionSignalStrategy.compute_signals(strategy, panel)
    score = signals.columns["composition_score"]
    assert score.dtype == np.int64 and np.array_equal(score, values)
    assert not np.shares_memory(score, values)


def test_operator_aliases_do_not_inflate_structural_count(tmp_path):
    source = authored(tmp_path)
    program = BatchProgram(source)
    scores = [
        {"op": name, "args": [{"field": "close"}], "params": {"window": {"param": "window"}}}
        for name in ("mean", "mean_alias")
    ]
    spec = {
        **program.spec,
        "search": {
            "buy": {"constant": True},
            "sell": {"constant": False},
            "score": {"ref": "scores"},
            "rules": {"scores": scores},
        },
    }
    source.write_text(
        source.read_text(encoding="utf-8")
        + '\nOPERATORS["mean_alias"] = OPERATORS["mean"]\nBATCH_SPEC = '
        + repr(spec),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="structure space exhausted at 1/2"):
        generate(source, tmp_path / "out", count=2)
