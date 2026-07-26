from __future__ import annotations

import argparse
from typing import Any


class ObservedPayload(dict[str, Any]):
    def __init__(self, values: dict[str, Any]) -> None:
        super().__init__(values)
        self.accessed: set[str] = set()

    def _record(self, key: object) -> None:
        if isinstance(key, str):
            self.accessed.add(key)

    def _record_all(self) -> None:
        self.accessed.update(super().keys())

    def get(self, key: str, default: Any = None) -> Any:
        self._record(key)
        return super().get(key, default)

    def __getitem__(self, key: str) -> Any:
        self._record(key)
        return super().__getitem__(key)

    def __contains__(self, key: object) -> bool:
        self._record(key)
        return super().__contains__(key)

    def __delitem__(self, key: str) -> None:
        self._record(key)
        super().__delitem__(key)

    def pop(self, key: str, *default: Any) -> Any:
        self._record(key)
        return super().pop(key, *default)

    def setdefault(self, key: str, default: Any = None) -> Any:
        self._record(key)
        return super().setdefault(key, default)

    def popitem(self) -> tuple[str, Any]:
        self._record_all()
        return super().popitem()

    def clear(self) -> None:
        self._record_all()
        super().clear()

    def __iter__(self):
        self._record_all()
        return super().__iter__()

    def __reversed__(self):
        self._record_all()
        return super().__reversed__()

    def keys(self):
        self._record_all()
        return super().keys()

    def items(self):
        self._record_all()
        return super().items()

    def values(self):
        self._record_all()
        return super().values()

    def copy(self):
        self._record_all()
        return super().copy()

    def __or__(self, other: Any):
        self._record_all()
        return super().__or__(other)

    def __ror__(self, other: Any):
        self._record_all()
        return super().__ror__(other)


FROZEN_COMPATIBILITY_MODULES = (
    "integrations.agent_runtime",
    "integrations.agent_runtime.cli",
    "integrations.agent_runtime.mcp_server",
    "integrations.agent_runtime.memory_" + "sto" + "re",
    "integrations.agent_runtime.promote",
    "integrations.agent_runtime.result_pack",
    "integrations.agent_runtime.runtime",
    "integrations.deprecated_compatibility",
    "integrations.openclaw",
    "integrations.openclaw.cli_adapter",
    "integrations.openclaw.local_http_adapter",
    "integrations.openclaw.runtime",
    "integrations.openclaw.strategy_workflow",
)
FROZEN_AGENT_RUNTIME_CLI_COMMANDS = (
    "health",
    "preflight",
    "init-strategy",
    "validate",
    "backtest",
    "offline-smoke",
    "compare-runs",
    "promote",
)
FROZEN_AGENT_RUNTIME_MCP_COMMANDS = ("stdio", "list-tools", "call-tool")
FROZEN_AGENT_RUNTIME_MCP_TOOLS = (
    "health",
    "preflight",
    "init_strategy",
    "run_validation",
    "run_backtest",
    "run_offline_smoke",
    "compare_runs",
    "promote_candidate",
)
FROZEN_OPENCLAW_CLI_COMMANDS = ("health", "validate", "backtest")
FROZEN_OPENCLAW_WORKFLOW_COMMANDS = ("init", "run", "full")
FROZEN_OPENCLAW_HTTP_ROUTES = (
    ("GET", "/health"),
    ("POST", "/validate"),
    ("POST", "/backtest"),
    ("POST", "/workflow/init"),
    ("POST", "/workflow/full"),
)


def _option(
    *option_strings: str,
    dest: str | None = None,
    action: str = "sto" + "re",
    required: bool = False,
    default: object = None,
    choices: tuple[object, ...] | None = None,
    type_name: str | None = None,
) -> tuple[object, ...]:
    normalized_dest = dest or option_strings[0].lstrip("-").replace("-", "_")
    nargs = 0 if action in {"store_true", "store_false"} else None
    return (
        normalized_dest,
        option_strings,
        action,
        required,
        default,
        choices,
        nargs,
        type_name,
    )


FROZEN_AGENT_RUNTIME_CLI_CONTRACT = (
    ("health", ()),
    ("preflight", ()),
    (
        "init-strategy",
        (
            _option("--name", required=True),
            _option("--template", default="basic", choices=("basic",)),
            _option("--overwrite", action="store_true", default=False),
        ),
    ),
    (
        "validate",
        (
            _option("--module", required=True),
            _option("--protocol", default=""),
            _option("--output-root", default=""),
        ),
    ),
    (
        "backtest",
        (
            _option("--module", required=True),
            _option("--start-time", required=True),
            _option("--end-time", required=True),
            _option("--override", action="append", default=()),
            _option("--pack", action="store_true", default=False),
            _option("--record-memory", action="store_true", default=False),
        ),
    ),
    (
        "offline-smoke",
        (
            _option("--profile-timing", action="store_true", default=False),
            _option("--pack", action="store_true", default=False),
            _option("--record-memory", action="store_true", default=False),
        ),
    ),
    (
        "compare-runs",
        (
            _option("--run-id", action="append", default=()),
            _option("--runs-root", default=""),
        ),
    ),
    (
        "promote",
        (
            _option("--module", required=True),
            _option("--run-ref", default=""),
            _option("--runs-root", default=""),
            _option("--target", default="validated", choices=("validated", "builtin")),
            _option("--approved", action="store_true", default=False),
            _option("--evidence", action="append", default=()),
            _option("--evidence-ref", action="append", default=()),
            _option("--require-evidence", action="append", default=()),
            _option(
                "--no-auto-evidence",
                dest="auto_discover_evidence",
                action="store_false",
                default=True,
            ),
            _option("--execute", action="store_true", default=False),
            _option("--overwrite", action="store_true", default=False),
        ),
    ),
)
FROZEN_AGENT_RUNTIME_MCP_CLI_CONTRACT = (
    ("stdio", ()),
    ("list-tools", ()),
    (
        "call-tool",
        (
            _option("--tool", required=True),
            _option("--arguments", default="{}"),
        ),
    ),
)
FROZEN_OPENCLAW_CLI_CONTRACT = (
    ("health", ()),
    (
        "validate",
        (
            _option("--module", required=True),
            _option("--protocol", default=""),
            _option("--output-root", default=""),
        ),
    ),
    (
        "backtest",
        (
            _option("--module", required=True),
            _option("--start-time", required=True),
            _option("--end-time", required=True),
            _option("--override", action="append", default=()),
        ),
    ),
)
FROZEN_OPENCLAW_WORKFLOW_CLI_CONTRACT = (
    (
        "init",
        (
            _option("--strategy-name", required=True),
            _option("--template", default="basic", choices=("basic",)),
            _option("--overwrite", action="store_true", default=False),
        ),
    ),
    (
        "run",
        (
            _option("--module", required=True),
            _option("--start-time", required=True),
            _option("--end-time", required=True),
            _option("--protocol", default=""),
            _option("--validation-output-root", default=""),
            _option("--override", action="append", default=()),
        ),
    ),
    (
        "full",
        (
            _option("--strategy-name", required=True),
            _option("--template", default="basic", choices=("basic",)),
            _option("--overwrite", action="store_true", default=False),
            _option("--protocol", default=""),
            _option("--validation-output-root", default=""),
            _option("--start-time", required=True),
            _option("--end-time", required=True),
            _option("--override", action="append", default=()),
        ),
    ),
)
FROZEN_OPENCLAW_HTTP_CLI_CONTRACT = (
    _option("--host", default="127.0.0.1"),
    _option("--port", default=8765, type_name="int"),
    _option("--print-health", action="store_true", default=False),
)
FROZEN_AGENT_RUNTIME_MCP_INPUT_SCHEMAS = {
    "health": {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    },
    "preflight": {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    },
    "init_strategy": {
        "type": "object",
        "properties": {
            "strategy_name": {"type": "string"},
            "template": {"type": "string", "enum": ["basic"]},
            "overwrite": {"type": "boolean"},
        },
        "required": ["strategy_name"],
        "additionalProperties": False,
    },
    "run_validation": {
        "type": "object",
        "properties": {
            "module": {"type": "string"},
            "protocol_path": {"type": "string"},
            "output_root": {"type": "string"},
        },
        "required": ["module"],
        "additionalProperties": False,
    },
    "run_backtest": {
        "type": "object",
        "properties": {
            "module": {"type": "string"},
            "start_time": {"type": "string"},
            "end_time": {"type": "string"},
            "overrides": {
                "oneOf": [
                    {"type": "object"},
                    {"type": "array", "items": {"type": "string"}},
                ]
            },
            "pack": {"type": "boolean"},
            "record_memory": {"type": "boolean"},
        },
        "required": ["module", "start_time", "end_time"],
        "additionalProperties": False,
    },
    "run_offline_smoke": {
        "type": "object",
        "properties": {
            "profile_timing": {"type": "boolean"},
            "pack": {"type": "boolean"},
            "record_memory": {"type": "boolean"},
        },
        "additionalProperties": False,
    },
    "compare_runs": {
        "type": "object",
        "properties": {
            "baseline_run_ref": {"type": "string"},
            "candidate_run_ref": {"type": "string"},
            "runs_root": {"type": "string"},
        },
        "required": ["baseline_run_ref", "candidate_run_ref"],
        "additionalProperties": False,
    },
    "promote_candidate": {
        "type": "object",
        "properties": {
            "module": {"type": "string"},
            "run_ref": {"type": "string"},
            "runs_root": {"type": "string"},
            "target": {"type": "string", "enum": ["validated", "builtin"]},
            "evidence": {
                "oneOf": [
                    {"type": "object"},
                    {"type": "array", "items": {"type": "string"}},
                ]
            },
            "evidence_refs": {
                "oneOf": [
                    {"type": "object"},
                    {"type": "array", "items": {"type": "string"}},
                ]
            },
            "required_evidence": {"type": "array", "items": {"type": "string"}},
            "auto_discover_evidence": {"type": "boolean"},
            "approved": {"type": "boolean"},
            "execute": {"type": "boolean"},
            "overwrite": {"type": "boolean"},
        },
        "required": ["module"],
        "additionalProperties": False,
    },
}
FROZEN_OPENCLAW_HTTP_REQUEST_CONTRACT = {
    ("GET", "/health"): {"required": frozenset(), "optional": frozenset()},
    ("POST", "/validate"): {
        "required": frozenset({"module"}),
        "optional": frozenset({"protocol_path", "output_root"}),
    },
    ("POST", "/backtest"): {
        "required": frozenset({"module", "start_time", "end_time"}),
        "optional": frozenset({"overrides"}),
    },
    ("POST", "/workflow/init"): {
        "required": frozenset({"strategy_name"}),
        "optional": frozenset({"template", "overwrite"}),
    },
    ("POST", "/workflow/full"): {
        "required": frozenset({"strategy_name", "start_time", "end_time"}),
        "optional": frozenset(
            {
                "template",
                "overwrite",
                "protocol_path",
                "validation_output_root",
                "overrides",
            }
        ),
    },
}
_FUTURE_HTTP_FIELD_SENTINEL = object()


def subcommand_names(parser: argparse.ArgumentParser) -> tuple[str, ...]:
    action = next(item for item in parser._actions if isinstance(item, argparse._SubParsersAction))
    return tuple(action.choices)


def _frozen_value(value: object) -> object:
    if isinstance(value, list):
        return tuple(_frozen_value(item) for item in value)
    if isinstance(value, dict):
        return tuple(sorted((key, _frozen_value(item)) for key, item in value.items()))
    return value


def normalized_parser_options(parser: argparse.ArgumentParser) -> tuple[tuple[object, ...], ...]:
    action_kinds = {
        "_AppendAction": "append",
        "_StoreAction": "sto" + "re",
        "_StoreFalseAction": "store_false",
        "_StoreTrueAction": "store_true",
    }
    normalized: list[tuple[object, ...]] = []
    for action in parser._actions:
        if action.dest == "help" or isinstance(action, argparse._SubParsersAction):
            continue
        normalized.append(
            (
                action.dest,
                tuple(action.option_strings),
                action_kinds.get(type(action).__name__, type(action).__name__),
                bool(action.required),
                _frozen_value(action.default),
                tuple(action.choices) if action.choices is not None else None,
                action.nargs,
                getattr(action.type, "__name__", None),
            )
        )
    return tuple(normalized)


def normalized_subcommand_contract(
    parser: argparse.ArgumentParser,
) -> tuple[tuple[str, tuple[tuple[object, ...], ...]], ...]:
    action = next(item for item in parser._actions if isinstance(item, argparse._SubParsersAction))
    assert action.dest == "command"
    assert action.required is True
    return tuple((name, normalized_parser_options(child)) for name, child in action.choices.items())
