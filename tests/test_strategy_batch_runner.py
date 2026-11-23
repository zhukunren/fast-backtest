from __future__ import annotations

import csv
import json
import sqlite3
from contextlib import closing

import pytest

from app.offline_smoke_service import materialize_offline_smoke_data, offline_smoke_environment
from config import apply_config_overrides, get_config
from tools import multi_strategy_backtest as batch
from tools._support import strategy_batch_runner as runner
from tools._support.strategy_batch_ledger import BatchLedger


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


def test_admission_refusal_keeps_pending_tasks(tmp_path, monkeypatch):
    source = tmp_path / "one.py"
    source.write_text("value = 1\n", encoding="utf-8")
    ledger = BatchLedger(tmp_path / "batch.sqlite", identity="same", resume=False)
    ledger.seed([str(source)], root=tmp_path, resume=False)
    monkeypatch.setattr(runner, "available_bytes", lambda: 1)
    cli = batch.BatchCliOptions(tmp_path, False, None, (), 30, 1)
    try:
        with batch.SummaryCsvWriter(tmp_path) as writer:
            code = runner._supervise(
                batch_api=batch,
                ledger=ledger,
                writer=writer,
                setup={},
                cli=cli,
                output_dir=tmp_path,
                worker_factory=lambda **kw: (_ for _ in ()).throw(AssertionError("worker admitted")),
            )
        assert code == 2 and ledger.finished == 0
        assert ledger.claim()["id"] == 1
        assert json.loads((tmp_path / "checkpoint.json").read_text(encoding="utf-8"))["status"] == "blocked_memory"
    finally:
        ledger.close()


def test_cli_runs_independent_sources_and_resume_does_not_duplicate_results(tmp_path, monkeypatch):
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
        assert batch.main(arguments) == 0
        checkpoint = json.loads((output / "checkpoint.json").read_text(encoding="utf-8"))
        assert checkpoint["batch_counters"]["peak_active_tasks"] == 1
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
