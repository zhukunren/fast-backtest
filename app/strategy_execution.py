"""Execution policy and isolated strategy assembly shared by Web backtests."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backtest.engines.contracts import ResolvedExecution
    from backtest.engines.registry import EngineCatalog
    from strategies.descriptor import LoadedStrategyDescriptor
    from strategies.isolation.client import SandboxLimits


def resolve_strategy_execution(
    engine_id: object, run_mode: object, *, engine_catalog: EngineCatalog | None = None
) -> ResolvedExecution:
    if engine_catalog is not None:
        return engine_catalog.resolve(engine_id, run_mode)

    from backtest.engines.contracts import resolve_execution

    return resolve_execution(engine_id, run_mode)


def strategy_execution_profiles(
    engine_ids: Iterable[str], *, engine_catalog: EngineCatalog | None = None
) -> tuple[dict[str, dict[str, ResolvedExecution]], ResolvedExecution]:
    if engine_catalog is None:
        from backtest.engines.registry import default_engine_catalog

        engine_catalog = default_engine_catalog()
    profiles = {
        engine_id: {
            mode: engine_catalog.resolve(engine_id, mode)
            for mode in sorted(engine_catalog.definitions[engine_id].supported_modes)
        }
        for engine_id in engine_ids
    }
    return profiles, engine_catalog.resolve(None, "single")


@contextmanager
def prepare_isolated_strategy(
    *,
    source: bytes,
    source_path: Path,
    owner: str,
    image: str,
    container_names: Sequence[str | None],
    limits: SandboxLimits,
) -> Iterator[LoadedStrategyDescriptor]:
    """Bind admitted sessions to the source bytes for the lifetime of a backtest."""
    from strategies.isolation.adapter import isolated_descriptor
    from strategies.isolation.client import DockerStrategySession

    if len(container_names) not in (1, 2):
        raise ValueError("an isolated strategy requires one or two admitted sessions")
    with ExitStack() as stack:
        sessions = [
            stack.enter_context(DockerStrategySession(image=image, limits=limits, container_name=name))
            for name in container_names
        ]
        yield isolated_descriptor(
            source=source.decode("utf-8"),
            session=sessions[0],
            decision_session=sessions[1] if len(sessions) == 2 else None,
            owner=owner,
            source_path=source_path,
        )
