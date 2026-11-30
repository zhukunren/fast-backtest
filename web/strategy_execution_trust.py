"""Only fixed deployment sources enter trusted Web execution."""

import hashlib
import json
import os
import re
from contextlib import ExitStack, contextmanager
from pathlib import Path

from strategies.isolation.adapter import isolated_descriptor
from strategies.isolation.client import DockerStrategySession, IsolationExecutionError, SandboxLimits

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "config/strategy-deployment.json"


def _source_path(module):
    from core.strategy_catalog import STRATEGY_FAMILIES, published_alias, published_source

    value = str(module or "")
    candidate = Path(value)
    profile = published_alias(value, ROOT)
    if profile is not None and (profile / "config.ini").is_file():
        path = published_source(profile, library=ROOT / "strategy_library")
        if path is None:
            raise IsolationExecutionError("strategy_source_not_admitted")
    elif candidate.suffix == ".py":
        path = candidate if candidate.is_absolute() else ROOT / candidate
    elif re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", value):
        path = (ROOT / Path(*value.split("."))).with_suffix(".py")
    else:
        raise IsolationExecutionError("strategy_source_not_admitted")
    original, resolved = path, path.resolve()
    allowed = [ROOT / "strategy_library/published", *(ROOT / "strategy_library" / name for name in STRATEGY_FAMILIES)]
    if original.is_symlink():
        raise IsolationExecutionError("strategy_source_not_admitted")
    if not any(resolved.is_relative_to(base.resolve()) for base in allowed):
        # Only the server operator can register a relocated deployment.
        if resolved not in {path for path, _digest in _deployment_entries()}:
            raise IsolationExecutionError("strategy_source_not_admitted")
        with resolved.open("rb") as handle:
            source = handle.read(200001)
        if len(source) > 200000 or not _trusted(resolved, hashlib.sha256(source).hexdigest()):
            raise IsolationExecutionError("strategy_source_not_admitted")
    return resolved


def _deployment_entries():
    manifest = Path(os.environ.get("WEB_STRATEGY_DEPLOYMENT_MANIFEST") or MANIFEST)
    if not manifest.is_absolute():
        raise IsolationExecutionError("strategy_deployment_manifest_invalid")
    with manifest.open("rb") as handle:
        encoded = handle.read(65537)
    if len(encoded) > 65536:
        raise IsolationExecutionError("strategy_deployment_manifest_invalid")
    payload = json.loads(encoded)
    if (
        type(payload) is not dict
        or set(payload) != {"version", "trusted_sources"}
        or type(payload["version"]) is not int
        or payload["version"] != 1
    ):
        raise IsolationExecutionError("strategy_deployment_manifest_invalid")
    if type(payload["trusted_sources"]) is not list:
        raise IsolationExecutionError("strategy_deployment_manifest_invalid")
    entries = []
    for entry in payload["trusted_sources"]:
        if (
            type(entry) is not dict
            or set(entry) != {"path", "sha256"}
            or type(entry["path"]) is not str
            or not entry["path"]
            or type(entry["sha256"]) is not str
            or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])
        ):
            raise IsolationExecutionError("strategy_deployment_manifest_invalid")
        entries.append(((ROOT / entry["path"]).resolve(), entry["sha256"]))
    if len({path for path, _digest in entries}) != len(entries):
        raise IsolationExecutionError("strategy_deployment_manifest_invalid")
    return entries


def _trusted(path, digest):
    return (path, digest) in _deployment_entries()


@contextmanager
def strategy_execution_port(cfg):
    module = cfg.strategy.module
    path = _source_path(module)
    with path.open("rb") as handle:
        source = handle.read(200001)
    if len(source) > 200000:
        raise IsolationExecutionError("candidate_source_size_invalid")
    digest = hashlib.sha256(source).hexdigest()
    if _trusted(path, digest):
        yield None
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise IsolationExecutionError("strategy_source_changed")
        return
    image = os.environ.get("WEB_CODEX_SANDBOX_IMAGE", "")
    from backtest.engines.contracts import resolve_execution
    from web.backtest_queue import WebWorkerSettings
    from web.codex_isolation_lifecycle import library_sandbox_ownership
    from web.strategy_execution_plan import StrategyExecutionPlan

    settings = WebWorkerSettings.from_environment()
    limits = SandboxLimits(memory_bytes=settings.memory_bytes, timeout_sec=min(settings.timeout_sec, 600))
    execution = resolve_execution(cfg.portfolio.engine, cfg.run.run_mode)
    plan = StrategyExecutionPlan(execution, isolated=True)
    if not plan.session_roles:
        raise IsolationExecutionError("strategy_execution_does_not_accept_source")
    with library_sandbox_ownership(len(plan.session_roles)) as names, ExitStack() as stack:
        features = stack.enter_context(DockerStrategySession(image=image, limits=limits, container_name=names[0]))
        decisions = (
            stack.enter_context(DockerStrategySession(image=image, limits=limits, container_name=names[1]))
            if "decision" in plan.session_roles
            else None
        )
        descriptor = isolated_descriptor(
            source=source.decode("utf-8"),
            session=features,
            decision_session=decisions,
            owner="strategy_library.generated.user_" + digest,
            source_path=path,
        )
        yield descriptor
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise IsolationExecutionError("strategy_source_changed")
