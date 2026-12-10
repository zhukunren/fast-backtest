from __future__ import annotations

import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

import pytest

from app.offline_smoke_service import materialize_offline_smoke_data, offline_smoke_environment
from config import apply_config_overrides, get_config
from tools import multi_strategy_backtest as batch
from tools._support.strategies import strategy_batch_runner as runner
from tools._support.strategies.strategy_batch_ledger import BatchLedger


def test_runtime_identity_changes_with_resident_worker_source(tmp_path):
    worker = tmp_path / "tools/_support/strategies/strategy_batch_worker.py"
    worker.parent.mkdir(parents=True)
    (tmp_path / "tools/multi_strategy_backtest.py").write_text("", encoding="utf-8")
    worker.write_text("revision = 1", encoding="utf-8")
    before = runner.runtime_identity(tmp_path)
    worker.write_text("revision = 2", encoding="utf-8")
    assert runner.runtime_identity(tmp_path) != before


def test_no_argument_runs_choose_new_batches_and_preserve_legacy_outputs(tmp_path, monkeypatch, capsys):
    root = tmp_path / "multi_strategy"
    root.mkdir()
    legacy_summary = root / "summary.csv"
    legacy_checkpoint = root / "checkpoint.json"
    legacy_summary.write_text("old results\n", encoding="utf-8")
    legacy_checkpoint.write_text('{"schema_version":1}', encoding="utf-8")
    monkeypatch.delenv("MULTI_STRATEGY_OUTPUT_DIR", raising=False)
    monkeypatch.setattr(batch, "DEFAULT_BASE_OUTPUT", root)
    monkeypatch.setattr(batch, "discover_builtin_modules", lambda: ["strategy_library.generated.alpha"])
    outputs = []

    def run(cli, targets, output_dir, *, batch_api):
        assert batch_api is batch
        runner._validate_output_directory(output_dir, root=tmp_path / "repository", resume=cli.resume)
        outputs.append(output_dir)
        return 0

    monkeypatch.setattr(runner, "run_resident_batch", run)
    assert batch.main([]) == 0
    assert batch.main([]) == 0
    assert outputs[0] != outputs[1]
    assert all(path.parent == root and path.name.startswith("batch_") for path in outputs)
    assert legacy_summary.read_text(encoding="utf-8") == "old results\n"
    assert legacy_checkpoint.read_text(encoding="utf-8") == '{"schema_version":1}'
    assert str(outputs[0]) in capsys.readouterr().out


def test_resume_requires_a_selected_batch_and_keeps_explicit_directory(tmp_path, monkeypatch):
    monkeypatch.delenv("MULTI_STRATEGY_OUTPUT_DIR", raising=False)
    with pytest.raises(ValueError, match="--output-dir"):
        batch._parse_cli_options(["--resume"])
    selected = tmp_path / "my batch"
    assert batch._parse_cli_options(["--output-dir", str(selected), "--resume"]).output_dir == selected
    monkeypatch.setenv("MULTI_STRATEGY_OUTPUT_DIR", str(selected))
    assert batch._parse_cli_options(["--resume"]).output_dir == selected


def test_explicit_legacy_directory_error_does_not_suggest_invalid_resume(tmp_path):
    directory = tmp_path / "old_batch"
    directory.mkdir()
    old = directory / "summary.csv"
    old.write_text("preserve", encoding="utf-8")
    with pytest.raises(ValueError, match="没有 batch.sqlite"):
        runner._validate_output_directory(directory, root=tmp_path / "repository", resume=False)
    assert old.read_text(encoding="utf-8") == "preserve"


@pytest.mark.parametrize("memory_error", [False, True], ids=["insufficient", "measurement_failed"])
def test_admission_refusal_keeps_pending_tasks(tmp_path, monkeypatch, memory_error):
    source = tmp_path / "one.py"
    source.write_text("value = 1\n", encoding="utf-8")
    ledger = BatchLedger(tmp_path / "batch.sqlite", identity="same", resume=False)
    ledger.seed([str(source)], root=tmp_path, resume=False)
    measure_memory = Mock(side_effect=OSError("memory unavailable")) if memory_error else Mock(return_value=1)
    monkeypatch.setattr(runner, "available_bytes", measure_memory)
    cli = batch.BatchCliOptions(tmp_path, False, None, (), 30, 1)
    try:
        with batch.SummaryCsvWriter(tmp_path) as writer:

            def supervise():
                return runner._supervise(
                    batch_api=batch,
                    ledger=ledger,
                    writer=writer,
                    setup={},
                    cli=cli,
                    output_dir=tmp_path,
                    worker_factory=lambda **kw: pytest.fail("worker admitted"),
                )

            if memory_error:
                with pytest.raises(OSError, match="memory unavailable"):
                    supervise()
            else:
                assert supervise() == 2
        assert ledger.finished == 0
        assert ledger.claim()["id"] == 1
        checkpoint = json.loads((tmp_path / "checkpoint.json").read_text(encoding="utf-8"))
        assert checkpoint["status"] == ("interrupted" if memory_error else "blocked_memory")
    finally:
        ledger.close()


def test_timeout_commits_before_next_worker_when_only_one_fits(tmp_path, monkeypatch):
    paths = [tmp_path / f"{name}.py" for name in ("alpha", "beta")]
    for path in paths:
        path.write_text("value = 1\n", encoding="utf-8")
    # One GiB for the parent, two per worker. Four GiB cannot admit both.
    monkeypatch.setattr(runner, "available_bytes", lambda: 4 * 1024**3)
    monkeypatch.setattr(runner, "private_tree_bytes", lambda _pid: 0)
    cli = batch.BatchCliOptions(tmp_path, False, None, (), 30, 2, worker_memory_mb=2048)
    with (
        closing(BatchLedger(tmp_path / "batch.sqlite", identity="same", resume=False)) as ledger,
        batch.SummaryCsvWriter(tmp_path) as writer,
    ):
        ledger.seed([str(path) for path in paths], root=tmp_path, resume=False)

        def launch(*, slot, **kwargs):
            worker = Mock(slot=slot, job=None, jobs=0, ready_at=None, peak_private_bytes=0)
            worker.process.poll.return_value = None
            worker.submit.side_effect = lambda job: setattr(worker, "job", job)
            timed_out = not ledger.finished
            path = paths[0] if timed_out else paths[1]
            result = batch.StrategyResult(
                str(path), "timeout" if timed_out else "completed", 0, tmp_path, timed_out=timed_out
            )
            if not timed_out:
                with writer.path.open(encoding="utf-8-sig", newline="") as stream:
                    assert [row["status"] for row in csv.DictReader(stream)] == ["timeout"]
            worker.poll.side_effect = [None, batch._result_to_payload(result)]
            return worker

        assert (
            runner._supervise(
                batch_api=batch,
                ledger=ledger,
                writer=writer,
                setup={},
                cli=cli,
                output_dir=tmp_path,
                worker_factory=launch,
            )
            == 1
        )
        assert [(row["module"], row["status"]) for row in ledger.results()] == [
            (str(paths[0]), "timeout"),
            (str(paths[1]), "completed"),
        ]
    checkpoint = json.loads((tmp_path / "checkpoint.json").read_text(encoding="utf-8"))
    assert checkpoint["batch_counters"]["peak_active_tasks"] == 1
    assert checkpoint["completed_count"] == 2


@pytest.mark.parametrize("prior_jobs", [0, 1], ids=["new_worker", "reused_worker"])
def test_submit_failure_is_recorded_when_closing_the_pipe_also_fails(tmp_path, monkeypatch, request, prior_jobs):
    modules = []
    for index in range(prior_jobs + 1):
        source = tmp_path / f"strategy_{index}.py"
        source.write_text("value = 1\n", encoding="utf-8")
        modules.append(str(source))

    process = Mock(pid=1)
    process.poll.return_value = None
    process.stdin.flush.side_effect = [None] * (prior_jobs + 1) + [BrokenPipeError("submit pipe broke")]
    process.stdin.close.side_effect = BrokenPipeError("close pipe broke")
    monkeypatch.setattr(runner.subprocess, "Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(runner, "available_bytes", lambda: 64 * 1024**3)

    def completed_result(worker, timeout):
        return batch._result_to_payload(
            batch.StrategyResult(module=worker.job["module"], status="completed", duration=0, output_dir=tmp_path)
        )

    monkeypatch.setattr(runner.BatchWorker, "poll", completed_result)
    started = []

    def start_worker(**kwargs):
        worker = runner.BatchWorker(**kwargs)
        request.addfinalizer(worker.log.close)
        worker.ready_path.touch()
        started.append(worker)
        return worker

    ledger_path = tmp_path / "batch.sqlite"
    cli = batch.BatchCliOptions(tmp_path, False, None, (), 30, 1)
    with closing(BatchLedger(ledger_path, identity="same", resume=False)) as ledger:
        ledger.seed(modules, root=tmp_path, resume=False)

        def terminate_worker(owned_process, *, force_tree):
            assert owned_process is process and force_tree
            assert ledger.failed == 1
            process.poll.return_value = 1

        monkeypatch.setattr(batch, "_terminate_process_tree", terminate_worker)
        with batch.SummaryCsvWriter(tmp_path) as writer:
            code = runner._supervise(
                batch_api=batch,
                ledger=ledger,
                writer=writer,
                setup={},
                cli=cli,
                output_dir=tmp_path,
                worker_factory=start_worker,
            )
        assert code == 1 and ledger.failed == 1
        result = list(ledger.results())[-1]
        assert result["status"] == "failed"
        assert "submit pipe broke" in result["error"]

    assert len(started) == 1 and started[0].log.closed
    assert not started[0].ready_path.exists()
    process.stdin.close.assert_called_once_with()
    with (tmp_path / "summary.csv").open(encoding="utf-8-sig", newline="") as stream:
        row = list(csv.DictReader(stream))[-1]
    assert row["status"] == "failed" and row["error"] == result["error"]
    with closing(BatchLedger(ledger_path, identity="same", resume=True)) as resumed:
        resumed.seed(modules, root=tmp_path, resume=True)
        assert resumed.claim() is None


@pytest.mark.parametrize("stop", ["input_changed", "close_error", "interrupt"])
def test_stopped_supervisor_reaps_all_workers_and_keeps_uncommitted_jobs(tmp_path, monkeypatch, stop):
    modules = []
    for index in range(3):
        source = tmp_path / f"strategy_{index}.py"
        source.write_text("value = 1", encoding="utf-8")
        modules.append(str(source))
    monkeypatch.setattr(runner, "available_bytes", lambda: 16 * 1024**3)
    monkeypatch.setattr(runner, "private_tree_bytes", lambda _pid: 0)
    workers = []

    def launch(*, slot, **kwargs):
        worker = Mock(slot=slot, job=None, jobs=0, ready_at=None, peak_private_bytes=0)
        worker.process.poll.return_value = None
        worker.submit.side_effect = lambda job: setattr(worker, "job", job)

        def poll(_timeout):
            if slot == 0 and len(workers) == 2:
                if stop == "interrupt":
                    raise KeyboardInterrupt
                result = batch.StrategyResult(
                    module=worker.job["module"], status="failed", duration=0, output_dir=tmp_path
                )
                return {**batch._result_to_payload(result), "fatal_batch": True}
            return None

        worker.poll.side_effect = poll
        if slot == 0 and stop == "close_error":
            worker.close.side_effect = OSError("worker close failed")
        workers.append(worker)
        return worker

    database = tmp_path / "batch.sqlite"
    cli = batch.BatchCliOptions(tmp_path, False, None, (), 30, 2)
    with (
        closing(BatchLedger(database, identity="same", resume=False)) as ledger,
        batch.SummaryCsvWriter(tmp_path) as writer,
    ):
        ledger.seed(modules, root=tmp_path, resume=False)

        def supervise():
            return runner._supervise(
                batch_api=batch,
                ledger=ledger,
                writer=writer,
                setup={},
                cli=cli,
                output_dir=tmp_path,
                worker_factory=launch,
            )

        if stop == "close_error":
            with pytest.raises(OSError, match="worker close failed"):
                supervise()
        elif stop == "interrupt":
            assert supervise() == 130
        else:
            assert supervise() == 2
        committed = 0 if stop == "interrupt" else 1
        assert ledger.finished == ledger.failed == committed
    assert len(workers) == 2
    for worker in workers:
        worker.close.assert_called_once_with()
    checkpoint = json.loads((tmp_path / "checkpoint.json").read_text(encoding="utf-8"))
    assert checkpoint["status"] == ("interrupted" if stop == "interrupt" else "input_changed")
    with closing(BatchLedger(database, identity="same", resume=True)) as ledger:
        ledger.seed(modules, root=tmp_path, resume=True)
        assert [job["module"] for job in ledger.claim_many(3)] == modules[committed:]


@pytest.mark.parametrize("interrupt_summary", [False, True], ids=["completed", "interrupted_summary"])
def test_cli_runs_independent_sources_and_resume_does_not_duplicate_results(tmp_path, monkeypatch, interrupt_summary):
    sample = tmp_path / "data"
    materialize_offline_smoke_data(sample)
    strategies = tmp_path / "strategies"
    strategies.mkdir()
    source = (batch.ROOT / "strategy_library/builtin/offline_smoke.py").read_text(encoding="utf-8")
    for name, period in (("alpha", 5), ("beta", 7)):
        (strategies / f"{name}.py").write_text(
            source.replace('"fixture_holding_period": 5', f'"fixture_holding_period": {period}'), encoding="utf-8"
        )
    monkeypatch.setenv("ALLOW_UNSAFE_STRATEGY_PATH", "1")
    monkeypatch.setenv("RUN_META_GIT", "0")
    # Deterministic admission fixture; the real worker still enforces its
    # private-memory limit and runs only the tiny offline market data.
    monkeypatch.setattr(runner, "available_bytes", lambda: 16 * 1024**3)
    # A dedicated directory outside the repository must also remain resumable.
    output = tmp_path / "results"
    with offline_smoke_environment(sample, output_root=tmp_path / "run"):
        cfg = apply_config_overrides(
            get_config(reload=True),
            {
                "panel.daily_fields": (),
                "run.exec_sell_timing": "next_open",
                "run.exec_allow_after_hours_fixed_price_sell": False,
            },
        )
        monkeypatch.setattr("config.get_config", lambda **kw: cfg)
        arguments = [
            "--dir",
            str(strategies),
            "--output-dir",
            str(output),
            "--worker-memory-mb",
            "1024",
            "--market-cache-dir",
            str(tmp_path / "shared_market"),
        ]
        if interrupt_summary:
            write_many = batch.SummaryCsvWriter.write_many

            def interrupt_beta(writer, results):
                rows = list(results)
                if any(Path(result.module).stem == "beta" for result in rows):
                    raise OSError("simulated summary write failure")
                write_many(writer, rows)

            with monkeypatch.context() as failure:
                failure.setattr(batch.SummaryCsvWriter, "write_many", interrupt_beta)
                assert batch.main(arguments) != 0
            with (output / "summary.csv").open(encoding="utf-8-sig", newline="") as stream:
                assert [Path(row["module"]).stem for row in csv.DictReader(stream)] == ["alpha"]
            with closing(sqlite3.connect(output / "batch.sqlite")) as connection:
                assert connection.execute("SELECT state, attempts FROM tasks ORDER BY id").fetchall() == [
                    ("done", 1),
                    ("done", 1),
                ]
        else:
            assert batch.main(arguments) == 0
        checkpoint = json.loads((output / "checkpoint.json").read_text(encoding="utf-8"))
        assert checkpoint["status"] == ("interrupted" if interrupt_summary else "completed")
        assert checkpoint["batch_counters"]["peak_active_tasks"] == 1
        if not interrupt_summary:
            assert {"worker_ready", "first_task_features", "resident_task_features"} <= checkpoint[
                "batch_timings_sec"
            ].keys()
        assert batch.main([*arguments, "--resume"]) == 0
    with (output / "summary.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 2 and all(row["status"] == "completed" for row in rows)
    assert rows[0]["final_net_value"] != rows[1]["final_net_value"]
    with closing(sqlite3.connect(output / "batch.sqlite")) as connection:
        tasks = connection.execute("SELECT attempts,result_json FROM tasks ORDER BY id").fetchall()
    assert [row[0] for row in tasks] == [1, 1]
    results = [json.loads(row[1]) for row in tasks]
    assert results[0]["worker"]["pid"] == results[1]["worker"]["pid"]
    assert results[1]["worker"]["market_inputs"]["hits"] == 1
    assert results[0]["worker"]["market_view_task_delta"]["view_builds"] == 1
    assert results[1]["worker"]["market_view_task_delta"]["lease_hit_sec"] > 0
    assert {"engine_allocation_days", "engine_quote_prepare", "engine_position_accounting"} <= results[0][
        "timings_sec"
    ].keys()
    assert list((tmp_path / "shared_market").glob("*/**/current.json"))
