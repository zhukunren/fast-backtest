"""Native factory catalogs: numeric/alias dedup, reconstruction and causal execution."""

from __future__ import annotations

import copy
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from strategy_lab.native_generation import audit_native, generate_native
from strategy_lab.native_module import NativeModuleProgram

PROJECT = Path(__file__).resolve().parents[1]


def test_cli_finds_a_relocated_workload_and_prefers_an_existing_source(tmp_path):
    from strategy_lab.cli import parser

    name = "native_account_demo/module.py"
    before = tmp_path / "projects" / "strategy_lab" / "workloads" / name
    after = tmp_path / "research/strategy_lab/workloads" / name
    after.parent.mkdir(parents=True)
    after.write_bytes(b"example")
    assert parser().parse_args(["check", "--source", str(before)]).source == after
    before.parent.mkdir(parents=True)
    before.write_bytes(b"local experiment")
    assert parser().parse_args(["check", "--source", str(before)]).source == before


@pytest.fixture(autouse=True)
def fixed_runtime(monkeypatch):
    # Runtime drift is tested explicitly below; production/CLI measurements use
    # the complete framework/package identity rather than this test fixture.
    monkeypatch.setattr("strategy_lab.runtime_guard.runtime_identity", lambda: {"test_runtime": 1})


def authored(tmp_path, *, reference=False):
    source = (
        PROJECT / "proposals/native_module/reference_module.py"
        if reference
        else PROJECT.parents[1] / "research/strategy_lab/workloads/native_1000/module.py"
    )
    target = tmp_path / "module.py"
    target.write_bytes(source.read_bytes())
    return target


def records(directory):
    with sqlite3.connect(directory / "candidates.sqlite") as db:
        return list(db.execute("SELECT * FROM candidates ORDER BY seq"))


def test_resume_has_identical_rows_and_frozen_reconstruction(tmp_path):
    source = authored(tmp_path)
    first = generate_native(source, tmp_path / "resumed", count=25, seed=42, max_proposals=13)
    assert first["status"] == "interrupted" and first["counts"]["cursor"] == 13
    completed = generate_native(source, tmp_path / "resumed", count=25, seed=42, resume=True)
    generate_native(source, tmp_path / "whole", count=25, seed=42)
    assert completed["status"] == "completed" and records(tmp_path / "whole") == records(tmp_path / "resumed")
    assert audit_native(tmp_path / "resumed")["rows_reconstructed_and_compiled"] == 25
    with pytest.raises(ValueError, match="changed"):
        generate_native(source, tmp_path / "resumed", count=25, seed=43, resume=True)


def test_native_scaffold_is_draft_and_matches_documented_neutral_template(tmp_path, capsys):
    from strategy_lab.cli import main

    source = tmp_path / "authored_module.py"
    assert main(["scaffold", "--template", "native", "--output", str(source)]) == 0
    assert json.loads(capsys.readouterr().out)["template"] == "native"
    assert source.read_text(encoding="utf-8") == (PROJECT / "proposals/native_module/module_template.py").read_text(
        encoding="utf-8"
    )
    assert b"\r\n" not in source.read_bytes()
    with pytest.raises(ValueError, match="draft"):
        NativeModuleProgram(source)


def test_published_native_reference_scaffold_can_generate_and_rebuild_1000(tmp_path, capsys):
    from strategy_lab.cli import main

    source = tmp_path / "scale_module.py"
    assert main(["scaffold", "--template", "native-reference", "--output", str(source)]) == 0
    assert json.loads(capsys.readouterr().out)["template"] == "native-reference"
    program = NativeModuleProgram(source)
    assert program.capacity == 5888 and program.grid == {}
    batch = tmp_path / "candidates"
    result = generate_native(source, batch, count=1000, seed=42)
    assert result["status"] == "completed" and result["counts"]["accepted"] == 1000
    assert audit_native(batch)["rows_reconstructed_and_compiled"] == 1000
    with sqlite3.connect(batch / "candidates.sqlite") as db:
        assert db.execute(
            "SELECT COUNT(DISTINCT assembly_id),COUNT(DISTINCT parameters_json) FROM candidates"
        ).fetchone() == (1000, 1)


def test_unused_features_and_parameter_variants_do_not_pad_structure_count(tmp_path):
    source = authored(tmp_path, reference=True)
    with pytest.raises(ValueError, match="exhausted at 12/13"):
        generate_native(source, tmp_path / "batch", count=13, seed=3)
    manifest = json.loads((tmp_path / "batch" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "exhausted" and manifest["counts"]["accepted"] == 12
    assert manifest["counts"]["duplicates"] == 12 and manifest["counts"]["rejected"] == 24
    program = NativeModuleProgram(source)
    a = program.compile(program.module.DEFAULT_SELECTION, {"window": 10})
    b = program.compile(program.module.DEFAULT_SELECTION, {"window": 20})
    assert a["assembly_id"] == b["assembly_id"] and a["candidate_id"] != b["candidate_id"]


def test_function_aliases_numeric_literals_and_local_argument_names_do_not_pad(tmp_path):
    source = authored(tmp_path)
    with source.open("a", encoding="utf-8") as stream:
        stream.write(
            "\nentry_alias = trend_follow\n"
            'def numeric_one(panel, parameters):\n    return panel.column("momentum") > 1\n'
            'def numeric_two(view, settings):\n    return view.column("momentum") > 2.0\n'
        )
    program = NativeModuleProgram(source)
    assert program.functions.shape("entry_alias") == program.functions.shape("trend_follow")
    assert program.functions.shape("numeric_one") == program.functions.shape("numeric_two")
    with pytest.raises(ValueError, match="self-contained"):
        program.functions.shape("np.mean")
    selection = copy.deepcopy(program.module.DEFAULT_SELECTION)
    a = program.compile(selection, {})
    selection["join"] = "any"
    b = program.compile(selection, {})
    assert a["assembly_id"] == b["assembly_id"] and a["candidate_id"] == b["candidate_id"]


@pytest.mark.parametrize("mutation", ["snapshot", "selection", "plan", "assembly", "manifest"])
def test_native_catalog_rejects_source_and_row_tampering(tmp_path, mutation):
    source = authored(tmp_path)
    batch = tmp_path / "batch"
    generate_native(source, batch, count=3)
    if mutation == "snapshot":
        with (batch / "module_source.py").open("a", encoding="utf-8") as stream:
            stream.write("\n# changed\n")
    elif mutation == "manifest":
        path = batch / "manifest.json"
        value = json.loads(path.read_text(encoding="utf-8"))
        value["counts"]["accepted"] = 2
        path.write_text(json.dumps(value), encoding="utf-8")
    else:
        with sqlite3.connect(batch / "candidates.sqlite") as db:
            if mutation == "selection":
                db.execute("UPDATE candidates SET selection_json='{}' WHERE seq=1")
            elif mutation == "plan":
                db.execute("UPDATE candidates SET plan_hash='changed' WHERE seq=1")
            else:
                db.execute("UPDATE assemblies SET structure_json='{}'")
    with pytest.raises(ValueError):
        audit_native(batch)


def test_native_draft_nonfinite_domains_and_runtime_drift_fail_closed(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="draft"):
        NativeModuleProgram(PROJECT / "proposals/native_module/module_template.py")
    source = authored(tmp_path)
    generate_native(source, tmp_path / "batch", count=2)
    monkeypatch.setattr("strategy_lab.runtime_guard.runtime_identity", lambda: {"test_runtime": 2})
    with pytest.raises(ValueError, match="runtime"):
        audit_native(tmp_path / "batch")
    with pytest.raises(ValueError, match="changed"):
        generate_native(source, tmp_path / "batch", count=2, resume=True)
    with pytest.raises((TypeError, ValueError)):
        NativeModuleProgram._domains({"bad": [float("nan")]}, scalars=True)


def test_cli_generates_and_audits_native_protocol_without_legacy_adapter(tmp_path, capsys):
    from strategy_lab.cli import main
    from strategy_lab.generation import read_batch

    source = authored(tmp_path)
    batch = tmp_path / "batch"
    assert main(["generate-module", "--source", str(source), "--output", str(batch), "--count", "4"]) == 0
    assert json.loads(capsys.readouterr().out)["counts"]["accepted"] == 4
    assert main(["audit-module", "--batch", str(batch)]) == 0
    assert json.loads(capsys.readouterr().out)["rows_reconstructed_and_compiled"] == 4
    with pytest.raises(ValueError, match="schema 2"):
        read_batch(batch)


def probe_frame():
    random = np.random.default_rng(20261112)
    rows = []
    dates = pd.bdate_range("2025-01-02", periods=90)
    for stock in range(6):
        previous = 10.0 + stock * 3
        for day, date in enumerate(dates):
            close = previous * np.exp(0.002 * np.sin(day / 7 + stock) + random.normal(0, 0.015))
            opening = previous * np.exp(random.normal(0, 0.004))
            high, low = max(opening, close) * 1.007, min(opening, close) * 0.993
            volume = (10000 + stock * 500) * np.exp(random.normal(0, 0.3))
            rows.append(
                {
                    "stock_code": f"30000{stock}.SZ",
                    "trade_date": date,
                    "open": opening,
                    "high": high,
                    "low": low,
                    "close": close,
                    "volume": volume,
                }
            )
            previous = close
    return pd.DataFrame(rows)


def execute_probe(descriptor, frame):
    from backtest.panel_native import ColumnStore, PanelView, PricePanel, apply_cross_section

    panel = PricePanel.from_frame(frame)
    store = ColumnStore(panel)
    view = PanelView(panel, store)
    before = {name: values.copy() for name, values in panel.columns.items()}
    features = descriptor.plan.execute_features(view)
    store.register_features(features)
    apply_cross_section(
        panel, store, descriptor.advanced.cross_section_specs, plan=descriptor.plan.shared_plan.cross_section_plan
    )
    batch = descriptor.plan.execute_signals(view)
    store.register_signals(batch)
    for name, values in panel.columns.items():
        np.testing.assert_array_equal(values, before[name])
    assert batch.buy_raw.dtype == batch.sell_raw.dtype == np.dtype(bool)
    assert np.isfinite(batch.columns["score"]).all()
    return panel, features, batch


def test_workload_all_feature_families_are_causal_and_use_native_stages(tmp_path):
    from backtest.engines.contracts import resolve_execution
    from strategies.api import RuntimeEnvironment, preflight_strategy_requirements

    program = NativeModuleProgram(authored(tmp_path))
    frame = probe_frame()
    cutoff = frame["trade_date"].sort_values().unique()[60]
    for index, entry in enumerate(program.module.ENTRY_NAMES):
        selection = {
            "entry": [entry],
            "join": "all",
            "exit": program.module.EXIT_NAMES[index % 4],
            "score": program.module.SCORE_NAMES[index % 4],
            "risk": "drawdown",
        }
        loaded = program.compile(selection, {})["descriptor"]
        assert preflight_strategy_requirements(
            spec=loaded.spec,
            strategy=loaded.strategy,
            advanced_spec=loaded.advanced,
            runtime=RuntimeEnvironment.standard_v1(
                panel_source="parquet",
                portfolio_engine="legacy",
                run_mode="curve",
                execution=resolve_execution("legacy", "curve"),
            ),
        ).ready
        panel, features, signals = execute_probe(loaded, frame)
        _, shorter, short_signals = execute_probe(loaded, frame.loc[frame["trade_date"].le(cutoff)])
        mask = panel.columns["trade_date"] <= cutoff
        for name in features.columns:
            np.testing.assert_array_equal(shorter.columns[name], features.columns[name][mask])
        np.testing.assert_array_equal(short_signals.buy_raw, signals.buy_raw[mask])
        np.testing.assert_array_equal(short_signals.sell_raw, signals.sell_raw[mask])
        np.testing.assert_array_equal(short_signals.columns["score"], signals.columns["score"][mask])
