from __future__ import annotations

import io
import sys

import pytest

import app.console as console_module
from app.console import PrintHook, WarningCollector


class _RecordingLogger:
    def __init__(self) -> None:
        self.records: list[tuple[str, str, str]] = []
        self.handlers: list[object] = []

    def info(self, template: str, message: str) -> None:
        self.records.append(("info", template, message))

    def warning(self, template: str, message: str) -> None:
        self.records.append(("warning", template, message))


def test_warning_collector_replays_messages_with_contract_levels() -> None:
    collector = WarningCollector()
    collector.add("ordinary", tag="[INFO]")
    collector.add("warning", tag="[WARN]")
    collector.add("calendar", tag="[CALENDAR_GAP]")
    logger = _RecordingLogger()

    collector.set_logger(logger)
    collector.add("later", tag="[TRACE]")

    assert logger.records == [
        ("info", "print_tag %s", "ordinary"),
        ("warning", "print_tag %s", "warning"),
        ("warning", "print_tag %s", "calendar"),
        ("info", "print_tag %s", "later"),
    ]


@pytest.mark.parametrize(
    ("logger", "expected"),
    [
        (object(), "logger missing level=warning"),
        (
            type("BrokenLogger", (), {"warning": lambda self, *_: (_ for _ in ()).throw(RuntimeError("boom"))})(),
            "logger failed level=warning err=boom",
        ),
    ],
)
def test_warning_collector_reports_logger_failures(logger: object, expected: str, capsys) -> None:
    WarningCollector(logger=logger).add("message", tag="[WARN]")

    assert expected in capsys.readouterr().err


def test_warning_summary_uses_flushed_tag_log_count(tmp_path, monkeypatch, capsys) -> None:
    class Handler:
        def __init__(self) -> None:
            self.flushed = False

        def flush(self) -> None:
            self.flushed = True

    handler = Handler()
    logger = _RecordingLogger()
    logger.handlers = [handler]
    tag_log = tmp_path / "tag.log"
    tag_log.write_text(
        "one print_tag first\nignored\ntwo print_tag second\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(console_module, "get_tag_log_path", lambda: tag_log)
    messages: list[str] = []

    WarningCollector(logger=logger).emit_summary(messages.append)

    assert handler.flushed is True
    assert messages == ["TAG汇总：共 2 条（详情见日志）"]
    assert capsys.readouterr().err == ""


def test_warning_summary_falls_back_to_memory_when_log_cannot_be_read(
    tmp_path, monkeypatch, capsys
) -> None:
    class BrokenHandler:
        def flush(self) -> None:
            raise OSError("flush failed")

    logger = _RecordingLogger()
    logger.handlers = [BrokenHandler()]
    collector = WarningCollector(logger=logger)
    collector.warn_messages.append(("[WARN]", "remembered"))
    monkeypatch.setattr(console_module, "get_tag_log_path", lambda: tmp_path / "missing.log")
    messages: list[str] = []

    collector.emit_summary(messages.append)

    stderr = capsys.readouterr().err
    assert "logger handler flush failed: flush failed" in stderr
    assert "read tag log failed" in stderr
    assert messages == ["TAG汇总：共 1 条（详情见日志）"]


def test_warning_summary_is_silent_without_messages(monkeypatch) -> None:
    monkeypatch.setattr(console_module, "get_tag_log_path", lambda: None)
    messages: list[str] = []

    WarningCollector().emit_summary(messages.append)

    assert messages == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (" [WARN] detail", "[WARN]"),
        ("plain", ""),
        ("[] empty", ""),
        ("[broken", ""),
    ],
)
def test_print_hook_extracts_only_complete_nonempty_tags(text: str, expected: str) -> None:
    assert PrintHook._extract_tag(text) == expected


@pytest.mark.parametrize("suppress_info", [False, True])
def test_print_hook_collects_tags_and_preserves_errors(
    suppress_info: bool, monkeypatch
) -> None:
    destination = io.StringIO()
    monkeypatch.setattr(sys, "stdout", destination)
    collector = WarningCollector()
    hook = PrintHook(suppress_info=suppress_info, warn_collector=collector)

    raw_print = hook.install()
    assert hook.install() is raw_print
    try:
        print("[WARN] collected")
        print("[ERROR] visible")
        print("plain")
        print("")
        assert raw_print is not None
        raw_print("raw")
        sys.stdout.write("[INFO] partial")
    finally:
        hook.restore()
        hook.restore()

    assert collector.warn_messages == [
        ("[WARN]", "[WARN] collected"),
        ("[INFO]", "[INFO] partial"),
    ]
    output = destination.getvalue()
    assert "[ERROR] visible\n" in output
    assert "raw\n" in output
    if suppress_info:
        assert "[WARN] collected" not in output
        assert "plain\n" not in output
    else:
        assert "[WARN] collected\n" in output
        assert "plain\n" in output
        assert "[INFO] partial" in output


def test_tagged_stdout_delegates_when_context_is_inactive() -> None:
    destination = io.StringIO()
    collector = WarningCollector()
    hook = PrintHook(suppress_info=True, warn_collector=collector)
    stream = console_module._TaggedStdout(stream=destination, hook=hook)

    assert stream.write("") == 0
    assert stream.write("[WARN] outside\n") == len("[WARN] outside\n")
    stream.flush()

    assert destination.getvalue() == "[WARN] outside\n"
    assert collector.warn_messages == []
    assert stream.encoding is None


def test_tagged_stdout_tolerates_underlying_flush_failure() -> None:
    class BrokenStream:
        def write(self, text: str) -> int:
            return len(text)

        def flush(self) -> None:
            raise OSError("closed")

    stream = console_module._TaggedStdout(
        stream=BrokenStream(),
        hook=PrintHook(suppress_info=False, warn_collector=WarningCollector()),
    )

    stream.flush()
