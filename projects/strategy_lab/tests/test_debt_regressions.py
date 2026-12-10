"""Regressions for author routing, bounded transport and immutable selections."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from strategy_lab.candidates import open_candidates
from strategy_lab.checks import check_program
from strategy_lab.cli import fixture, main
from strategy_lab.native_buffer import ProposalBuffer, SpoolRows
from strategy_lab.native_generation import generate_native
from strategy_lab.native_module import NativeModuleProgram, SelectionRejected
from strategy_lab.native_pool import NativeCompilationPool
from strategy_lab.selection_source import SelectionSource

PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT.parents[1] / "research/strategy_lab/workloads/native_account_demo/module.py"


def test_native_uses_existing_check_and_contract_commands(tmp_path, capsys):
    report = check_program(SOURCE, samples=4)
    assert report["ok"] and report["author_protocol"] == "native"
    assert report["count_unit"] == "source_backed_native_assemblies"
    assert len(report["samples"]) == 4
    profile = fixture(tmp_path / "data")["profile"]
    assert main(["contract", "--source", str(SOURCE), "--profile", profile]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["author_protocol"] == "native" and result["adapter"] == "panel_signal_curve"


def test_protocol_factory_reads_computed_metadata_and_executes_source_once(tmp_path, capsys):
    from strategy_lab.program import load_program

    text = SOURCE.read_text(encoding="utf-8").replace("MODULE_SPEC = {", "if True:\n    MODULE_SPEC = {", 1)
    source = tmp_path / "computed.py"
    source.write_text(text + '\nprint("SOURCE_OWNER_LOADED_ONCE")\n', encoding="utf-8")
    program = load_program(source)
    assert isinstance(program, NativeModuleProgram)
    assert capsys.readouterr().out.count("SOURCE_OWNER_LOADED_ONCE") == 1


def test_incomplete_preflight_sampling_is_not_reported_as_space_exhaustion(monkeypatch):
    from strategy_lab import execution_adapters

    adapter = execution_adapters.execution_adapter(NativeModuleProgram(SOURCE))

    def limited(*args, **kwargs):
        raise execution_adapters.ProbeBudgetExceeded("parameter sampling budget exhausted")

    monkeypatch.setattr(adapter, "probe", limited)
    monkeypatch.setattr(execution_adapters, "execution_adapter", lambda program: adapter)
    report = check_program(SOURCE, samples=1)
    assert not report["ok"] and report["stage"] == "sample_budget"
    assert report["issues"][0]["code"] == "sample_budget"


def test_native_reading_never_compiles_each_frozen_record(tmp_path, monkeypatch):
    generate_native(SOURCE, tmp_path / "batch", count=4, seed=7)
    catalog = open_candidates(tmp_path / "batch")

    def forbid(*args, **kwargs):
        raise AssertionError("reading a validated frozen record must not compile")

    monkeypatch.setattr(catalog.program, "compile", forbid)
    with catalog.snapshot() as db:
        rows = list(catalog.records(db))
    assert len(rows) == 4 and len({row.candidate_id for row in rows}) == 4
    assert catalog.adapter.scheduling_policy == "native-source-effective-parameters-v1"


def test_frozen_reader_does_not_import_generation_or_compilation_pool(tmp_path):
    generate_native(SOURCE, tmp_path / "batch", count=1)
    code = (
        "import sys; from strategy_lab.candidates import open_candidates; "
        f"c=open_candidates({str(tmp_path / 'batch')!r}); "
        "assert all(x not in sys.modules for x in ['strategy_lab.generation','strategy_lab.native_generation','strategy_lab.native_pool']); "
        "print(c.binding['count'])"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "1"


def test_large_rejections_and_candidates_spill_with_exact_order_and_cleanup(tmp_path):
    class Program:
        parameter_capacity = 500

        def selection(self, index, seed):
            return {}

        def parameter_options(self, selection, seed):
            return ({"n": n} for n in range(500))

        def compile(self, selection, values):
            if values["n"] < 450:
                raise SelectionRejected("constraint rejected")
            return {"candidate_id": str(values["n"]), "assembly_id": "same", "descriptor": object()}

    with NativeCompilationPool(Program(), {}, scratch_parent=tmp_path) as pool:
        scratch = Path(pool._scratch.name)
        for _, candidates, rejected, _ in pool.proposals(0, 1, 0, variants=2):
            assert isinstance(candidates, SpoolRows) and isinstance(rejected, SpoolRows)
            assert len(candidates) == 2 and candidates[0]["candidate_id"] == "450"
            assert [row["candidate_id"] for row in candidates] == ["450", "451"]
            assert len(rejected) == 450
            assert next(iter(rejected)) == [0, "constraint rejected"]
        assert list(scratch.iterdir()) == []
        assert pool.spool_peak_bytes > 0
    assert not scratch.exists()


def test_spool_rejects_changed_content_or_another_owner(tmp_path):
    buffer = ProposalBuffer(tmp_path, memory_records=2)
    try:
        for n in range(10):
            buffer.add_rejection((n, "constraint"))
        _, rejected = buffer.finish()
    finally:
        buffer.close()
    assert isinstance(rejected, SpoolRows)
    with pytest.raises(ValueError, match="owned directory"):
        rejected.validate(tmp_path.parent)
    path = Path(rejected.path)
    path.write_bytes(path.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="content changed"):
        rejected.validate(tmp_path)


def test_spilled_real_native_generation_matches_serial_and_parallel(tmp_path):
    source = tmp_path / "large_rejections.py"
    source.write_text(
        SOURCE.read_text(encoding="utf-8")
        + """
MODULE_SPEC["choices"] = {"transform":["rank"],"sample":["eligible"],"join":["all"],"market":["none"],"risk":["none"]}
MODULE_SPEC["parameter_grid"] = {"lookback":list(range(1,61)),"entry":[0.0,0.01,0.02]}
def accept_selection(selection, parameters):
    return parameters["lookback"] == 60 and parameters["entry"] == 0.02
""",
        encoding="utf-8",
    )
    program = NativeModuleProgram(source)
    selection = program.selection(0, 0)
    seed = next(
        s
        for s in range(50)
        if next(
            i
            for i, p in enumerate(program.parameter_options(selection, s))
            if p["lookback"] == 60 and p["entry"] == 0.02
        )
        > 64
    )
    rows = []
    for workers in (1, 2):
        output = tmp_path / str(workers)
        result = generate_native(source, output, count=1, seed=seed, workers=workers)
        assert result["counts"]["accepted"] == 1 and result["counts"]["parameter_rejections"] > 64
        assert result["compiler_transport"]["sampled_spool_peak_bytes"] > 0
        with sqlite3.connect(output / "candidates.sqlite") as db:
            rows.append(list(db.execute("SELECT * FROM candidates ORDER BY seq")))
    assert rows[0] == rows[1]


def test_selection_snapshot_stays_on_disk_and_observes_one_transaction(tmp_path):
    path = tmp_path / "selection.sqlite"
    db = sqlite3.connect(path)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE selection(seq INTEGER PRIMARY KEY,candidate_id TEXT UNIQUE,keep INTEGER)")
    db.executemany("INSERT INTO selection VALUES (?,?,1)", ((n, str(n)) for n in range(20000)))
    db.commit()
    db.execute("BEGIN")
    count = db.execute("SELECT COUNT(*) FROM selection WHERE keep=1").fetchone()[0]
    with SelectionSource(db, {"identity": "selection", "selection_digest": "contents"}, count) as selected:
        with sqlite3.connect(path) as writer:
            writer.execute("UPDATE selection SET keep=0 WHERE candidate_id='5'")
        assert len(selected) == 20000 and "5" in selected and "unknown" not in selected
        assert next(iter(selected)) == "0"
        assert len(json.dumps(dict(selected.binding))) < 200
    with pytest.raises(RuntimeError, match="closed"):
        _ = "5" in selected


@pytest.mark.parametrize("caller", ["lab", "modules"])
def test_both_supervisors_query_commitments_without_working_set_scan(monkeypatch, caller):
    from core.runtime import resources as process_resources
    from tools._support.strategies import strategy_batch_runner

    from strategy_lab import executor

    class Process:
        def children(self, recursive):
            return []

        def memory_info(self):
            return SimpleNamespace(private=123, rss=10)

        def memory_full_info(self):
            raise AssertionError("working-set scan must not occur when committed bytes are available")

    monkeypatch.setattr(process_resources.psutil, "Process", lambda pid: Process())
    query = executor.private_bytes if caller == "lab" else strategy_batch_runner.private_tree_bytes
    assert query(1) == 123
