from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.runtime_bootstrap_service as bootstrap_module
from app import backtest_session_service as session_service
from app.runtime import RunPreparation, RuntimeContext
from app.runtime_request import RuntimeRequest, SessionRequest
from backtest.artifacts import ArtifactPolicy
from backtest.engines.contracts import resolve_execution
from core.caching.plan_cache import ExecutionCache
from core.exceptions import DataValidationError
from core.logging import close_run_logger

pytestmark = pytest.mark.unit


class _LoggerStub:
    def __init__(self) -> None:
        self.warnings: list[tuple[str, tuple[object, ...]]] = []
        self.errors: list[tuple[str, tuple[object, ...]]] = []
        self.infos: list[tuple[str, tuple[object, ...]]] = []
        self.exceptions: list[tuple[str, tuple[object, ...]]] = []

    def warning(self, msg: str, *args) -> None:
        self.warnings.append((msg, args))

    def error(self, msg: str, *args) -> None:
        self.errors.append((msg, args))

    def info(self, msg: str, *args) -> None:
        self.infos.append((msg, args))

    def exception(self, msg: str, *args) -> None:
        self.exceptions.append((msg, args))


@pytest.mark.parametrize("resident", [False, True])
def test_session_builder_preserves_request_identity_through_kwargs_wrapper(tmp_path: Path, resident: bool) -> None:
    cfg = SimpleNamespace(
        paths=SimpleNamespace(signal_data=tmp_path / "default" / "signal_data"),
        strategy=SimpleNamespace(module="strategy_library.builtin.offline_smoke"),
    )
    runtime_request = (
        RuntimeRequest(
            config=cfg, output_policy=ArtifactPolicy.NONE, run_id="explicit-session", output_root=tmp_path / "requested"
        )
        if resident
        else None
    )
    request = SessionRequest(runtime_request) if runtime_request else SessionRequest.from_config(cfg)
    service = bootstrap_module.RuntimeBootstrapService()
    cache = ExecutionCache()

    def build_runtime(*args, **kwargs):
        return service.build_runtime(*args, **kwargs)

    ctx = session_service._build_session_context(
        request,
        raw_print=lambda *args: None,
        bootstrap=SimpleNamespace(build_runtime=build_runtime),
        resources=SimpleNamespace(request=request.runtime, execution_cache=cache),
    )
    try:
        if runtime_request is not None:
            assert ctx.run_id == runtime_request.run_id
            assert ctx.output_root == runtime_request.output_root
        else:
            assert ctx.run_id
            assert ctx.output_root == cfg.paths.signal_data.parent
        assert ctx.run_meta_dir == ctx.output_root / "run_meta"
        assert ctx.cfg is request.config
        assert ctx.runtime_request is request.runtime
        assert ctx.execution_cache is cache
    finally:
        close_run_logger(ctx.logger)


def test_session_identity_is_not_silently_dropped_for_an_incompatible_bootstrap(tmp_path: Path) -> None:
    calls: list[str] = []

    def build_runtime(cfg, *, raw_print, warn_collector):
        calls.append("built")
        return SimpleNamespace()

    request = SessionRequest(
        RuntimeRequest(config=SimpleNamespace(), output_policy=ArtifactPolicy.NONE, output_root=tmp_path)
    )
    with pytest.raises(TypeError, match="run_id"):
        session_service._build_session_context(
            request,
            raw_print=lambda *args: None,
            bootstrap=SimpleNamespace(build_runtime=build_runtime),
            resources=SimpleNamespace(request=request.runtime, execution_cache=None),
        )
    assert calls == []


@pytest.mark.parametrize("resident", [False, True])
def test_session_load_policy_survives_kwargs_wrappers(resident: bool, monkeypatch, tmp_path: Path) -> None:
    ctx = _make_ctx()
    strategy, spec, risk = object(), object(), object()
    loads: list[bool] = []

    def load_descriptor(module_name, *, engine, reload_module):
        loads.append(reload_module)
        return SimpleNamespace(strategy=strategy)

    monkeypatch.setattr(bootstrap_module, "load_strategy_descriptor", load_descriptor)
    service = bootstrap_module.RuntimeBootstrapService()

    def load_strategy(*args, **kwargs):
        return service.load_strategy_or_fail(*args, **kwargs)

    bootstrap = SimpleNamespace(
        load_strategy_or_fail=load_strategy,
        clear_outputs_if_needed=lambda ctx: None,
        log_strategy_contract=lambda ctx, strategy: (spec, risk),
    )
    stage = session_service._FailureStage()
    preparation = session_service._prepare_session_strategy(
        ctx, bootstrap=bootstrap, event_logger=None, descriptor=None, reload_module=not resident, stage=stage
    )
    assert preparation.ready and ctx.preparation.strategy is strategy
    assert ctx.strategy_spec is spec and ctx.risk_cfg is risk
    assert loads == [not resident]


def _make_ctx(*, quiet: bool = True, universe_prefixes: tuple[str, ...] = ("300", "688")) -> RuntimeContext:
    return RuntimeContext(
        _inputs=RunPreparation(
            cfg=SimpleNamespace(
                run=SimpleNamespace(quiet=quiet, compute_metrics=False, build_topn_trade_segments_report=False),
                backtest=SimpleNamespace(universe_prefixes=universe_prefixes, exclude_bj=True, exclude_st=True),
                strategy=SimpleNamespace(module="strategy_library.builtin.offline_smoke"),
            ),
            execution=resolve_execution("legacy", "curve"),
        ),
        start_ts=0.0,
        run_id="bootstrap_test",
        output_root=None,
        run_meta_dir=Path("output/run_meta"),
        tag_log_path=Path("output/logs/bootstrap_test.log"),
        raw_print=lambda *args: None,
        logger=_LoggerStub(),
        warn_collector=SimpleNamespace(emit_summary=lambda raw_print: None),
        meta=None,
    )


def test_build_runtime_layout_keeps_run_log_with_run_metadata(tmp_path: Path) -> None:
    cfg = SimpleNamespace(paths=SimpleNamespace(signal_data=tmp_path / "output" / "pipeline" / "signal_data"))

    output_root, run_meta_dir, log_path = bootstrap_module._build_runtime_layout(cfg, run_id="run-001")

    assert output_root == tmp_path / "output" / "pipeline"
    assert run_meta_dir == output_root / "run_meta"
    assert log_path == run_meta_dir / "backtest_run-001.log"


def test_validate_and_log_config_marks_failed_once(monkeypatch) -> None:
    service = bootstrap_module.RuntimeBootstrapService()
    ctx = _make_ctx()
    emitted: list[str] = []
    warn_summary_calls: list[int] = []
    failed_reasons: list[str] = []

    ctx.raw_print = lambda msg: emitted.append(msg)
    ctx.warn_collector = SimpleNamespace(emit_summary=lambda raw_print: warn_summary_calls.append(1))

    monkeypatch.setattr(
        bootstrap_module, "validate_config", lambda cfg, *, engine_catalog, execution: (["bad config"], ["warn config"])
    )
    monkeypatch.setattr(
        bootstrap_module,
        "write_failed_metadata",
        lambda ctx_arg, *, reason, strategy_meta=None, risk_cfg=None: (
            failed_reasons.append(reason),
            {"extra": {"status": "failed"}},
        )[-1],
    )

    ok = service.validate_and_log_config(ctx)

    assert ok is False
    assert ctx.meta == {"extra": {"status": "failed"}}
    assert failed_reasons == ["config_validation"]
    assert warn_summary_calls == [1]
    assert emitted == ["[WARN] warn config", "[ERROR] bad config"]


def test_load_strategy_or_fail_marks_failed_once(monkeypatch) -> None:
    service = bootstrap_module.RuntimeBootstrapService()
    ctx = _make_ctx()
    emitted: list[str] = []
    warn_summary_calls: list[int] = []
    failed_reasons: list[str] = []

    ctx.raw_print = lambda msg: emitted.append(msg)
    ctx.warn_collector = SimpleNamespace(emit_summary=lambda raw_print: warn_summary_calls.append(1))

    def _raise_load(module_name: str, **kwargs):
        assert kwargs == {"engine": "v1", "reload_module": True}
        raise RuntimeError(f"boom:{module_name}")

    monkeypatch.setattr(bootstrap_module, "load_strategy_descriptor", _raise_load)
    monkeypatch.setattr(
        bootstrap_module,
        "write_failed_metadata",
        lambda ctx_arg, *, reason, strategy_meta=None, risk_cfg=None: (
            failed_reasons.append(reason),
            {"extra": {"status": "failed"}},
        )[-1],
    )

    strategy = service.load_strategy_or_fail(ctx)

    assert strategy is None
    assert ctx.meta == {"extra": {"status": "failed"}}
    assert failed_reasons == ["load_strategy.loader: boom:strategy_library.builtin.offline_smoke"]
    assert warn_summary_calls == [1]
    assert emitted == [
        "[ERROR] 无法加载策略: boom:strategy_library.builtin.offline_smoke",
        "请检查 config.ini 的 [strategy] module 配置或 STRATEGY_MODULE 环境变量",
    ]


def test_load_strategy_or_fail_records_descriptor_loader_stage(monkeypatch) -> None:
    service = bootstrap_module.RuntimeBootstrapService()
    ctx = _make_ctx()
    failed_reasons: list[str] = []
    ctx.raw_print = lambda _msg: None
    ctx.warn_collector = SimpleNamespace(emit_summary=lambda _raw_print: None)

    def _raise_load(module_name: str, **kwargs):
        assert kwargs == {"engine": "v1", "reload_module": True}
        raise SyntaxError(f"bad source:{module_name}")

    monkeypatch.setattr(bootstrap_module, "load_strategy_descriptor", _raise_load)
    monkeypatch.setattr(
        bootstrap_module,
        "write_failed_metadata",
        lambda ctx_arg, *, reason, strategy_meta=None, risk_cfg=None: (
            failed_reasons.append(reason),
            {"extra": {"status": "failed", "reason": reason}},
        )[-1],
    )

    assert service.load_strategy_or_fail(ctx) is None
    assert failed_reasons == ["load_strategy.loader: bad source:strategy_library.builtin.offline_smoke"]


def test_load_strategy_or_fail_publishes_loaded_descriptor(monkeypatch) -> None:
    service = bootstrap_module.RuntimeBootstrapService()
    ctx = _make_ctx()
    strategy = object()
    descriptor = SimpleNamespace(strategy=strategy)
    calls: list[tuple[str, dict[str, object]]] = []

    def _load(module_name: str, **kwargs):
        calls.append((module_name, kwargs))
        return descriptor

    monkeypatch.setattr(bootstrap_module, "load_strategy_descriptor", _load)

    assert service.load_strategy_or_fail(ctx) is strategy
    assert ctx.strategy_descriptor is descriptor
    assert calls == [("strategy_library.builtin.offline_smoke", {"engine": "v1", "reload_module": True})]


def test_log_run_start_uses_all_when_universe_prefixes_empty() -> None:
    service = bootstrap_module.RuntimeBootstrapService()
    ctx = _make_ctx(universe_prefixes=())

    service.log_run_start(ctx)

    assert len(ctx.logger.infos) == 1
    msg, args = ctx.logger.infos[0]
    assert "run_start run_id=%s module=%s universe_prefixes=%s exclude_bj=%s exclude_st=%s" == msg
    assert args[2] == "ALL"


def test_log_run_start_uses_raw_print_when_not_quiet() -> None:
    service = bootstrap_module.RuntimeBootstrapService()
    emitted: list[str] = []
    ctx = _make_ctx(quiet=False)
    ctx.raw_print = lambda msg: emitted.append(msg)

    service.log_run_start(ctx)

    assert emitted == ["[RUN] compute_metrics=False topn_trade_segments_report=False"]


def test_clear_outputs_if_needed_emits_scoped_messages(monkeypatch) -> None:
    service = bootstrap_module.RuntimeBootstrapService()
    emitted: list[str] = []
    clear_calls: list[str] = []
    ctx = _make_ctx(quiet=False)
    ctx.raw_print = lambda msg: emitted.append(msg)
    ctx.cfg.run.clear_all_tables = True
    ctx.cfg.run.clear_outputs = False
    ctx.runtime_cache = SimpleNamespace()

    monkeypatch.setattr(
        bootstrap_module, "clear_output_files", lambda cfg, *, output_sink=None: clear_calls.append("cleared")
    )

    service.clear_outputs_if_needed(ctx)

    assert clear_calls == ["cleared"]
    assert emitted == ["开始清理输出目录（已限定为 config.paths.* 输出路径，避免误删源码）...", "清理完成"]


def test_log_strategy_contract_warns_when_risk_thresholds_out_of_order(monkeypatch) -> None:
    service = bootstrap_module.RuntimeBootstrapService()
    emitted: list[str] = []
    ctx = _make_ctx(quiet=False)
    ctx.raw_print = lambda msg: emitted.append(msg)
    strategy = object()
    spec = SimpleNamespace(top_n=3, sort_spec=[("score", False)], portfolio_num_j=1, portfolio_num_i=1)
    risk_cfg = SimpleNamespace(enabled=True, warn_dd=-0.1, danger_dd=-0.05, lock_dd=-0.2)
    advanced = object()
    descriptor = SimpleNamespace(
        strategy=strategy, spec=spec, risk_control=risk_cfg, advanced=advanced, contract_hash="contract-abc123"
    )
    ctx.preparation.strategy_descriptor = descriptor
    requirements = object()
    preflight_calls: list[dict[str, object]] = []

    def _preflight(**kwargs):
        preflight_calls.append(kwargs)
        return requirements

    monkeypatch.setattr(bootstrap_module, "preflight_strategy_requirements", _preflight)

    got_spec, got_risk_cfg = service.log_strategy_contract(ctx, strategy)

    assert got_spec is spec
    assert got_risk_cfg is risk_cfg
    assert ctx.strategy_runtime_requirements is requirements
    assert preflight_calls[0]["spec"] is spec
    assert preflight_calls[0]["strategy"] is strategy
    assert preflight_calls[0]["advanced_spec"] is advanced
    runtime = preflight_calls[0]["runtime"]
    assert runtime.engine == "v1"
    assert runtime.supported_capabilities == frozenset({"cross_section"})
    assert emitted[0].startswith("[WARN] risk_control thresholds not ordered:")
    assert emitted[1] == "[STRATEGY] TopN=3 sort_spec=[('score', False)] portfolio=1x1"
    assert ctx.logger.warnings[-1][0] == "risk_control_config %s"
    assert ctx.logger.infos[-1] == (
        "strategy_loaded run_id=%s module=%s contract_hash=%s",
        ("bootstrap_test", "strategy_library.builtin.offline_smoke", "contract-abc123"),
    )


@pytest.mark.parametrize(
    ("engine_id", "run_mode", "supports_dynamic"),
    [
        (None, None, False),
        ("target_weight", None, False),
        ("target_weight", "curve", True),
        ("target_weight", "assess", True),
        ("target_weight", "single", False),
        ("legacy", "curve", False),
        ("broker", "curve", False),
        ("fixed_rebalance", "curve", False),
    ],
)
def test_runtime_capabilities_follow_registered_decision_source_and_mode(engine_id, run_mode, supports_dynamic) -> None:
    if engine_id is not None and run_mode is None:
        with pytest.raises(ValueError, match="requires resolved execution"):
            bootstrap_module.RuntimeEnvironment.standard_v1(portfolio_engine=engine_id)
        return
    if engine_id == "target_weight" and run_mode == "single":
        with pytest.raises(DataValidationError, match="does not support single"):
            resolve_execution(engine_id, run_mode)
        return
    runtime = bootstrap_module.RuntimeEnvironment.standard_v1(
        panel_source="parquet",
        portfolio_engine=engine_id,
        run_mode=run_mode,
        execution=None if engine_id is None else resolve_execution(engine_id, run_mode),
    )
    assert ("target_weight_decision" in runtime.supported_capabilities) is supports_dynamic
    assert ("portfolio_construction" in runtime.supported_capabilities) is supports_dynamic
    assert "cross_section" in runtime.supported_capabilities


def _dynamic_strategy_context(*, engine_id="target_weight", run_mode="curve"):
    from strategies.api import BaseStrategy, FeatureBatch, LoadedStrategyDescriptor

    class DynamicStrategy(BaseStrategy):
        STRATEGY_META = {
            "strategy_contract_version": "2.0",
            "execution_mode": "panel",
            "portfolio_construction": {"mode": "target_weight"},
        }
        TARGET_WEIGHT_INPUT_FIELDS = ("close",)

        def compute_features(self, panel):
            return FeatureBatch(columns={})

        def build_target_weights(self, context):
            return None

    strategy = DynamicStrategy()
    descriptor = LoadedStrategyDescriptor.build(module_path="tests.dynamic_bootstrap", strategy=strategy)
    ctx = _make_ctx()
    ctx.cfg.panel = SimpleNamespace(source="parquet")
    ctx.cfg.portfolio = SimpleNamespace(engine=engine_id)
    ctx.cfg.run.run_mode = run_mode
    ctx.preparation.execution = resolve_execution(engine_id, run_mode)
    ctx.preparation.strategy_descriptor = descriptor
    return ctx, strategy


def test_bootstrap_accepts_dynamic_strategy_on_registered_target_weight_route():
    ctx, strategy = _dynamic_strategy_context()

    spec, risk = bootstrap_module.RuntimeBootstrapService().log_strategy_contract(ctx, strategy)

    assert spec is ctx.strategy_descriptor.spec
    assert risk is ctx.strategy_descriptor.risk_control
    assert ctx.strategy_runtime_requirements.ready
    assert "target_weight_decision" in ctx.strategy_runtime_requirements.required_runtime_capabilities


@pytest.mark.parametrize(
    ("engine_id", "run_mode", "message"),
    [
        ("legacy", "curve", "decision kind does not match"),
        ("broker", "curve", "decision kind does not match"),
        ("fixed_rebalance", "curve", "decision kind does not match"),
        ("target_weight", "single", "does not support single"),
        ("legacy", "single", "does not support single"),
    ],
)
def test_bootstrap_rejects_dynamic_strategy_on_incompatible_route(engine_id, run_mode, message):
    with pytest.raises((ValueError, DataValidationError), match=message):
        ctx, strategy = _dynamic_strategy_context(engine_id=engine_id, run_mode=run_mode)
        bootstrap_module.RuntimeBootstrapService().log_strategy_contract(ctx, strategy)


def test_bootstrap_rejects_signal_strategy_on_dynamic_engine():
    ctx = _make_ctx()
    ctx.cfg.portfolio = SimpleNamespace(engine="target_weight")
    ctx.cfg.run.run_mode = "curve"
    ctx.preparation.execution = resolve_execution("target_weight", "curve")
    strategy = object()
    ctx.preparation.strategy_descriptor = SimpleNamespace(strategy=strategy, spec=object(), risk_control=object())

    with pytest.raises(ValueError, match="decision kind does not match"):
        bootstrap_module.RuntimeBootstrapService().log_strategy_contract(ctx, strategy)
