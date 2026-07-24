from __future__ import annotations

import logging
from pathlib import Path


def close_file_handlers_under(root: Path) -> tuple[Path, ...]:
    """Close and detach file handlers whose output belongs to root."""
    root_resolved = root.resolve(strict=True)
    named_loggers = [
        logger
        for _, logger in sorted(
            logging.root.manager.loggerDict.items(),
            key=lambda item: item[0].casefold(),
        )
        if isinstance(logger, logging.Logger)
    ]
    loggers = [logging.getLogger(), *named_loggers]
    matched: dict[int, tuple[logging.Handler, Path, list[logging.Logger]]] = {}
    for logger in loggers:
        for handler in logger.handlers:
            filename = getattr(handler, "baseFilename", None)
            if not filename:
                continue
            try:
                path = Path(filename).resolve(strict=False)
                path.relative_to(root_resolved)
            except (OSError, ValueError):
                continue
            record = matched.setdefault(id(handler), (handler, path, []))
            record[2].append(logger)

    closed: list[Path] = []
    for handler, path, owners in matched.values():
        for logger in owners:
            logger.removeHandler(handler)
        handler.close()
        closed.append(path)
    return tuple(sorted(closed, key=lambda path: str(path).casefold()))
