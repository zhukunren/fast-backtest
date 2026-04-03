from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.runtime_bootstrap_service as bootstrap_module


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


def _make_ctx(*, quiet: bool = True, universe_prefixes: tuple[str, ...] = ("300", "688")) -> SimpleNamespace:
    return SimpleNamespace(
        cfg=SimpleNamespace(
            run=SimpleNamespace(
                quiet=quiet,
                fast_pipeline=True,
                compute_metrics=False,
                build_topn_trade_segments_report=False,
            ),
            backtest=SimpleNamespace(
                universe_prefixes=universe_prefixes,
                exclude_bj=True,
                exclude_st=True,
            ),
            strategy=SimpleNamespace(module="strategies.builtin.offline_smoke"),
        ),
        run_id="bootstrap_test",
        raw_print=lambda *args: None,
        logger=_LoggerStub(),
        warn_collector=SimpleNamespace(emit_summary=lambda raw_print: None),
        meta=None,
    )


def test_validate_and_log_config_marks_failed_once(monkeypatch) -> None:
    service = bootstrap_module.RuntimeBootstrapService()
    ctx = _make_ctx()
    emitted: list[str] = []
    warn_summary_calls: list[int] = []
    failed_reasons: list[str] = []

    ctx.raw_print = lambda msg: emitted.append(msg)
    ctx.warn_collector = SimpleNamespace(emit_summary=lambda raw_print: warn_summary_calls.append(1))

    monkeypatch.setattr(bootstrap_module, "validate_config", lambda cfg: (["bad config"], ["warn config"]))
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

    def _raise_load(module_name: str):
        raise RuntimeError(f"boom:{module_name}")

    monkeypatch.setattr(bootstrap_module, "load_strategy", _raise_load)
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
    assert failed_reasons == ["load_strategy: boom:strategies.builtin.offline_smoke"]
    assert warn_summary_calls == [1]
    assert emitted == [
        "[ERROR] 无法加载策略: boom:strategies.builtin.offline_smoke",
        "请检查 config.ini 的 [strategy] module 配置或 STRATEGY_MODULE 环境变量",
    ]


def test_log_run_start_uses_all_when_universe_prefixes_empty() -> None:
    service = bootstrap_module.RuntimeBootstrapService()
    ctx = _make_ctx(universe_prefixes=())

    service.log_run_start(ctx)

    assert len(ctx.logger.infos) == 1
    msg, args = ctx.logger.infos[0]
    assert "run_start run_id=%s module=%s universe_prefixes=%s exclude_bj=%s exclude_st=%s" == msg
    assert args[2] == "ALL"
