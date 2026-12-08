"""Assemble admitted feature and decision sessions for a strategy backtest."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from strategies.descriptor import LoadedStrategyDescriptor
    from strategies.isolation.client import SandboxLimits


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
    """Bind the admitted sessions to one source snapshot for the backtest."""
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
