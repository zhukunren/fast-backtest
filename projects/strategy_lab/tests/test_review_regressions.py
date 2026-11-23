from __future__ import annotations

import ast
import base64
import gc
import io
import json
import os
import pickle
import py_compile
import queue
import sqlite3
import time
import weakref
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from strategies.api import FeatureBatch

from strategy_lab.checks import check_program
from strategy_lab.cli import fixture, scaffold
from strategy_lab.engine import EngineSession, input_identity, load_profile
from strategy_lab.feature_cache import FeatureBank
from strategy_lab.generation import generate, read_batch
from strategy_lab.identity import file_sha256
from strategy_lab.ledger import RunLedger
from strategy_lab.program import BatchProgram
from strategy_lab.runtime_guard import FrozenRuntimeChanged, RuntimeGuard


def _metadata(source: Path, additions: dict, *, timing=False):
    tree = ast.parse(source.read_text(encoding="utf-8"))
    strategy = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Strategy")
    node = next(
        node
        for node in strategy.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "STRATEGY_META" for t in node.targets)
    )
    meta = ast.literal_eval(node.value)
    meta.update(additions)
    node.value = ast.parse(repr(meta), mode="eval").body
    if timing:
        tree.body.insert(
            0, ast.ImportFrom(module="strategies.api", names=[ast.alias(name="build_index_time_ok")], level=0)
        )
        strategy.body.append(
            ast.parse("""
def build_time_ok(self, stock_code):
    return build_index_time_ok(
        strategy_meta=self.STRATEGY_META,
        build_index_timing_signal=lambda frame: frame["close"] > 10.0,
        stock_code=stock_code,
    )
""").body[0]
        )
    source.write_text(ast.unparse(ast.fix_missing_locations(tree)), encoding="utf-8")


def _session(tmp_path, source):
    profile = Path(fixture(tmp_path / "data")["profile"])
    program = BatchProgram(source)
    cfg, _ = load_profile(profile, output_root=tmp_path / "runtime")
    return cfg, program


def test_profile_directories_bind_identity_and_readers_independently(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from config import session_config_scope
    from data import get_all_stocks, get_trade_calendar, read_daily, read_index_for_timing, read_ohlcv
    from data.timing_readers import frozen_reference_inputs

    market = tmp_path / "market"
    base = json.loads(Path(fixture(market)["profile"]).read_text(encoding="utf-8"))
    ambient = tmp_path / "ambient"
    monkeypatch.setenv("LOCAL_DATA_DIR", str(ambient))
    monkeypatch.setenv("SAMPLE_DATA_DIR", str(tmp_path / "sample"))
    monkeypatch.setenv("PRICE_L2_CACHE", "1")
    monkeypatch.setenv("PRICE_L2_CACHE_WRITE", "1")
    monkeypatch.setenv("PRICE_L2_CACHE_DIR", str(tmp_path / "shared_l2"))
    configs = {}
    identities = {}
    for label, price, date in (("A", 11.0, "20250102"), ("B", 22.0, "20250103")):
        root = market / label
        root.mkdir()
        pd.DataFrame({"trade_date": [date], "close": [price]}).to_csv(root / "399006.SZ.csv", index=False)
        pd.DataFrame(
            {
                "trade_date": [date],
                "stock_code": "300001.SZ",
                "open": price,
                "high": price,
                "low": price,
                "close": price,
                "pre_close": price,
                "volume": 1000.0,
            }
        ).to_csv(root / "300001.SZ.csv", index=False)
        pd.DataFrame({"stock_code": ["300001.SZ"], "stock_name": [label]}).to_csv(root / "stock_basic.csv", index=False)
        pd.DataFrame({"exchange": [""], "cal_date": [date], "is_open": [1]}).to_csv(
            root / "trade_calendar.csv", index=False
        )
        profile = market / f"profile-{label}.json"
        profile.write_text(json.dumps({**base, "data_directory": label}), encoding="utf-8")
        cfg, worker_environment = load_profile(profile, output_root=tmp_path / "runtime" / label)
        configs[label] = cfg
        identities[label] = input_identity(cfg)
        assert worker_environment == {"LOCAL_DATA_DIR": str(root.resolve())}

    for label, expected, date in (("A", 11.0, "2025-01-02"), ("B", 22.0, "2025-01-03"), ("A", 11.0, "2025-01-02")):
        cfg = configs[label]
        assert input_identity(cfg) == identities[label]
        assert get_all_stocks(cfg=cfg)["stock_name"].tolist() == [label]
        calendar = get_trade_calendar("20250102", "20250103", cfg=cfg)
        assert calendar.cal_date.tolist() == [pd.Timestamp(date)]
        assert read_daily("399006.SZ", "index", columns=["close"], cfg=cfg)["close"].tolist() == [expected]
        assert read_ohlcv("300001.SZ", cfg=cfg)["close"].tolist() == [expected]
        with frozen_reference_inputs(identities[label]["reference_files"]):
            index = read_index_for_timing(
                "399006.SZ",
                pd.DataFrame(),
                start_date="20250102",
                end_date="20250103",
                columns=["trade_date", "close"],
                cfg=cfg,
            )
            assert index.close.tolist() == [expected]
    assert os.environ["LOCAL_DATA_DIR"] == str(ambient)
    assert os.environ["SAMPLE_DATA_DIR"] == str(tmp_path / "sample")

    both_bound = Barrier(2)

    def read_in_session(label):
        with session_config_scope(configs[label]), frozen_reference_inputs(identities[label]["reference_files"]):
            both_bound.wait(timeout=10)
            return read_index_for_timing(
                "399006.SZ", pd.DataFrame(), start_date="20250102", end_date="20250103", columns=["close"], cfg=None
            ).close.tolist()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(read_in_session, ["A", "B"])) == [[11.0], [22.0]]

    invalid = market / "invalid.json"
    invalid.write_text(
        json.dumps({**base, "config_overrides": {**base["config_overrides"], "portfolio.engine": "invalid"}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        load_profile(invalid, output_root=tmp_path / "invalid")
    assert os.environ["LOCAL_DATA_DIR"] == str(ambient)
    assert os.environ["SAMPLE_DATA_DIR"] == str(tmp_path / "sample")


def test_resident_sessions_read_their_frozen_timing_market_after_another_profile_loads(tmp_path):
    from contextlib import ExitStack

    source = tmp_path / "source.py"
    scaffold("panel", source)
    _metadata(source, {"use_index_timing": True, "index_code": "399006.SZ"}, timing=True)
    sessions = {}
    program = BatchProgram(source)
    parameters = {"lookback": 5, "entry_bp": 100, "exit_bp": -500}
    candidate = {"candidate_id": program.candidate_id(parameters), "parameters": parameters}
    with ExitStack() as stack:
        for label, price in (("A", 25.0), ("B", 5.0)):
            folder = tmp_path / label
            profile = Path(fixture(folder)["profile"])
            index = folder / "399006.SZ.csv"
            frame = pd.read_csv(index)
            frame.loc[:, ["open", "high", "low", "close"]] = price
            frame.to_csv(index, index=False)
            cfg, _ = load_profile(profile, output_root=tmp_path / f"output-{label}")
            session = EngineSession(
                cfg, program, tmp_path / f"cache-{label}", feature_cache_bytes=0, raw_cache_bytes=1024**2
            )
            stack.callback(session.close)
            sessions[label] = session
        fingerprints = [
            sessions[label].execute(candidate)["strategy_evidence"]["equity_fingerprint"] for label in ("A", "B", "A")
        ]
    assert fingerprints[0] == fingerprints[2]
    assert fingerprints[0] != fingerprints[1]


def test_actual_unsupported_policy_is_rejected_even_if_capability_list_omits_it(tmp_path):
    source = tmp_path / "source.py"
    scaffold("panel", source)
    _metadata(source, {"position_policy": {"max_hold_days": 1}})
    report = check_program(source, samples=1)
    assert not report["ok"]
    assert "runtime_capability_unavailable" in report["issues"][0]["message"]
    cfg, program = _session(tmp_path, source)
    session = EngineSession(cfg, program, tmp_path / "cache", feature_cache_bytes=1024, raw_cache_bytes=1024)
    parameters = program.proposal(0, seed=0)
    try:
        with pytest.raises(ValueError, match="runtime_capability_unavailable"):
            session.execute({"candidate_id": program.candidate_id(parameters), "parameters": parameters})
    finally:
        session.close()


def test_unbound_pit_profile_is_rejected_and_catalog_reports_adapter_boundary(tmp_path):
    from strategy_lab.engine import authoring_catalog

    profile = Path(fixture(tmp_path / "fixture")["profile"])
    payload = json.loads(profile.read_text(encoding="utf-8"))
    payload["config_overrides"]["panel.pit_snapshot_root"] = str(tmp_path / "pit")
    profile.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="does not bind configured PIT"):
        load_profile(profile, output_root=tmp_path / "run")
    assert authoring_catalog(profile)["adapter"]["compatible_with_profile"] is False


def test_real_index_timing_input_change_is_bound_and_rejected(tmp_path):
    source = tmp_path / "source.py"
    scaffold("panel", source)
    _metadata(source, {"use_index_timing": True, "index_code": "399006.SZ"}, timing=True)
    cfg, program = _session(tmp_path, source)
    index_file = tmp_path / "data" / "399006.SZ.csv"
    frame = pd.read_csv(index_file)
    frame.loc[:, ["open", "high", "low", "close"]] = 25.0
    frame.to_csv(index_file, index=False)
    session = EngineSession(cfg, program, tmp_path / "cache", feature_cache_bytes=1024**2, raw_cache_bytes=1024**2)
    parameters = {"lookback": 5, "entry_bp": 100, "exit_bp": -500}
    candidate = {"candidate_id": program.candidate_id(parameters), "parameters": parameters}
    try:
        original_identity = input_identity(cfg)
        assert str(index_file.resolve()) in original_identity["reference_files"]
        assert session.execute(candidate)["status"] == "completed"
        frame.loc[:, ["open", "high", "low", "close"]] = 5.0
        frame.to_csv(index_file, index=False)
        assert input_identity(cfg) != original_identity
        with pytest.raises(ValueError, match="market input changed"):
            session.execute(candidate)
    finally:
        session.close()


def test_content_addressed_program_never_uses_stale_timestamp_bytecode(tmp_path):
    source = tmp_path / "source.py"
    scaffold("panel", source)
    original = source.read_text(encoding="utf-8")
    changed = original.replace(
        'return parameters["exit_bp"] < parameters["entry_bp"]',
        'return parameters["exit_bp"] > parameters["entry_bp"]',
    )
    assert len(original.encode()) == len(changed.encode()) and original != changed
    timestamp = 1700000000
    os.utime(source, (timestamp, timestamp))
    py_compile.compile(str(source), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
    source.write_text(changed, encoding="utf-8")
    os.utime(source, (timestamp, timestamp))
    program = BatchProgram(source)
    assert program.source_sha256 == file_sha256(source)
    assert not program.accepts(program.proposal(0, seed=0))
    with pytest.raises(ValueError, match="exhausted at 0/4"):
        generate(source, tmp_path / "batch", count=4)


def test_catalog_swap_is_rejected_by_reader_and_transactional_import(tmp_path):
    source = tmp_path / "source.py"
    scaffold("panel", source)
    first = tmp_path / "seed1"
    second = tmp_path / "seed2"
    manifest = generate(source, first, count=4, seed=1)
    generate(source, second, count=4, seed=2)
    with sqlite3.connect(second / "candidates.sqlite") as donor, sqlite3.connect(first / "candidates.sqlite") as target:
        donor.backup(target)
    with pytest.raises(ValueError, match="database generation identity"):
        read_batch(first)
    with pytest.raises(ValueError, match="database generation identity"):
        RunLedger(
            tmp_path / "run",
            identity={"generation": manifest["fingerprint"]},
            candidates=first / "candidates.sqlite",
            expected_count=4,
            candidate_manifest=manifest,
        )


def test_catalog_row_tampering_is_rejected_even_with_unchanged_metadata(tmp_path):
    source = tmp_path / "source.py"
    scaffold("panel", source)
    batch = tmp_path / "batch"
    generate(source, batch, count=4)
    with sqlite3.connect(batch / "candidates.sqlite") as connection:
        connection.execute("UPDATE candidates SET parameters_json='{}' WHERE seq=1")
    with pytest.raises(ValueError, match="content/order digest"):
        read_batch(batch)


def test_legacy_catalog_requires_regeneration_without_changing_the_catalog(tmp_path):
    source = tmp_path / "source.py"
    scaffold("panel", source)
    batch = tmp_path / "batch"
    manifest = generate(source, batch, count=4)
    manifest["schema_version"] = 1
    (batch / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    before = file_sha256(batch / "candidates.sqlite")
    with pytest.raises(ValueError, match="regenerate older batches"):
        read_batch(batch)
    assert file_sha256(batch / "candidates.sqlite") == before


def test_fingerprint_memo_does_not_keep_released_raw_input_alive():
    class Panel:
        def __init__(self):
            self.values = np.arange(100000, dtype=float)
            self.values.flags.writeable = False
            self.row_count = len(self.values)
            self.column_names = ("close",)
            self.universe_eligible = None

        def column(self, _name):
            return self.values

    bank = FeatureBank(max_bytes=1)
    panel = Panel()
    reference = weakref.ref(panel.values)
    bank.get_or_compute(
        panel=panel,
        context_identity="input",
        source_identity="source",
        parameters={},
        builder=lambda *_: FeatureBatch(columns={}),
    )
    del panel
    gc.collect()
    assert reference() is None
    assert bank.stats()["bytes"] == 0


def _runtime_snapshot(path: Path):
    path.write_text("value = 1\n", encoding="utf-8")
    stat = path.stat()
    return {
        "schema_version": 1,
        "identity": {"version": "original"},
        "watch": {
            "files": {str(path): [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]},
            "source_directories": {str(path.parent): [path.name]},
        },
    }


def test_runtime_guard_rejects_version_drift_new_modules_and_changed_code(tmp_path, monkeypatch):
    source = tmp_path / "runtime.py"
    snapshot = _runtime_snapshot(source)
    monkeypatch.setattr("strategy_lab.runtime_guard.runtime_identity", lambda: {"version": "changed"})
    with pytest.raises(FrozenRuntimeChanged, match="runtime identity differs"):
        RuntimeGuard.verify_worker(snapshot)
    guard = RuntimeGuard(snapshot)
    guard.check()
    added = tmp_path / "added.py"
    added.write_text("value = 2", encoding="utf-8")
    with pytest.raises(FrozenRuntimeChanged, match="namespace changed"):
        guard.check()
    changed_snapshot = _runtime_snapshot(source)
    changed_snapshot["watch"].pop("source_directories")
    source.write_text("value = 1000\n", encoding="utf-8")
    with pytest.raises(FrozenRuntimeChanged, match="runtime code"):
        RuntimeGuard(changed_snapshot).check()


def test_worker_rejects_runtime_drift_before_loading_a_strategy(tmp_path, monkeypatch, capsys):
    from strategy_lab import worker

    snapshot = _runtime_snapshot(tmp_path / "runtime.py")
    monkeypatch.setattr("strategy_lab.runtime_guard.runtime_identity", lambda: {"version": "changed"})
    monkeypatch.setattr(worker, "_watch_parent", lambda *_: None)
    monkeypatch.setattr(worker, "_reap_children", lambda: None)
    setup = {
        "parent_pid": 1,
        "parent_created": 1,
        "config": base64.b64encode(pickle.dumps(None)).decode(),
        "data_environment": {},
        "runtime_snapshot": snapshot,
    }
    monkeypatch.setattr(worker.sys, "stdin", SimpleNamespace(buffer=io.BytesIO((json.dumps(setup) + "\n").encode())))
    assert worker.main() == 2
    message = json.loads(capsys.readouterr().out)
    assert message["type"] == "fatal" and message["reason"] == "runtime_changed"


def test_worker_discards_success_when_runtime_changes_during_the_task(tmp_path, monkeypatch, capsys):
    from strategy_lab import engine, worker

    watched = tmp_path / "watched"
    watched.mkdir()
    runtime_file = watched / "runtime.py"
    snapshot = _runtime_snapshot(runtime_file)
    source = tmp_path / "source.py"
    scaffold("panel", source)
    closed = []

    class FakeSession:
        inputs_identity = {"fixture": "original"}

        def __init__(self, *args, **kwargs):
            pass

        def execute(self, task):
            runtime_file.write_text("value = 1000\n", encoding="utf-8")
            return {"candidate_id": task["candidate_id"], "status": "completed", "metrics": {"return": 1.0}}

        def check_inputs(self):
            pass

        def close(self):
            closed.append(True)

    setup = {
        "parent_pid": 1,
        "parent_created": 1,
        "config": base64.b64encode(pickle.dumps(None)).decode(),
        "data_environment": {},
        "runtime_snapshot": snapshot,
        "source": str(source),
        "source_sha256": file_sha256(source),
        "output": str(tmp_path),
        "feature_cache_bytes": 0,
        "raw_cache_bytes": 1,
        "use_raw_cache": False,
        "input_identity": FakeSession.inputs_identity,
    }
    task = {"task_id": "task", "candidate_id": "candidate"}
    packets = "".join(json.dumps(packet) + "\n" for packet in (setup, task))
    monkeypatch.setattr("strategy_lab.runtime_guard.runtime_identity", lambda: snapshot["identity"])
    monkeypatch.setattr(engine, "EngineSession", FakeSession)
    monkeypatch.setattr(worker, "_watch_parent", lambda *_: None)
    monkeypatch.setattr(worker, "_reap_children", lambda: None)
    monkeypatch.setattr(worker.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(packets.encode())))
    assert worker.main() == 1
    messages = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [message["type"] for message in messages] == ["ready", "result"]
    result = messages[-1]["result"]
    assert result["status"] == "failed" and result["fatal_reason"] == "runtime_changed"
    assert result["fatal_batch"] and "metrics" not in result
    assert result["candidate_id"] == task["candidate_id"]
    assert closed == [True]


@pytest.mark.parametrize("mismatch_at", ["ready", "result"])
def test_parent_rejects_unacknowledged_runtime_and_never_commits_success(tmp_path, monkeypatch, mismatch_at):
    from strategy_lab import executor
    from strategy_lab.identity import digest

    watched = tmp_path / "watched"
    watched.mkdir()
    snapshot = _runtime_snapshot(watched / "runtime.py")
    monkeypatch.setattr(RuntimeGuard, "capture", classmethod(lambda cls: RuntimeGuard(snapshot)))

    class FakeWorker:
        def __init__(self, slot, setup, output):
            self.slot, self.task, self.ready, self.jobs = slot, None, False, 0
            self.started = self.created = time.monotonic()
            self.messages = queue.Queue()
            identity = "changed" if mismatch_at == "ready" else digest(setup["runtime_snapshot"]["identity"])
            self.messages.put({"type": "ready", "runtime_identity": identity})
            self.process = SimpleNamespace(pid=1, poll=lambda: None)

        def submit(self, task):
            self.task = task
            self.messages.put(
                {
                    "type": "result",
                    "task_id": task["task_id"],
                    "runtime_identity": "changed",
                    "result": {"candidate_id": task["candidate_id"], "status": "completed"},
                }
            )

        def close(self):
            pass

    source = tmp_path / "source.py"
    scaffold("panel", source)
    batch = tmp_path / "batch"
    generate(source, batch, count=4)
    profile = Path(fixture(tmp_path / "fixture")["profile"])
    output = tmp_path / "run"
    monkeypatch.setattr(executor, "Worker", FakeWorker)
    monkeypatch.setattr(executor, "private_bytes", lambda _pid: 0)
    monkeypatch.setattr(executor.psutil, "virtual_memory", lambda: SimpleNamespace(available=16 * 1024**3))
    with pytest.raises(FrozenRuntimeChanged):
        executor.run_batch(batch, profile, output)
    progress = json.loads((output / "progress.json").read_text(encoding="utf-8"))
    assert progress["status"] == "runtime_changed" and progress["counts"]["done"] == 0
    with sqlite3.connect(output / "run.sqlite") as connection:
        assert connection.execute("SELECT COUNT(*) FROM task_attempts").fetchone()[0] == 0
