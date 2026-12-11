from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from flask import Flask

from backtest.artifacts import ArtifactGenerationError
from config import apply_config_overrides, get_config
from core.contracts.artifacts import ARTIFACT_SCHEMA_VERSION, artifact_schema_fields
from core.frames.pit_identity import PitIdentityError, pit_snapshot_from_root, stable_pit_snapshot_identity
from tests.support.env import try_test_symlink
from web.assistant import service, store
from web.assistant.backtest import prepare_run, run_diagnostic
from web.assistant.context import assistant_root
from web.assistant.routes import create_strategy_assistant_blueprint, diagnostic_files
from web.cache.generation import publish_web_cache_generation, web_cache_current_pointer_path
from web.domains.codex.service import CodexRequestError
from web.http.security import apply_security_response_headers
from web.tasks.progress import TaskOwnershipError

pytestmark = pytest.mark.unit


@pytest.fixture
def setup(monkeypatch, tmp_path):
    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "tasks.sqlite3"))
    monkeypatch.setenv("WEB_STRATEGY_ASSISTANT_ROOT", str(tmp_path / "assistant"))
    monkeypatch.setenv("WEB_ACCESS_TOKEN", "customer-token")
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "operator-token")
    directory = tmp_path / "library/alpha"
    directory.mkdir(parents=True)
    source = "VALUE = 1\n"
    (directory / "strategy.py").write_bytes(source.encode("utf-8"))
    (directory / "config.ini").write_text(
        "[strategy]\nmodule=strategy.py\n[backtest]\nstart_time=20240101\nend_time=20240131\n", encoding="utf-8"
    )
    staging = tmp_path / "staging"
    staging.mkdir()
    meta = {
        **artifact_schema_fields("run_metadata", ARTIFACT_SCHEMA_VERSION),
        "run_id": "original",
        "extra": {"status": "completed"},
        "evaluation_identity": {
            "strategy": {"source": {"sha256": hashlib.sha256(source.encode()).hexdigest()}},
            "resolved_config": {
                "backtest": {"start_time": "20240101", "end_time": "20240131", "universe_prefixes": ["300", "301"]},
                "portfolio": {"engine": "slot_broker", "max_positions": 3},
                "panel": {"daily_fields": ["turnover_rate"]},
                "tushare": {"token": "must-not-leak"},
                "paths": {"signal_data": "/private/path"},
            },
        },
    }
    (staging / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    curve = {
        **artifact_schema_fields("net_value", ARTIFACT_SCHEMA_VERSION),
        "dates": ["2024-01-02", "2024-01-03"],
        "net_value": [1, 1.1],
    }
    (staging / "net_value.json").write_text(json.dumps(curve), encoding="utf-8")
    publish_web_cache_generation(directory, "original", staging)
    monkeypatch.setattr(
        service,
        "account_operation",
        lambda op: {"authenticated": True, "models": [{"id": "test-model", "default": True}]},
    )
    monkeypatch.setattr(service, "_wait_for_memory", lambda *a, **k: None)
    calls = []

    class DeferredThread:
        def __init__(self, target, args, **kwargs):
            calls.append((target, args))

        def start(self):
            pass

    monkeypatch.setattr(service, "threading", SimpleNamespace(Thread=DeferredThread))
    return SimpleNamespace(directory=directory, calls=calls, tmp=tmp_path)


def create(setup, owner="customer", generation="original"):
    return service.create(setup.directory, owner, {"generation_id": generation})


def test_cancel_belongs_to_the_strategy_conversation_owner(setup):
    cid = create(setup)["id"]
    pending = service.send(cid, "customer", "alpha", {"text": "analysis", "request_id": "question-cancel"})
    _, args = setup.calls.pop()
    lease = args[0]
    try:
        for owner, strategy in [("other", "alpha"), ("customer", "other")]:
            with pytest.raises(CodexRequestError) as error:
                store.cancel(cid, owner, strategy)
            assert error.value.status_code == 404
        task = store.state(pending["active_job"])
        assert not task.read().get("cancellation_requested")
        for _ in range(2):
            assert store.cancel(cid, "customer", "alpha")["active_job"] == lease.task_id
        assert task.read()["cancellation_requested"]
    finally:
        lease.cancel(reason="test finished")


def test_context_pins_result_redacts_config_and_never_changes_current(setup):
    before = web_cache_current_pointer_path(setup.directory).read_bytes()
    chat = create(setup)
    root = assistant_root() / chat["id"]
    text = (root / "context/scope.json").read_text(encoding="utf-8")
    assert "must-not-leak" not in text and "/private/path" not in text
    execution = json.loads((root / "context/run_config.json").read_text(encoding="utf-8"))
    assert execution["panel.daily_fields"] == ["turnover_rate"]
    assert "must-not-leak" not in json.dumps(execution)
    assert "panel.daily_fields" not in chat["scope"]["config"]
    assert chat["scope"]["source_matches_run"] and chat["scope"]["config_origin"] == "recorded"
    assert chat["scope"]["config"]["portfolio.max_positions"] == 3
    (setup.directory / "strategy.py").write_text("VALUE = 2\n", encoding="utf-8")
    assert (root / "context/strategy.py").read_text() == "VALUE = 1\n"
    assert web_cache_current_pointer_path(setup.directory).read_bytes() == before
    second = create(setup)
    assert not second["scope"]["can_backtest"]
    assert second["scope"]["recorded_source_hash"] != second["scope"]["source_hash"]
    assert len(second["scope"]["evidence_limits"]) == 3
    with pytest.raises(ArtifactGenerationError):
        create(setup, generation="missing-version")
    assert len(list(assistant_root().iterdir())) == 2


def test_definition_only_is_explicit_and_inputs_are_bounded(setup):
    chat = create(setup, generation="")
    assert chat["scope"]["definition_only"] and not chat["scope"]["generation_id"]
    for bad in ({"path": "/tmp"}, {"generation_id": []}, None):
        with pytest.raises(CodexRequestError):
            service.create(setup.directory, "customer", bad)
    for bad in (
        {"text": "x", "request_id": "x"},
        {"text": "", "request_id": "abcdefgh"},
        {"text": "x" * 12001, "request_id": "abcdefgh"},
        {"text": "x", "request_id": "abcdefgh", "thread_id": "stolen"},
    ):
        with pytest.raises(CodexRequestError):
            service.send(chat["id"], "customer", "alpha", bad)


def test_diagnostic_execution_retains_recorded_costs_and_portfolio_settings(setup, monkeypatch):
    from web.library.evaluation_identity import _resolved_execution_config
    from web.library.metadata import _parse_strategy_config
    from web.runs.config import build_library_run_overrides

    base = get_config()
    historical = {
        "transaction_cost.enable": True,
        "transaction_cost.commission_rate": 0.0009,
        "transaction_cost.min_commission": 9.0,
        "transaction_cost.stamp_duty_rate": 0.0019,
        "transaction_cost.slippage_bps": 21.0,
        "transaction_cost.include_buy_commission": False,
        "transaction_cost.include_sell_commission": False,
        "portfolio.empty_reentry_mode": "staggered",
        "portfolio.max_per_group_per_day": 2,
        "portfolio.enable_group_diversify": True,
        "run.topn_candidate_factor": 4.0,
    }
    staging = setup.tmp / "staging"
    meta = json.loads((staging / "meta.json").read_text())
    meta["evaluation_identity"]["resolved_config"] = _resolved_execution_config(base, historical)
    (staging / "meta.json").write_text(json.dumps(meta))
    publish_web_cache_generation(setup.directory, "historical-costs", staging)
    changed = apply_config_overrides(
        base, {"transaction_cost.commission_rate": 0.0001, "transaction_cost.slippage_bps": 1}
    )
    monkeypatch.setattr("web.assistant.context.get_config", lambda: changed)
    chat = create(setup, generation="historical-costs")
    library, _ = prepare_run(assistant_root() / chat["id"], "cost-check", {})
    overrides = build_library_run_overrides(_parse_strategy_config(library / "alpha/config.ini"), output_root=library)
    actual = apply_config_overrides(changed, overrides)
    expected = apply_config_overrides(base, historical)
    assert actual.transaction_cost == expected.transaction_cost
    assert actual.portfolio == expected.portfolio
    assert actual.run.topn_candidate_factor == 4.0
    assert "mysql.password" not in overrides and "tushare.token" not in overrides


def _pit_fixture(root: Path, snapshot_id: str) -> dict:
    target = root / "versions" / snapshot_id
    target.mkdir(parents=True)
    data = b"stock_code,effective_from,available_at,active\n000001.SZ,2024-01-01,2024-01-01,1\n"
    (target / "universe.csv").write_bytes(data)
    manifest = {
        "schema_version": 1,
        "snapshot_id": snapshot_id,
        "version": "v1",
        "datasets": {
            "universe": {"path": "universe.csv", "format": "csv", "sha256": hashlib.sha256(data).hexdigest(), "rows": 1}
        },
    }
    (target / "manifest.json").write_text(json.dumps(manifest))
    return pit_snapshot_from_root(root, snapshot_id=snapshot_id, verify_content=True)


def test_incomplete_existing_conversation_cannot_inherit_new_service_costs(setup):
    chat = create(setup)
    root = assistant_root() / chat["id"]
    path = root / "context/run_config.json"
    config = json.loads(path.read_text())
    config.pop("transaction_cost.commission_rate")
    path.write_text(json.dumps(config))
    with pytest.raises(ValueError, match="执行配置不完整.*新建分析"):
        prepare_run(root, "old-conversation", {})
    assert not (root / "runs").exists()


@pytest.mark.parametrize("location", ["config", "cache_config", "current_locator", "missing"])
def test_diagnostic_freezes_recorded_pit_identity_and_rejects_changed_data(setup, monkeypatch, location):
    pit_root = setup.tmp / "pit"
    old = _pit_fixture(pit_root, "old")
    _pit_fixture(pit_root, "new")
    (pit_root / "current.json").write_text(
        json.dumps({"snapshot_id": "new", "manifest_path": "versions/new/manifest.json"})
    )
    staging = setup.tmp / "staging"
    meta = json.loads((staging / "meta.json").read_text())
    meta["pit_snapshot"] = stable_pit_snapshot_identity(old)
    if location == "config":
        meta["config"] = {"panel": {"pit_snapshot_root": str(pit_root)}}
    elif location == "cache_config":
        meta["cache_config"] = {"static": {"strategy_overrides": {"panel.pit_snapshot_root": str(pit_root)}}}
    current = apply_config_overrides(
        get_config(),
        {
            "panel.pit_snapshot_root": str(pit_root) if location == "current_locator" else "",
            "panel.pit_snapshot_id": "new" if location == "current_locator" else "",
            "panel.pit_snapshot_version": "",
        },
    )
    monkeypatch.setattr("web.assistant.context.get_config", lambda: current)
    (staging / "meta.json").write_text(json.dumps(meta))
    publish_web_cache_generation(setup.directory, "pit-history", staging)
    chat = create(setup, generation="pit-history")
    root = assistant_root() / chat["id"]
    if location == "missing":
        assert not chat["scope"]["can_backtest"]
        with pytest.raises(ValueError, match="PIT"):
            prepare_run(root, "unavailable", {})
        return
    assert chat["scope"]["can_backtest"]
    assert chat["scope"]["pit_identity_hash"] == old["identity_hash"]
    assert str(pit_root) not in json.dumps(chat)
    library, _ = prepare_run(root, "verified", {})
    assert old["manifest_path"] in (library / "alpha/config.ini").read_text()
    (Path(old["dataset_base"]) / "universe.csv").write_text("changed after freezing")
    with pytest.raises(PitIdentityError, match="hash mismatch"):
        prepare_run(root, "tampered", {})


def test_native_thread_resumes_after_real_gateway_feedback_and_across_questions(setup):
    cid = create(setup)["id"]
    pointer = web_cache_current_pointer_path(setup.directory).read_bytes()
    sent = {"text": "为什么没有成交，请重新验证", "request_id": "question-001"}
    service.send(cid, "customer", "alpha", sent)
    assert service.send(cid, "customer", "alpha", sent)["active_job"]
    assert len(setup.calls) == 1
    seen, closed = [], []
    request_id = "a" * 32

    class Bridge:
        def call(self, op, **kwargs):
            seen.append(kwargs)
            kwargs["checkpoint"]()
            kwargs["on_event"]({"kind": "session", "thread_id": "native-thread", "runtime_version": "1"})
            kwargs["on_event"]({"kind": "reply", "text": "正在核对订单"})
            assert store.get(cid, "customer", "alpha")["messages"][-1]["text"] == "正在核对订单"
            if len(seen) == 1:
                (Path(kwargs["root"]) / "analysis/requests" / (request_id + ".json")).write_text(
                    '{"start_time":"20240102"}'
                )
                return {"response": "已提交诊断"}
            return {"response": "历史记录中没有成交，诊断结果需要结合订单原因分析。"}

        def close(self):
            closed.append(True)

    def backtest(root, identity, dates, lease, checkpoint):
        assert closed and len(closed) == len(seen)
        checkpoint()
        assert identity == request_id and dates == {"start_time": "20240102"}
        return {"request_id": identity, "status": "completed", "kind": "diagnostic_backtest"}

    target, args = setup.calls.pop()
    target(*args, bridge_factory=Bridge, backtest=backtest)
    result = store.get(cid, "customer", "alpha")
    assert result["thread_id"] == "native-thread" and result["messages"][-1]["status"] == "complete"
    assert seen[1]["thread_id"] == "native-thread" and "可信执行反馈" in seen[1]["prompt"]
    assert result["messages"][-1]["artifacts"][0]["status"] == "completed"
    assert not result.get("active_job") and "thread_id" not in store.public(result)
    assert web_cache_current_pointer_path(setup.directory).read_bytes() == pointer
    service.send(cid, "customer", "alpha", {"text": "那择时条件呢", "request_id": "question-002"})
    target, args = setup.calls.pop()
    target(*args, bridge_factory=Bridge, backtest=backtest)
    assert seen[-1]["thread_id"] == "native-thread"
    assert store.get(cid, "customer", "alpha")["messages"][-1]["status"] == "complete"


def test_diagnostic_budget_exhaustion_records_rejections_and_finishes_the_turn(setup, monkeypatch):
    monkeypatch.setattr(service, "MAX_BACKTESTS", 1)
    cid = create(setup)["id"]
    service.send(cid, "customer", "alpha", {"text": "核对成交", "request_id": "diagnostic-budget"})
    execute, args = setup.calls.pop()
    first, second = "a" * 32, "b" * 32
    requests = iter((first, second))
    closed, executed = [], []

    class Bridge:
        def call(self, op, **kwargs):
            self.request_id = next(requests)
            (Path(kwargs["root"]) / "analysis/requests" / (self.request_id + ".json")).write_text(
                "{}", encoding="utf-8"
            )
            return {"response": "已提交"}

        def close(self):
            closed.append(self.request_id)

    def diagnostic(root, run_id, dates, lease, checkpoint):
        assert closed[-1] == run_id
        checkpoint()
        executed.append(run_id)
        return {"status": "completed", "kind": "diagnostic_backtest"}

    execute(*args, bridge_factory=Bridge, backtest=diagnostic)
    payload = store.get(cid, "customer", "alpha")
    reply = payload["messages"][-1]
    assert closed == [first, second] and executed == [first]
    assert payload["processed_requests"] == [first, second]
    assert [item["status"] for item in reply["artifacts"]] == ["completed", "rejected"]
    assert "已达上限" in reply["artifacts"][1]["error"]
    assert (reply["status"], reply["error"]) == ("error", "诊断请求过多，请新建问题并缩小分析范围")
    assert not payload.get("active_job")
    assert not store.state(args[0].task_id).snapshot()["running"]


@pytest.mark.parametrize("cancel_at_commit", [False, True])
def test_cancel_checks_lease_and_rejects_late_reply(setup, monkeypatch, cancel_at_commit):
    cid = create(setup)["id"]
    service.send(cid, "customer", "alpha", {"text": "分析", "request_id": "question-001"})
    target, args = setup.calls.pop()

    if cancel_at_commit:
        original_update = store.update_reply

        def cancel_before_reply(*args, status=None, **kwargs):
            if status == "complete":
                store.cancel(cid, "customer", "alpha")
            return original_update(*args, status=status, **kwargs)

        monkeypatch.setattr(store, "update_reply", cancel_before_reply)

    class CancelBridge:
        def call(self, op, **kwargs):
            if not cancel_at_commit:
                store.cancel(cid, "customer", "alpha")
            return {"response": "不得发布的晚到回答"}

        def close(self):
            pass

    target(*args, bridge_factory=CancelBridge)
    result = store.get(cid, "customer", "alpha")
    assert result["messages"][-1]["status"] == "cancelled"
    assert "晚到回答" not in json.dumps(result)
    lease = args[0]
    with pytest.raises(TaskOwnershipError):
        store.mutate(cid, "customer", "alpha", lambda value: value.update(title="stale"), lease=lease)


def test_expired_analysis_lease_cannot_commit_reply_before_reconciliation(setup, monkeypatch):
    cid = create(setup)["id"]
    service.send(cid, "customer", "alpha", {"text": "分析", "request_id": "question-expiry"})
    _, args = setup.calls.pop()
    lease = args[0]
    lease.stop_heartbeat()
    expiry = time.time() + store.state(lease.task_id).task_store.lease_timeout_sec + 1
    monkeypatch.setattr("web.tasks.store.time", SimpleNamespace(time=lambda: expiry, sleep=time.sleep))

    with pytest.raises(TaskOwnershipError, match="ownership lost"):
        store.update_reply(cid, "customer", "alpha", lease=lease, status="complete", text="晚到回答")

    with store.connection() as conn:
        pending = store.read(conn, cid, "customer", "alpha")
    assert pending["active_job"] == lease.task_id
    assert pending["messages"][-1]["status"] == "streaming"
    recovered = store.get(cid, "customer", "alpha")
    assert "active_job" not in recovered
    assert recovered["messages"][-1]["status"] == "error"


def test_close_failure_finishes_the_reply_and_releases_the_lease(setup):
    cid = create(setup)["id"]
    service.send(cid, "customer", "alpha", {"text": "分析", "request_id": "question-close"})
    target, args = setup.calls.pop()
    closed = []

    class BrokenBridge:
        def call(self, op, **kwargs):
            return {"response": "本轮的回答"}

        def close(self):
            closed.append(True)
            raise RuntimeError("无法关闭分析进程")

    target(*args, bridge_factory=BrokenBridge)

    result = store.get(cid, "customer", "alpha")
    assert closed == [True]
    assert "active_job" not in result
    assert result["messages"][-1]["status"] == "error"
    assert result["messages"][-1]["error"] == "无法关闭分析进程"
    assert not store.state(args[0].task_id).snapshot()["running"]


@pytest.mark.parametrize("stage", ["before_model", "model_session", "diagnostic", "completion"])
def test_replaced_active_turn_refuses_late_activity(setup, monkeypatch, stage):
    cid = create(setup)["id"]
    service.send(cid, "customer", "alpha", {"text": "分析", "request_id": "question-stale"})
    target, args = setup.calls.pop()
    lease = args[0]
    new_job = "replacement-job"
    new_reply = {"role": "assistant", "job": new_job, "status": "streaming", "text": "新问题", "artifacts": []}
    request_id = "a" * 32

    def replace_reply(payload):
        payload["active_job"] = new_job
        payload["thread_id"] = "replacement-thread"
        payload["messages"].append(new_reply)

    def supersede():
        store.mutate(cid, "customer", "alpha", replace_reply, lease=lease)

    class Bridge:
        def call(self, op, **kwargs):
            if stage == "before_model":
                pytest.fail("a replaced turn reached the model")
            if stage == "model_session":
                supersede()
                kwargs["on_event"]({"kind": "session", "thread_id": "previous-thread", "runtime_version": "1"})
            if stage == "diagnostic":
                path = Path(kwargs["root"]) / "analysis/requests" / f"{request_id}.json"
                path.write_text("{}", encoding="utf-8")
            return {"response": "已失去所有权的回答"}

        def close(self):
            pass

    def backtest(root, identity, dates, lease, checkpoint):
        assert stage == "diagnostic" and identity == request_id
        supersede()
        return {"kind": "diagnostic_backtest", "request_id": identity, "status": "completed"}

    if stage == "before_model":
        supersede()
    if stage == "completion":
        original_update = store.update_reply

        def replace_before_reply(*args, status=None, **kwargs):
            if status == "complete":
                supersede()
            return original_update(*args, status=status, **kwargs)

        monkeypatch.setattr(store, "update_reply", replace_before_reply)

    target(*args, bridge_factory=Bridge, backtest=backtest)

    with store.connection() as conn:
        result = store.read(conn, cid, "customer", "alpha")
    assert result["active_job"] == new_job
    assert result["thread_id"] == "replacement-thread" and "runtime_version" not in result
    assert result["messages"][-1] == new_reply
    assert result["processed_requests"] == []
    assert not store.state(lease.task_id).snapshot()["running"]


def test_restart_recovery_exclusion_and_idempotence(setup):
    cid = create(setup)["id"]
    data = {"text": "分析", "request_id": "question-001"}
    service.send(cid, "customer", "alpha", data)
    with pytest.raises(CodexRequestError, match="同一请求编号"):
        service.send(cid, "customer", "alpha", {**data, "text": "其他问题"})
    with pytest.raises(CodexRequestError, match="等待本轮"):
        service.send(cid, "customer", "alpha", {**data, "request_id": "question-002"})
    other = create(setup)["id"]
    with pytest.raises(CodexRequestError, match="当前正在"):
        service.send(other, "customer", "alpha", data)
    _, args = setup.calls.pop()
    args[0].cancel(reason="模拟 Web 重启")
    assert store.get(cid, "customer", "alpha")["messages"][-1]["status"] == "error"
    assert len(service.send(cid, "customer", "alpha", data)["messages"]) == 2


@pytest.mark.parametrize("first_completes", [False, True])
@pytest.mark.parametrize("same_question", [False, True])
def test_concurrent_request_id_is_rechecked_after_admission(setup, monkeypatch, first_completes, same_question):
    cid = create(setup)["id"]
    identity = {"text": "同一轮分析", "request_id": "question-race"}
    retry = {**identity, "text": " 同一轮分析 " if same_question else "同编号的其他问题"}
    read_account = service.account_operation
    earlier = []
    first_worker = []

    class Bridge:
        def call(self, op, **kwargs):
            return {"response": "已分析"}

        def close(self):
            pass

    def submit_first_request_during_account_check(operation):
        with monkeypatch.context() as patch:
            patch.setattr(service, "account_operation", read_account)
            service.send(cid, "customer", "alpha", identity)
        target, args = setup.calls.pop()
        first_worker.append((target, args))
        if first_completes:
            target(*args, bridge_factory=Bridge)
        earlier.append(store.get(cid, "customer", "alpha"))
        return read_account(operation)

    monkeypatch.setattr(service, "account_operation", submit_first_request_during_account_check)
    try:
        if same_question:
            response = service.send(cid, "customer", "alpha", retry)
            assert response == store.public(earlier[0])
        else:
            with pytest.raises(CodexRequestError, match="同一请求编号") as error:
                service.send(cid, "customer", "alpha", retry)
            assert error.value.status_code == 409
        assert not setup.calls
        assert store.get(cid, "customer", "alpha") == earlier[0]
    finally:
        if first_worker and not first_completes:
            target, args = first_worker[0]
            target(*args, bridge_factory=Bridge)
        for _, args in setup.calls:
            args[0].cancel(reason="测试任务清理")
        setup.calls.clear()

    monkeypatch.setattr(service, "account_operation", read_account)
    service.send(cid, "customer", "alpha", {"text": "下一轮", "request_id": "question-next"})
    target, args = setup.calls.pop()
    target(*args, bridge_factory=Bridge)


def test_new_question_does_not_execute_requests_left_by_interrupted_turn(setup):
    cid = create(setup)["id"]
    identity = "b" * 32
    root = assistant_root() / cid
    request = root / "analysis/requests" / f"{identity}.json"
    request.write_text("{}")
    run = root / "runs" / identity
    run.mkdir(parents=True)
    (run / "summary.json").write_text(json.dumps({"request_id": identity, "status": "completed"}), encoding="utf-8")
    service.send(cid, "customer", "alpha", {"text": "继续解释", "request_id": "question-new"})

    class Bridge:
        def call(self, op, **kwargs):
            return {"response": "已根据现有证据解释。"}

        def close(self):
            pass

    def unexpected_backtest(*args):
        pytest.fail("a new question executed an old diagnostic request")

    target, args = setup.calls.pop()
    target(*args, bridge_factory=Bridge, backtest=unexpected_backtest)
    result = store.get(cid, "customer", "alpha")
    assert identity in result["processed_requests"]
    assert diagnostic_files(root, result) == {}
    assert result["messages"][-1]["status"] == "complete"


def test_route_auth_origin_owner_strategy_isolation_and_downloads(setup, monkeypatch):
    app = Flask(__name__)
    app.register_blueprint(
        create_strategy_assistant_blueprint(lambda: setup.directory.parent, lambda name: name in {"alpha", "beta"})
    )
    app.after_request(apply_security_response_headers)
    client = app.test_client()
    base = "/api/strategies/alpha/assistant"
    headers = {"X-Web-Admin-Token": "operator-token"}
    assert client.get(base + "/conversations").status_code == 401
    assert client.get(base + "/conversations", headers={"X-Web-Access-Token": "customer-token"}).status_code == 401
    assert (
        client.get(base + "/conversations", headers={**headers, "Origin": "https://attacker.invalid"}).status_code
        == 403
    )
    response = client.post(base + "/conversations", headers=headers, json={"generation_id": "original"})
    assert response.status_code == 201
    assert response.headers["Cache-Control"] == "no-store"
    assert "HttpOnly" in response.headers["Set-Cookie"] and "SameSite=Strict" in response.headers["Set-Cookie"]
    chat = response.get_json()["conversation"]
    url = base + "/conversations/" + chat["id"]
    stranger = app.test_client()
    assert stranger.get(url, headers=headers).status_code == 404
    (setup.directory.parent / "beta").mkdir()
    assert client.get(url.replace("/alpha/", "/beta/"), headers=headers).status_code == 404
    analysis = assistant_root() / chat["id"] / "analysis"
    (analysis / "report.html").write_text('<script>alert("unsafe")</script>', encoding="utf-8")
    file_link = try_test_symlink(analysis / "escape.txt", setup.directory / "strategy.py")
    listing = client.get(url + "/files", headers=headers).get_json()["files"]
    assert [item["path"] for item in listing] == ["report.html"]
    download = client.get(url + "/files/report.html", headers=headers)
    assert download.status_code == 200 and "attachment" in download.headers["Content-Disposition"]
    assert download.mimetype == "application/octet-stream" and "sandbox" in download.headers["Content-Security-Policy"]
    if file_link:
        assert client.get(url + "/files/escape.txt", headers=headers).status_code == 404
    if try_test_symlink(analysis / "linked", analysis, directory=True):
        assert client.get(url + "/files/linked/report.html", headers=headers).status_code == 404
    assert client.get(url + "/files/requests/x.json", headers=headers).status_code == 404
    assert client.post(url + "/messages", headers=headers, data="x" * 65537).status_code == 413
    monkeypatch.setattr("web.assistant.routes.account_operation", service.account_operation)
    assert client.get(base + "/status", headers=headers).get_json()["authenticated"]
    assert client.get(base.replace("alpha", "missing") + "/status", headers=headers).status_code == 404


@pytest.mark.parametrize("success", [True, False])
def test_diagnostic_summaries_and_result_files_are_downloadable_only_by_the_owner(setup, monkeypatch, success):
    app = Flask(__name__)
    app.register_blueprint(
        create_strategy_assistant_blueprint(lambda: setup.directory.parent, lambda name: name == "alpha")
    )
    app.after_request(apply_security_response_headers)
    client = app.test_client()
    headers = {"X-Web-Admin-Token": "operator-token"}
    base = "/api/strategies/alpha/assistant/conversations"
    chat = client.post(base, headers=headers, json={"generation_id": "original"}).get_json()["conversation"]
    cid = chat["id"]
    root = assistant_root() / cid
    identity = "a" * 32

    class Worker:
        def __init__(self, *, library_root, **kwargs):
            self.library_root = library_root

        def submit(self, name, *args):
            if success:
                publish_web_cache_generation(self.library_root / name, "diagnostic", setup.tmp / "staging")

        def poll(self, timeout):
            return {"status": "completed" if success else "failed", "error": None if success else "fixture failure"}

        def close(self, **kwargs):
            pass

    monkeypatch.setattr("web.assistant.backtest._wait_for_memory", lambda *a, **k: None)
    summary = run_diagnostic(root, identity, {}, None, lambda: None, worker_factory=Worker)
    with store.connection() as conn:
        owner = conn.execute("SELECT owner FROM strategy_assistant_conversations WHERE id=?", (cid,)).fetchone()[
            "owner"
        ]

    def save_recorded_diagnostic(value):
        value["processed_requests"].append(identity)
        value["messages"].append(
            {"role": "assistant", "status": "complete", "text": "诊断结果", "artifacts": [summary]}
        )

    store.mutate(cid, owner, "alpha", save_recorded_diagnostic)
    spoofed = root / "analysis/runs" / identity
    spoofed.mkdir(parents=True)
    (spoofed / "summary.json").write_text('{"status":"spoofed"}')
    url = base + "/" + cid + "/files"
    expected = [f"runs/{identity}/summary.json"]
    if success:
        expected.append(f"runs/{identity}/net_value.json")
    listed = client.get(url, headers=headers).get_json()["files"]
    assert sorted(item["path"] for item in listed) == sorted(expected)
    for item in listed:
        with client.get(url + "/" + item["path"], headers=headers) as response:
            assert response.status_code == 200
            assert response.headers["Cache-Control"] == "no-store"
            assert "attachment" in response.headers["Content-Disposition"]
            assert response.headers["Content-Security-Policy"] == "sandbox; default-src 'none'"
        assert app.test_client().get(url + "/" + item["path"], headers=headers).status_code == 404
        assert client.get(url + "/" + item["path"]).status_code == 401
    with client.get(url + f"/runs/{identity}/summary.json", headers=headers) as downloaded:
        assert json.loads(downloaded.data) == summary
    for private in (
        "meta.json",
        "worker/worker.log",
        "library/alpha/config.ini",
        "library/alpha/strategy.py",
        "../context/run_config.json",
    ):
        assert client.get(url + f"/runs/{identity}/{private}", headers=headers).status_code == 404
    store.mutate(cid, owner, "alpha", lambda value: value.update(active_job="download-lock"))
    lease = store.state("download-lock").start_task(total=1, task_id="download-lock")
    try:
        assert client.get(url + f"/runs/{identity}/summary.json", headers=headers).status_code == 409
    finally:
        lease.finish()
        store.mutate(cid, owner, "alpha", lambda value: value.pop("active_job"))
    (root / "runs" / identity / "summary.json").unlink()
    try_test_symlink(root / "runs" / identity / "summary.json", root / "context/run_config.json")
    assert client.get(url + f"/runs/{identity}/summary.json", headers=headers).status_code == 404
