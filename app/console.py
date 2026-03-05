from __future__ import annotations

import builtins
import os
import sys
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class WarningCollector:
    warn_messages: list[tuple[str, str]] = field(default_factory=list)
    logger: object | None = None

    def _log(self, logger, tag: str, msg: str) -> None:
        level = "warning" if tag in ("[WARN]", "[CALENDAR_GAP]") else "info"
        try:
            getattr(logger, level)("print_tag %s", msg)
        except AttributeError:
            try:
                sys.stderr.write(f"[WARN] logger missing level={level}: {msg}\n")
            except Exception:
                pass
        except Exception as e:
            try:
                sys.stderr.write(f"[WARN] logger failed level={level} err={e}: {msg}\n")
            except Exception:
                pass

    def add(self, msg: str, *, tag: str = "") -> None:
        self.warn_messages.append((tag, msg))
        if self.logger is not None:
            self._log(self.logger, tag, msg)

    def set_logger(self, logger) -> None:
        self.logger = logger
        for tag, msg in self.warn_messages:
            self._log(logger, tag, msg)

    def emit_summary(self, printer: Callable[[str], None]) -> None:
        if self.logger is not None:
            for handler in getattr(self.logger, "handlers", []):
                try:
                    handler.flush()
                except Exception as e:
                    try:
                        sys.stderr.write(f"[WARN] logger handler flush failed: {e}\n")
                    except Exception:
                        pass
        total = len(self.warn_messages)
        log_path = str(os.environ.get("TAG_LOG_PATH", "")).strip()
        if log_path:
            try:
                total = 0
                with open(log_path, "r", encoding="utf-8") as f:
                    for line in f:
                        if " print_tag " in line:
                            total += 1
            except Exception as e:
                try:
                    sys.stderr.write(f"[WARN] read tag log failed: {e}\n")
                except Exception:
                    pass
        if total <= 0:
            return
        printer(f"TAG汇总：共 {total} 条（详情见日志）")


class PrintHook:
    """
    Hook builtins.print to aggregate tagged lines into WarningCollector.
    """

    def __init__(self, *, suppress_info: bool, warn_collector: WarningCollector) -> None:
        self.suppress_info = suppress_info
        self.warn_collector = warn_collector
        self._orig_print = None

    @staticmethod
    def _extract_tag(text: str) -> str:
        s = text.lstrip()
        if not s.startswith("["):
            return ""
        end = s.find("]")
        if end <= 1:
            return ""
        return s[: end + 1]

    def install(self):
        if self._orig_print is not None:
            return self._orig_print

        self._orig_print = builtins.print
        orig_print = self._orig_print

        def hooked_print(*args, **kwargs):
            file = kwargs.get("file", None)
            if file is not None and file is not sys.stdout:
                return orig_print(*args, **kwargs)
            if not args:
                return orig_print(*args, **kwargs)

            msg = " ".join(str(a) for a in args)
            tag = self._extract_tag(msg)
            if tag in ("[ERROR]", "[FAIL]"):
                return orig_print(*args, **kwargs)
            if tag:
                self.warn_collector.add(msg, tag=tag)
                if self.suppress_info:
                    return None
                return orig_print(*args, **kwargs)
            if self.suppress_info:
                return None
            return orig_print(*args, **kwargs)

        builtins.print = hooked_print
        return orig_print

    def restore(self) -> None:
        if self._orig_print is None:
            return
        builtins.print = self._orig_print
        self._orig_print = None
