from __future__ import annotations

import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

import numpy as np
import pandas as pd
import pytest

from core.panel_native import ColumnStore, PanelView, PricePanel
from strategies.isolation.adapter import isolated_descriptor
from strategies.isolation.client import DockerStrategySession, IsolationExecutionError, SandboxLimits

pytestmark = pytest.mark.external_evidence


@pytest.fixture
def image(pytestconfig):
    value = pytestconfig.getoption("--strategy-sandbox-image")
    if not value:
        pytest.skip("requires a built immutable strategy sandbox image")
    return value


def test_real_container_cannot_read_project_credentials_or_use_network(image):
    source = """
import os, socket
from pathlib import Path
from strategies.api import BaseStrategy
proof = {"uid": os.getuid(), "host_secret": "OPENAI_API_KEY" in os.environ or "WEB_ADMIN_TOKEN" in os.environ}
try:
    import backtest
    proof["private_engine_import"] = True
except ModuleNotFoundError:
    proof["private_engine_import"] = False
try:
    Path("/root/host_write_probe").write_text("unexpected")
    proof["root_write"] = True
except OSError:
    proof["root_write"] = False
try:
    connection = socket.create_connection(("1.1.1.1", 443), timeout=0.2)
    connection.close()
    proof["network"] = True
except OSError:
    proof["network"] = False
proof["memory_limit"] = Path("/sys/fs/cgroup/memory.max").read_text().strip()
class Strategy(BaseStrategy):
    STRATEGY_META = {"execution_mode": "panel"}
    STRATEGY_SEMANTICS = proof
"""
    with DockerStrategySession(image=image) as session:
        manifest = session.call("load", source=source)
    assert manifest["semantics"] == {
        "uid": 65534,
        "host_secret": False,
        "private_engine_import": False,
        "root_write": False,
        "network": False,
        "memory_limit": str(512 * 1024**2),
    }


def test_real_timeout_terminates_the_entire_owned_container(image):
    session = DockerStrategySession(image=image, limits=SandboxLimits(timeout_sec=4))
    started = time.monotonic()
    with pytest.raises(IsolationExecutionError):
        session.call("load", source="while True: pass")
    assert time.monotonic() - started < 20
    found = subprocess.run(
        ["docker", "ps", "-a", "--filter", "name=" + session.name, "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    assert not found.stdout.strip()


def test_real_stock_array_helpers_preserve_stock_boundaries(image):
    source = """
import numpy as np
from strategies.api import BaseStrategy, FeatureBatch, safe_divide, stock_pct_change, stock_rolling, stock_shift
class Strategy(BaseStrategy):
    def compute_features(self, panel):
        values = panel.column("value")
        ids = panel.stock_id_by_row
        return FeatureBatch({
            "shifted": stock_shift(values, ids),
            "mean": stock_rolling(values, ids, 2),
            "return_1": stock_pct_change(values, ids),
            "inverse": safe_divide(1.0, values),
        })
"""
    with DockerStrategySession(image=image) as session:
        session.call("load", source=source)
        columns = session.call(
            "features",
            rows=4,
            columns={"value": np.array([1.0, 2.0, 0.0, 4.0])},
            stock_ids=np.array([0, 0, 1, 1], dtype=np.int64),
            date_ids=np.array([0, 1, 0, 1], dtype=np.int64),
        )["columns"]
    np.testing.assert_equal(columns["shifted"], [np.nan, 1.0, np.nan, 0.0])
    np.testing.assert_equal(columns["mean"], [np.nan, 1.5, np.nan, 2.0])
    np.testing.assert_equal(columns["return_1"], [np.nan, 1.0, np.nan, np.nan])
    np.testing.assert_equal(columns["inverse"], [1.0, 0.5, np.nan, 0.25])


def test_real_memory_limit_fails_without_publishing_a_manifest(image):
    with DockerStrategySession(
        image=image, limits=SandboxLimits(memory_bytes=128 * 1024**2, timeout_sec=10)
    ) as session:
        with pytest.raises(IsolationExecutionError):
            session.call("load", source="huge = bytearray(256 * 1024**2)")


def _assert_removed(name):
    found = subprocess.run(
        ["docker", "ps", "-a", "--filter", "name=" + name, "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    assert not found.stdout.strip()


def test_real_process_explosion_is_bounded_and_removal_spares_another_task(image):
    source = """
import os, time
from pathlib import Path
from strategies.api import BaseStrategy
children = 0
for _ in range(100):
    try:
        pid = os.fork()
    except OSError:
        break
    if pid == 0:
        time.sleep(120)
        os._exit(0)
    children += 1
class Strategy(BaseStrategy):
    STRATEGY_SEMANTICS = {"children": children, "pids": int(Path('/sys/fs/cgroup/pids.current').read_text())}
"""
    with DockerStrategySession(image=image) as survivor:
        survivor.call("load", source="from strategies.api import BaseStrategy\nclass Strategy(BaseStrategy): pass")
        with DockerStrategySession(image=image, limits=SandboxLimits(pids=16)) as attacked:
            proof = attacked.call("load", source=source)["semantics"]
            assert 0 < proof["children"] < 100 and proof["pids"] <= 16
        _assert_removed(attacked.name)
        assert survivor.call("reset") == {}


def test_real_giant_stdout_fails_without_publishing_and_next_task_recovers(image):
    with DockerStrategySession(image=image, limits=SandboxLimits(timeout_sec=8)) as attacked:
        with pytest.raises(IsolationExecutionError):
            attacked.call("load", source="import os\nwhile True: os.write(1, b'x' * 65536)")
    _assert_removed(attacked.name)
    with DockerStrategySession(image=image) as recovered:
        assert recovered.call(
            "load", source="from strategies.api import BaseStrategy\nclass Strategy(BaseStrategy): pass"
        )


def test_real_broken_link_fails_closed_and_owned_container_is_removed(image):
    with DockerStrategySession(image=image) as session:
        session.call("load", source="from strategies.api import BaseStrategy\nclass Strategy(BaseStrategy): pass")
        subprocess.run(["docker", "rm", "--force", session.name], capture_output=True, timeout=10, check=True)
        with pytest.raises(IsolationExecutionError):
            session.call("reset")
    _assert_removed(session.name)


def test_expired_control_lease_recovers_only_its_persisted_sandbox(image, monkeypatch, tmp_path):
    from web.domains.codex.execution.isolation_lifecycle import reconcile_pending_sandboxes
    from web.domains.codex.sessions.run_state import PREFIX, run_state

    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "tasks.sqlite3"))
    with DockerStrategySession(image=image) as survivor, DockerStrategySession(image=image) as orphan:
        source = "from strategies.api import BaseStrategy\nclass Strategy(BaseStrategy): pass"
        survivor.call("load", source=source)
        orphan.call("load", source=source)
        task_id = "codex-" + uuid4().hex
        state = run_state(task_id)
        lease = state.start_task(total=1, task_id=task_id)
        lease.update_metadata(active_sandbox_name=orphan.name, isolation_cleanup_pending=True)
        with pytest.raises(IsolationExecutionError, match="pending"):
            reconcile_pending_sandboxes(state._store, PREFIX)
        lease.stop_heartbeat()
        with closing(state._store._connect()) as connection:
            row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state._state_key,)).fetchone()
            payload = state._store._row_payload(row)
            expired_at = time.time() - state._store.lease_timeout_sec - 1
            payload["updated_at"] = expired_at
            state._store._write_row(
                connection,
                state_key=row["state_key"],
                exclusive_group=row["exclusive_group"],
                current_key=row["current_key"],
                owner_token=row["owner_token"],
                task_id=task_id,
                payload=payload,
                updated_at=expired_at,
            )
            connection.commit()
        assert reconcile_pending_sandboxes(state._store, PREFIX) == 1
        assert reconcile_pending_sandboxes(state._store, PREFIX) == 0
        recovered = state._store.read(state._state_key)
        assert recovered["failed"] and not recovered["running"] and not recovered["isolation_cleanup_pending"]
        assert recovered["active_sandbox_name"] is None
        _assert_removed(orphan.name)
        assert survivor.call("reset") == {}


def test_real_blocked_input_does_not_block_timeout_or_cancellation(image):
    source = """
import sys, time
from strategies.api import BaseStrategy
class FrozenInput:
    buffer = None
    def readline(self, *args):
        time.sleep(120)
sys.stdin = FrozenInput()
sys.stdin.buffer = sys.stdin
class Strategy(BaseStrategy): pass
"""
    with DockerStrategySession(image=image, limits=SandboxLimits(timeout_sec=4)) as session:
        session.call("load", source=source)
        started = time.monotonic()
        with pytest.raises(IsolationExecutionError, match="timeout"):
            session.call("features", rows=4_200_001, columns={"value": np.zeros(4_200_001)})
        assert time.monotonic() - started < 20
    _assert_removed(session.name)


def test_real_large_panel_is_transferred_in_full_with_exact_output(image):
    source = """
from strategies.api import BaseStrategy, FeatureBatch
class Strategy(BaseStrategy):
    def compute_features(self, panel):
        return FeatureBatch({"copied": panel.column("value").copy()})
"""
    rows = 4_200_001
    values = np.arange(rows, dtype="float64")
    with DockerStrategySession(image=image) as session:
        session.call("load", source=source)
        result = session.call(
            "features",
            rows=rows,
            columns={"value": values},
            stock_ids=np.zeros(rows, dtype="int64"),
            date_ids=np.arange(rows, dtype="int64"),
        )
        assert result["columns"]["copied"].tobytes() == values.tobytes()
        assert session.transport_metrics["sent_bytes"] > 32 * 1024**2
        assert session.transport_metrics["received_bytes"] > 32 * 1024**2


def test_public_batch_helpers_parameters_and_panel_access_have_real_worker_consumers(image):
    source = """
import numpy as np
from strategies.api import BaseStrategy, FeatureBatch, SignalBatch, PanelView, compute_feature_batch, compute_signal_batch, resolve_declared_parameters, finalize_signals
class Strategy(BaseStrategy):
    STRATEGY_META = {"strategy_contract_version": "2.0", "execution_mode": "panel", "strategy_parameter_specs": {"score": {"type": "int", "default": 2, "min": 1, "max": 3}}, "runtime_parameters": {"score": 3}}
    def compute_features(self, panel: PanelView) -> FeatureBatch:
        assert panel.stock_slice(0) == slice(0, 2)
        assert panel.date_rows(0).tolist() == [0, 2]
        assert panel.series("close").name == "close"
        assert "close" in panel.column_names
        params = resolve_declared_parameters(self.STRATEGY_META)
        def builder(frame):
            frame["score"] = np.full(len(frame), params["score"], dtype="int64")
            return frame
        return compute_feature_batch(panel, builder, strategy_meta=self.STRATEGY_META)
    def compute_signals(self, panel) -> SignalBatch:
        def builder(frame):
            finalized = finalize_signals(frame.copy(), frame["score"].eq(3), frame["score"].eq(0))
            assert finalized["direction"].tolist() == ["buy"] * len(frame)
            return frame["score"].eq(3), frame["score"].eq(0), frame
        return compute_signal_batch(panel, builder)
"""
    payload = {
        "rows": 4,
        "columns": {
            "stock_code": np.asarray(["AAA", "AAA", "BBB", "BBB"], dtype=object),
            "trade_date": np.asarray([0, 1, 0, 1], dtype="datetime64[ns]"),
            "close": np.arange(4, dtype="float64"),
        },
        "stock_ids": np.asarray([0, 0, 1, 1], dtype="int64"),
        "date_ids": np.asarray([0, 1, 0, 1], dtype="int64"),
    }
    with DockerStrategySession(image=image) as session:
        session.call("load", source=source)
        features = session.call("features", **payload)["columns"]
        assert features["score"].dtype == np.dtype("int64")
        np.testing.assert_array_equal(features["score"], [3, 3, 3, 3])
        payload["columns"].update(features)
        signals = session.call("signals", **payload)
        np.testing.assert_array_equal(signals["buy_raw"], [True] * 4)
        np.testing.assert_array_equal(signals["sell_raw"], [False] * 4)


@pytest.mark.parametrize("cancel", [False, True])
def test_actual_web_worker_isolation_cleanup_and_cancellation(image, monkeypatch, tmp_path, cancel):
    import threading

    from app.offline_smoke_service import materialize_offline_smoke_data, offline_smoke_environment
    from web.domains.codex import service
    from web.domains.codex.requests.contract import normalize_request, qualified, request_execution, valid_backtest
    from web.strategies.execution_plan import CodexWorkerSettings, StrategyExecutionPlan
    from web.tasks.backtest_queue import WebWorkerSettings

    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "tasks.sqlite3"))
    monkeypatch.setenv("WEB_CODEX_SANDBOX_IMAGE", image)
    sample = tmp_path / "sample"
    materialize_offline_smoke_data(sample)
    request = normalize_request(
        {
            "requirement": "Engineering fixture",
            "start_date": "20250102",
            "end_date": "20250331",
            "min_return": 0,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }
    )
    task_id = "codex-" + uuid4().hex
    lease = service.runs.run_state(task_id).start_task(total=1, task_id=task_id)
    lease.update_metadata(
        request=request, execution_backend="isolated_preview", artifact_storage_version=2, cancellation_requested=False
    )
    source = tmp_path / "candidate.py"
    root = Path(__file__).resolve().parents[2]
    source.write_text(
        "while True: pass\n"
        if cancel
        else (root / "strategy_library/builtin/offline_smoke.py").read_text(encoding="utf-8"),
        encoding="utf-8",
        newline="\n",
    )
    settings = CodexWorkerSettings.bind(
        WebWorkerSettings(memory_bytes=512 * 1024**2, timeout_sec=60),
        StrategyExecutionPlan(request_execution(request), isolated=True),
    )
    results = []

    def run_worker():
        try:
            results.append(service._backtest(source, tmp_path / "result", request, lease, settings))
        except BaseException as error:
            results.append(error)

    with offline_smoke_environment(sample):
        worker = threading.Thread(target=run_worker)
        worker.start()
        if cancel:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                name = service.get_run(task_id).get("active_sandbox_name")
                if name:
                    found = subprocess.run(
                        ["docker", "ps", "--filter", "name=" + name, "--format", "{{.Names}}"],
                        capture_output=True,
                        text=True,
                        timeout=5,
                        check=True,
                    )
                    if found.stdout.strip() == name:
                        break
                time.sleep(0.1)
            else:
                pytest.fail("actual Web sandbox never started")
            started = time.monotonic()
            service.cancel_run(task_id)
            worker.join(timeout=20)
            assert time.monotonic() - started < 20
        else:
            worker.join(timeout=60)
    assert not worker.is_alive()
    assert len(results) == 1
    if cancel:
        assert isinstance(results[0], service.Cancelled)
        _assert_removed(name)
    else:
        assert isinstance(results[0], dict), results
        assert valid_backtest(results[0], request) and qualified(results[0], request)
    task = service.get_run(task_id)
    assert task.get("isolation_cleanup_pending") is False and task.get("active_sandbox_name") is None
    service.runs.finish(lease, "cancelled" if cancel else "qualified")
    assert service.get_run(task_id)["running"] is False


def test_parent_eof_removes_the_daemon_owned_container(image, tmp_path):
    root = Path(__file__).resolve().parents[2]
    source = tmp_path / "candidate.py"
    source.write_text("while True: pass\n", encoding="utf-8")
    name = "jshs-strategy-" + uuid4().hex
    command = {
        "args": [],
        "selected_stock_codes": [],
        "isolated": {
            "source_path": str(source),
            "output": str(tmp_path / "result"),
            "image": image,
            "container_name": name,
            "memory_bytes": 512 * 1024**2,
            "timeout_sec": 60,
            "request": {"start_date": "20250102", "end_date": "20250331"},
        },
    }
    from strategies.isolation.protocol import encode_message

    flags = (
        {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
        if sys.platform == "win32"
        else {"start_new_session": True}
    )
    with (tmp_path / "worker.log").open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "web.domains.codex.execution.backtest_worker"],
            cwd=root,
            stdin=subprocess.PIPE,
            stdout=log,
            stderr=log,
            **flags,
        )
        try:
            process.stdin.write(encode_message(command))
            process.stdin.flush()
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                result = subprocess.run(
                    ["docker", "ps", "--filter", "name=" + name, "--format", "{{.Names}}"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=True,
                )
                if result.stdout.strip() == name:
                    break
                time.sleep(0.2)
            else:
                pytest.fail("owned sandbox never started")
            process.stdin.close()
            process.wait(timeout=15)
            result = subprocess.run(
                ["docker", "ps", "--all", "--filter", "name=" + name, "--format", "{{.Names}}"],
                capture_output=True,
                text=True,
                timeout=5,
                check=True,
            )
            assert not result.stdout.strip()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            subprocess.run(
                ["docker", "rm", "--force", name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )


def test_real_adapter_preserves_features_signals_and_disables_untrusted_cache(image):
    from strategies.strategy_loader import load_strategy_descriptor

    root = Path(__file__).resolve().parents[2]
    source = (root / "strategy_library/builtin/offline_smoke.py").read_text(encoding="utf-8")
    panel = PricePanel.from_frame(
        pd.DataFrame(
            {
                "stock_code": ["300001.SZ"] * 8,
                "trade_date": pd.bdate_range("2025-01-02", periods=8),
                "open": np.arange(10.0, 18.0),
                "high": np.arange(11.0, 19.0),
                "low": np.arange(9.0, 17.0),
                "close": np.arange(10.5, 18.5),
                "volume": np.full(8, 1000.0),
            }
        )
    )
    expected = load_strategy_descriptor("strategy_library.builtin.offline_smoke")
    with DockerStrategySession(image=image) as session:
        isolated = isolated_descriptor(
            source=source, session=session, owner="strategy_library.generated.isolated_fixture"
        )
        actual_store, expected_store = ColumnStore(panel), ColumnStore(panel)
        actual_view, expected_view = PanelView(panel, actual_store), PanelView(panel, expected_store)
        actual_features = isolated.strategy.compute_features(actual_view)
        expected_features = expected.strategy.compute_features(expected_view)
        assert tuple(actual_features.columns) == tuple(expected_features.columns)
        for name in actual_features.columns:
            np.testing.assert_array_equal(actual_features.columns[name], expected_features.columns[name])
        actual_store.register_features(actual_features)
        expected_store.register_features(expected_features)
        actual_signals = isolated.strategy.compute_signals(actual_view)
        expected_signals = expected.strategy.compute_signals(expected_view)
        np.testing.assert_array_equal(actual_signals.buy_raw, expected_signals.buy_raw)
        np.testing.assert_array_equal(actual_signals.sell_raw, expected_signals.sell_raw)
        assert all(not node.pure and not node.deterministic for node in isolated.plan.feature_plan.nodes)
