"""Plan and optionally run validation for the current change surface.

The path-to-gate mapping lives in ``config/change-impact.json``.  This tool is
deliberately conservative: an unmapped path requires the local full gate and
always reports the CI full gate.  Planning is side-effect free; ``--execute``
is explicit because several gates are intentionally expensive.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Any, Iterable, Sequence

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "config" / "change-impact.json"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools._support.module_inventory import load_tool_entries
from tools._support.validation.quality_gate_process import (
    DEFAULT_HEARTBEAT_SECONDS,
    elapsed_text,
    heartbeat_interval,
    run_live_command,
    write_console,
)
from tools.change_surface_metrics import build_change_surface_metrics

FULL_CI_GATE = "full_ci"
GATE_ORDER = (
    "ruff",
    "python_format",
    "frontend_format",
    "changed_tests",
    "execution_contract",
    "docs_contract",
    "config_contract",
    "strategy_catalog",
    "offline_smoke",
    "strategy_lab",
    "web_tests",
    "frontend_unit",
    "authoring",
    "perf",
    "hotpath",
    "topn",
    "strategy_backtest",
    "governance_tests",
    "full_local",
)


PYTHON_FORMAT_CONFIG_PATHS = frozenset({".editorconfig", "pyproject.toml"})
EXECUTION_CONTRACT_TEST_PATHS = (
    "tests/data/test_batch_panel_inputs.py",
    "tests/portfolio/test_broker_execution_accounting_edges.py",
    "tests/portfolio/test_broker_order_execution.py",
    "tests/portfolio/test_corporate_action_accounts.py",
    "tests/backtest/test_execution_quote_contract.py",
    "tests/backtest/test_prepared_backtest.py",
    "tests/portfolio/test_quote_exhaustion.py",
    "tests/portfolio/test_risk_recovery_eligibility.py",
)
GOVERNANCE_TEST_PATHS = (
    "tests/release/test_full_quality_gate_runtime.py",
    "tests/architecture/test_maintainability_ratchets.py",
    "tests/architecture/test_module_inventory.py",
    "tests/release/test_public_surface_metrics.py",
    "tests/architecture/test_tool_entrypoints.py",
    "tests/architecture/test_verify_changed.py",
)
GATE_DESCRIPTIONS = {
    "ruff": "python -m ruff check --force-exclude <changed Python files>",
    "python_format": "python -m ruff format --check <changed Python files; full roots for format configuration>",
    "frontend_format": "npm --prefix web/frontend run format:check",
    "changed_tests": "python -m pytest <changed and mapped test files> -q",
    "execution_contract": "python -m pytest " + " ".join(EXECUTION_CONTRACT_TEST_PATHS) + " -q",
    "docs_contract": "python -m pytest tests/architecture/test_documentation_contracts.py -q",
    "config_contract": "python -m pytest tests/config/test_app_config.py tests/config/test_config_sections.py tests/config/test_config_validation.py -q",
    "strategy_catalog": "python -m pytest tests/strategies/test_strategy_inventory.py tests/web/test_strategy_description_contract.py -q",
    "offline_smoke": "python tests/test_offline_smoke.py",
    "strategy_lab": "python -m pytest projects/strategy_lab/tests -q",
    "web_tests": "python -m pytest tests/web -q",
    "frontend_unit": "npm --prefix web/frontend run test:unit",
    "authoring": "python tools/llm_authoring_gate.py",
    "perf": "python tools/perf_smoke.py --quick",
    "hotpath": "python tools/hotpath_smoke.py --quick",
    "topn": "python tools/check_topn_slice.py --date 2025-05-16 --top 10",
    "strategy_backtest": "python tools/codex_strategy.py backtest ... (use the current target window)",
    "governance_tests": "python -m pytest " + " ".join(GOVERNANCE_TEST_PATHS) + " -q",
    "full_local": "python tools/full_quality_gate.py --profile quick",
}


@dataclass(frozen=True, slots=True)
class Rule:
    rule_id: str
    label: str
    patterns: tuple[str, ...]
    local_gates: tuple[str, ...]
    notes: str
    authority_docs: tuple[str, ...]
    test_files: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ValidationPlan:
    changed_paths: tuple[str, ...]
    matched_rules: dict[str, tuple[str, ...]]
    local_gates: tuple[str, ...]
    ci_gates: tuple[str, ...]
    unknown_paths: tuple[str, ...]
    authority_docs: tuple[str, ...]
    guidance: tuple[str, ...]
    test_files: tuple[str, ...]

    def paths_for_gate(self, gate: str) -> tuple[str, ...]:
        return self.test_files if gate == "changed_tests" else self.changed_paths

    @property
    def requires_full_ci(self) -> bool:
        return bool(self.changed_paths)

    @property
    def requires_local_full_gate(self) -> bool:
        return "full_local" in self.local_gates


def normalize_repo_path(path: str | Path) -> str:
    normalized = str(path).replace("\\", "/").strip()
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def _sorted_unique(paths: Iterable[str]) -> tuple[str, ...]:
    return tuple(sorted({normalize_repo_path(path) for path in paths if normalize_repo_path(path)}, key=str.casefold))


def _rule_test_files(raw: dict, rule_id: str, local_gates: tuple[str, ...]) -> tuple[str, ...]:
    files = raw.get("test_files", [])
    if not isinstance(files, list) or any(
        not isinstance(path, str)
        or not path.startswith("tests/")
        or not Path(path).name.startswith("test_")
        or not path.endswith(".py")
        or normalize_repo_path(path) != path
        or ".." in Path(path).parts
        for path in files
    ):
        raise ValueError(f"invalid test_files for change-impact rule {rule_id!r}")
    if files and "changed_tests" not in local_gates:
        raise ValueError(f"change-impact rule {rule_id!r} must run its declared test_files")
    return _sorted_unique(files)


def load_manifest(path: Path = MANIFEST_PATH) -> tuple[tuple[Rule, ...], str, dict[str, tuple[str, ...]]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1:
        raise ValueError("change-impact manifest schema_version must be 1")
    raw_rules = payload.get("rules")
    if not isinstance(raw_rules, list) or not raw_rules:
        raise ValueError("change-impact manifest must contain non-empty rules")

    raw_authority_docs = payload.get("authority_docs", {})
    if not isinstance(raw_authority_docs, dict):
        raise ValueError("change-impact authority_docs must be an object")
    authority_docs: dict[str, tuple[str, ...]] = {}
    for rule_id, docs in raw_authority_docs.items():
        if not isinstance(docs, list):
            raise ValueError(f"authority_docs entry {rule_id!r} must be a list")
        authority_docs[str(rule_id)] = _sorted_unique(str(item) for item in docs if str(item).strip())

    rules: list[Rule] = []
    seen_ids: set[str] = set()
    inventory_path = path.with_name("module_inventory.json")
    registered = load_tool_entries(inventory_path) if inventory_path.is_file() or path == MANIFEST_PATH else {}
    for raw in raw_rules:
        if not isinstance(raw, dict):
            raise ValueError("change-impact rule must be an object")
        rule_id = str(raw.get("id") or "").strip()
        if not rule_id or rule_id in seen_ids:
            raise ValueError(f"duplicate or empty change-impact rule id: {rule_id!r}")
        patterns = _sorted_unique(
            [str(item).strip() for item in raw.get("patterns", ()) if str(item).strip()]
            + [name for name, entry in registered.items() if entry.get("change_rule") == rule_id]
        )
        local_gates = tuple(str(item).strip() for item in raw.get("local_gates", ()) if str(item).strip())
        if not patterns or not local_gates:
            raise ValueError(f"change-impact rule {rule_id!r} needs patterns and local_gates")
        unknown_gates = set(local_gates) - set(GATE_ORDER)
        if unknown_gates:
            raise ValueError(f"change-impact rule {rule_id!r} has unknown gates: {sorted(unknown_gates)}")
        seen_ids.add(rule_id)
        rules.append(
            Rule(
                rule_id=rule_id,
                label=str(raw.get("label") or rule_id),
                patterns=patterns,
                local_gates=local_gates,
                notes=str(raw.get("notes") or ""),
                authority_docs=authority_docs.get(rule_id, ()),
                test_files=_rule_test_files(raw, rule_id, local_gates),
            )
        )

    default_rule = str(payload.get("default_rule") or "").strip()
    if default_rule != "unknown":
        raise ValueError("change-impact manifest default_rule must be 'unknown'")
    rule_ids = {rule.rule_id for rule in rules}
    unknown_tool_rules = {entry["change_rule"] for entry in registered.values() if "change_rule" in entry} - rule_ids
    if unknown_tool_rules:
        raise ValueError(f"tool registry has unknown change rules: {sorted(unknown_tool_rules)}")
    unknown_authority_ids = set(authority_docs) - rule_ids - {default_rule}
    if unknown_authority_ids:
        raise ValueError(f"authority_docs has unknown rule ids: {sorted(unknown_authority_ids)}")
    missing_authority_ids = rule_ids - set(authority_docs)
    if missing_authority_ids:
        raise ValueError(f"authority_docs is missing rule ids: {sorted(missing_authority_ids)}")
    return tuple(rules), default_rule, authority_docs


def _matches(path: str, pattern: str) -> bool:
    normalized_path = normalize_repo_path(path)
    normalized_pattern = normalize_repo_path(pattern)
    if fnmatch.fnmatchcase(normalized_path, normalized_pattern):
        return True
    # ``fnmatch`` requires an explicit slash for ``foo/**/bar`` to match a
    # direct child on some platforms; support the intuitive recursive form.
    if "/**/" in normalized_pattern:
        prefix, suffix = normalized_pattern.split("/**/", 1)
        if fnmatch.fnmatchcase(normalized_path, f"{prefix}/{suffix}"):
            return True
    return False


def build_plan(paths: Iterable[str], *, manifest_path: Path = MANIFEST_PATH) -> ValidationPlan:
    rules, default_rule, authority_docs = load_manifest(manifest_path)
    changed_paths = _sorted_unique(paths)
    matched_rules: dict[str, tuple[str, ...]] = {}
    unknown_paths: list[str] = []
    gate_set: set[str] = set()
    related_tests: set[str] = set()
    docs_set: set[str] = set()
    guidance_set: set[str] = set()
    non_strategy_backtest = False

    for path in changed_paths:
        matches = tuple(rule for rule in rules if any(_matches(path, pattern) for pattern in rule.patterns))
        if not matches:
            unknown_paths.append(path)
            matched_rules[path] = (default_rule,)
            gate_set.add("full_local")
            docs_set.update(authority_docs.get(default_rule, ()))
            guidance_set.add(f"{path}: no manifest rule matched; local full gate is required")
            continue
        matched_rules[path] = tuple(rule.rule_id for rule in matches)
        for rule in matches:
            gate_set.update(rule.local_gates)
            related_tests.update(rule.test_files)
            non_strategy_backtest |= "strategy_backtest" in rule.local_gates and rule.rule_id != "generated_strategy"
            docs_set.update(rule.authority_docs)
            if rule.notes:
                guidance_set.add(f"{path}: {rule.label}: {rule.notes}")

    if not _python_paths(changed_paths, existing_only=True):
        gate_set.discard("ruff")
        if not PYTHON_FORMAT_CONFIG_PATHS.intersection(changed_paths):
            declared_python = set(_python_paths(changed_paths))
            if not declared_python or declared_python <= _deleted_strategy_paths():
                gate_set.discard("python_format")
    for test_file in sorted(related_tests, key=str.casefold):
        if not _is_file_or_unreadable(test_file):
            raise ValueError(f"required regression file is missing: {test_file}")
    test_files = _sorted_unique((*_changed_test_paths(changed_paths), *related_tests))
    if not test_files:
        gate_set.discard("changed_tests")
    concrete = tuple(path for path in changed_paths if _is_generated_strategy(path) and path.endswith(".py"))
    if "strategy_backtest" in gate_set and concrete and not non_strategy_backtest:
        if all(not _is_file_or_unreadable(path) for path in concrete) and set(concrete) <= _deleted_strategy_paths():
            gate_set.discard("strategy_backtest")
            gate_set.add("strategy_catalog")
            guidance_set.add(
                "Removed strategy sources: validate remaining catalog and configured references; no nonexistent backtest target is scheduled."
            )
    ordered_gates = tuple(gate for gate in GATE_ORDER if gate in gate_set)
    ci_gates: tuple[str, ...] = (FULL_CI_GATE,) if changed_paths else ()
    return ValidationPlan(
        changed_paths=changed_paths,
        matched_rules=matched_rules,
        local_gates=ordered_gates,
        ci_gates=ci_gates,
        unknown_paths=tuple(unknown_paths),
        authority_docs=_sorted_unique(docs_set),
        guidance=tuple(sorted(guidance_set, key=str.casefold)),
        test_files=test_files,
    )


def _git_output(repo_root: Path, args: Sequence[str]) -> tuple[str, ...]:
    completed = subprocess.run(
        # Force the portable quoted form; `_decode_git_path` converts Git's
        # UTF-8 octal escapes after the subprocess boundary.
        ["git", "-c", "core.quotepath=true", *args],
        cwd=repo_root,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return tuple(
        decoded
        for line in completed.stdout.splitlines()
        if line.strip()
        for decoded in (_decode_git_path(line),)
        if decoded
    )


def _decode_git_path(value: str) -> str:
    """Decode Git's quoted C-style path form without trusting local config."""
    text = str(value)
    if len(text) < 2 or text[0] != '"' or text[-1] != '"':
        return text

    body = text[1:-1]
    output = bytearray()
    index = 0
    escapes = {
        "a": b"\a",
        "b": b"\b",
        "f": b"\f",
        "n": b"\n",
        "r": b"\r",
        "t": b"\t",
        "v": b"\v",
        "\\": b"\\",
        '"': b'"',
    }
    while index < len(body):
        char = body[index]
        if char != "\\":
            output.extend(char.encode("utf-8"))
            index += 1
            continue
        index += 1
        if index >= len(body):
            output.extend(b"\\")
            break
        char = body[index]
        if char in "01234567":
            end = index + 1
            while end < len(body) and end < index + 3 and body[end] in "01234567":
                end += 1
            output.append(int(body[index:end], 8))
            index = end
            continue
        escaped = escapes.get(char)
        if escaped is None:
            output.extend(char.encode("utf-8"))
        else:
            output.extend(escaped)
        index += 1
    try:
        return output.decode("utf-8")
    except UnicodeDecodeError:
        return body


def _is_known_runtime_artifact(path: str) -> bool:
    parts = tuple(part.casefold() for part in normalize_repo_path(path).split("/") if part)
    if any(part.startswith(".pytest_tmp") for part in parts):
        return True
    if len(parts) >= 2 and parts[0] == "web" and ".vite" in parts[1:]:
        return True
    return "strategy_library" in parts and "web_cache" in parts


def collect_changed_paths(repo_root: Path = ROOT, *, base: str = "", staged: bool = False) -> tuple[str, ...]:
    paths: list[str] = []
    if staged:
        paths.extend(_git_output(repo_root, ["diff", "--cached", "--name-only", "--diff-filter=ACMRD"]))
    else:
        paths.extend(_git_output(repo_root, ["diff", "HEAD", "--name-only", "--diff-filter=ACMRD"]))
        if base:
            paths.extend(_git_output(repo_root, ["diff", f"{base}...HEAD", "--name-only", "--diff-filter=ACMRD"]))
        paths.extend(_git_output(repo_root, ["ls-files", "--others", "--exclude-standard"]))
    return _sorted_unique(path for path in paths if not _is_known_runtime_artifact(path))


def _is_file_or_unreadable(path: str) -> bool:
    try:
        return (ROOT / Path(path)).is_file()
    except OSError:
        # Keep unexpected inaccessible paths in the validation command so it
        # fails visibly instead of making the change surface look smaller.
        return True


def _python_paths(paths: Iterable[str], *, existing_only: bool = False) -> tuple[str, ...]:
    result: list[str] = []
    for path in _sorted_unique(paths):
        if not path.casefold().endswith(".py"):
            continue
        if existing_only and not _is_file_or_unreadable(path):
            continue
        result.append(path)
    return tuple(result)


def _changed_test_paths(paths: Iterable[str], *, existing_only: bool = True) -> tuple[str, ...]:
    result: list[str] = []
    for path in _sorted_unique(paths):
        lowered = path.casefold()
        if lowered.startswith("tests/") and lowered.endswith(".py"):
            if not existing_only or _is_file_or_unreadable(path):
                result.append(path)
    return tuple(result)


def _is_generated_strategy(path: str) -> bool:
    lowered = normalize_repo_path(path).casefold()
    return lowered.startswith(
        tuple(f"strategy_library/{name}/" for name in ("generated", "custom", "builtin", "validated"))
    ) or lowered.startswith(("strategy_library/published/", "web/strategy_library/", "research/strategies/"))


def _deleted_strategy_paths() -> set[str]:
    """Only Git-confirmed deletions can replace a required target backtest."""
    try:
        return set(_git_output(ROOT, ["diff", "HEAD", "--name-only", "--diff-filter=D"]))
    except (OSError, subprocess.SubprocessError):
        return set()


def _topn_input_available() -> bool:
    try:
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from tools.check_topn_slice import _candidate_default_paths

        candidates = _candidate_default_paths()
    except Exception:
        return False
    return any(
        (candidate if Path(candidate).is_absolute() else ROOT / Path(candidate)).is_file() for candidate in candidates
    )


def gate_description(gate: str, paths: Iterable[str]) -> str:
    path_tuple = tuple(paths)
    python_paths = _python_paths(path_tuple, existing_only=True)
    if gate == "ruff" and python_paths:
        return "python -m ruff check --force-exclude " + " ".join(python_paths)
    if gate == "python_format" and python_paths and not PYTHON_FORMAT_CONFIG_PATHS.intersection(path_tuple):
        return "python -m ruff format --check " + " ".join(python_paths)
    if gate == "changed_tests":
        selected = _changed_test_paths(path_tuple, existing_only=False)
        return "python -m pytest " + " ".join(selected) + " -q" if selected else "(no selected test files)"
    if gate == "ruff" and not python_paths:
        return "(no changed Python files)"
    if gate == "strategy_backtest":
        deleted = _deleted_strategy_paths()
        concrete = tuple(
            path
            for path in path_tuple
            if _is_generated_strategy(path) and path.casefold().endswith(".py") and path not in deleted
        )
        if concrete:
            return f"python tools/codex_strategy.py backtest ... (target: {', '.join(concrete)})"
    return GATE_DESCRIPTIONS[gate]


def _runnable_gate(gate: str, paths: Iterable[str]) -> tuple[list[str], Path] | None:
    path_tuple = tuple(paths)
    if gate == "ruff":
        selected = _python_paths(path_tuple, existing_only=True)
        return ([sys.executable, "-m", "ruff", "check", "--force-exclude", *selected], ROOT) if selected else None
    if gate == "changed_tests":
        selected = _changed_test_paths(path_tuple, existing_only=False)
        return ([sys.executable, "-m", "pytest", *selected, "-q"], ROOT) if selected else None
    if gate == "python_format":
        from tools._support.validation.quality_gate_plan import ACTIVE_LINT_PATHS

        selected = _python_paths(path_tuple, existing_only=True)
        if PYTHON_FORMAT_CONFIG_PATHS.intersection(path_tuple) or not selected:
            selected = ACTIVE_LINT_PATHS
        return ([sys.executable, "-m", "ruff", "format", "--check", *selected], ROOT)
    if gate == "topn" and not _topn_input_available():
        return None

    commands: dict[str, tuple[list[str], Path]] = {
        "frontend_format": (
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "format:check"],
            ROOT / "web" / "frontend",
        ),
        "execution_contract": ([sys.executable, "-m", "pytest", *EXECUTION_CONTRACT_TEST_PATHS, "-q"], ROOT),
        "docs_contract": (
            [sys.executable, "-m", "pytest", "tests/architecture/test_documentation_contracts.py", "-q"],
            ROOT,
        ),
        "config_contract": (
            [
                sys.executable,
                "-m",
                "pytest",
                "tests/config/test_app_config.py",
                "tests/config/test_config_sections.py",
                "tests/config/test_config_validation.py",
                "-q",
            ],
            ROOT,
        ),
        "strategy_catalog": (
            [
                sys.executable,
                "-m",
                "pytest",
                "tests/strategies/test_strategy_inventory.py",
                "tests/web/test_strategy_description_contract.py",
                "-q",
            ],
            ROOT,
        ),
        "offline_smoke": ([sys.executable, "tests/test_offline_smoke.py"], ROOT),
        "strategy_lab": ([sys.executable, "-m", "pytest", "projects/strategy_lab/tests", "-q"], ROOT),
        "web_tests": ([sys.executable, "-m", "pytest", "tests/web", "-q"], ROOT),
        "frontend_unit": (
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "test:unit"],
            ROOT / "web" / "frontend",
        ),
        "authoring": ([sys.executable, "tools/llm_authoring_gate.py"], ROOT),
        "perf": ([sys.executable, "tools/perf_smoke.py", "--quick"], ROOT),
        "hotpath": ([sys.executable, "tools/hotpath_smoke.py", "--quick"], ROOT),
        "topn": ([sys.executable, "tools/check_topn_slice.py", "--date", "2025-05-16", "--top", "10"], ROOT),
        "governance_tests": ([sys.executable, "-m", "pytest", *GOVERNANCE_TEST_PATHS, "-q"], ROOT),
        "full_local": ([sys.executable, "tools/full_quality_gate.py", "--profile", "quick"], ROOT),
    }
    return commands.get(gate)


def _ruff_commands(prefix: Sequence[str], paths: Iterable[str]) -> list[list[str]]:
    """Split file arguments at the same UTF-16 limit for hooks and planned gates."""
    base_size = len(subprocess.list2cmdline(prefix).encode("utf-16-le"))
    commands: list[list[str]] = []
    batch: list[str] = []
    size = base_size
    for path in paths:
        argument_size = 2 + len(subprocess.list2cmdline([path]).encode("utf-16-le"))
        if batch and size + argument_size > 32000:
            commands.append([*prefix, *batch])
            batch = []
            size = base_size
        batch.append(path)
        size += argument_size
    if batch:
        commands.append([*prefix, *batch])
    return commands


def execute_plan(plan: ValidationPlan, *, heartbeat_seconds: float = DEFAULT_HEARTBEAT_SECONDS) -> int:
    heartbeat_interval(heartbeat_seconds)
    resolved = [(gate, _runnable_gate(gate, plan.paths_for_gate(gate))) for gate in plan.local_gates]
    manual = [gate for gate, command in resolved if command is None]
    runnable = []
    for gate, command in resolved:
        if command is not None:
            argv, cwd = command
            batches = (
                _ruff_commands(argv[:5], argv[5:]) if gate in {"ruff", "python_format"} and len(argv) > 5 else [argv]
            )
            runnable.extend((gate, (batch, cwd)) for batch in batches)
    started = perf_counter()
    for number, (gate, command) in enumerate(runnable, 1):
        argv, cwd = command
        label = f"{number}/{len(runnable)} {gate}"
        write_console(f"[RUN {label}] {' '.join(argv)}\n")
        step_started = perf_counter()
        completed = run_live_command(
            argv,
            cwd=cwd,
            label=label,
            heartbeat_seconds=heartbeat_seconds,
            overall_started=started,
            capture_output=False,
        )
        write_console(
            f"[TIME] {label}; elapsed={elapsed_text(perf_counter() - step_started)} "
            f"total={elapsed_text(perf_counter() - started)} returncode={completed.returncode}\n"
        )
        if completed.returncode != 0:
            print(f"[FAIL] local gate: {gate}")
            return completed.returncode or 1
    if manual:
        print("[MANUAL] complete these required validations:")
        for gate in manual:
            print(f"  - {gate_description(gate, plan.paths_for_gate(gate))}")
        return 2
    return 0


def plan_payload(plan: ValidationPlan) -> dict[str, Any]:
    change_surface = _change_surface_metrics(plan)
    return {
        "schema_version": 1,
        "changed_paths": list(plan.changed_paths),
        "matched_rules": {path: list(rules) for path, rules in plan.matched_rules.items()},
        "unknown_paths": list(plan.unknown_paths),
        "authority_docs": list(plan.authority_docs),
        "guidance": list(plan.guidance),
        "local_gates": list(plan.local_gates),
        "test_files": list(plan.test_files),
        "ci_gates": list(plan.ci_gates),
        "requires_local_full_gate": plan.requires_local_full_gate,
        "requires_full_ci": plan.requires_full_ci,
        "change_surface": change_surface,
        "status": "unmapped" if plan.unknown_paths else "mapped",
    }


def _change_surface_metrics(plan: ValidationPlan) -> dict[str, Any]:
    changed_tests = _changed_test_paths(plan.changed_paths)
    changed_python = _python_paths(plan.changed_paths, existing_only=False)
    module_paths = tuple(path for path in changed_python if path not in changed_tests and path != "conftest.py")
    return build_change_surface_metrics(
        changed_paths=plan.changed_paths,
        matched_rules=plan.matched_rules,
        local_gates=plan.local_gates,
        authority_docs=plan.authority_docs,
        unknown_paths=plan.unknown_paths,
        python_module_paths=module_paths,
        test_file_paths=changed_tests,
    )


def print_plan(plan: ValidationPlan) -> None:
    if not plan.changed_paths:
        print("[OK] no changed paths detected")
        return
    print(f"Changed paths ({len(plan.changed_paths)}):")
    for path in plan.changed_paths:
        print(f"  - {path} [{', '.join(plan.matched_rules[path])}]")
    print("\nLocal validation:")
    for gate in plan.local_gates:
        print(f"  - {gate_description(gate, plan.paths_for_gate(gate))}")
    print("\nRead first:")
    for path in plan.authority_docs:
        print(f"  - {path}")
    if plan.guidance:
        print("\nGuidance:")
        for item in plan.guidance:
            print(f"  - {item}")
    print("\nCI validation:")
    print("  - full CI: .github/workflows/full-ci.yml (push / pull request)")
    if plan.unknown_paths:
        print("\n[FAIL-CLOSED] unmapped paths require the local full gate:")
        for path in plan.unknown_paths:
            print(f"  - {path}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="根据变更面规划并可执行最小充分验证。")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--paths", nargs="*", help="显式提供仓库相对路径；用于脚本和测试。")
    source.add_argument("--staged", action="store_true", help="只读取 staged 路径。")
    parser.add_argument("--base", default="", help="把 base...HEAD 的已提交差异也纳入规划。")
    parser.add_argument("--execute", action="store_true", help="执行可自动化的本地 gate；默认只输出计划。")
    parser.add_argument(
        "--ruff-only", action="store_true", help="仅对 staged Python 文件运行 Ruff，供 pre-commit 使用。"
    )
    parser.add_argument("--json-out", type=Path, default=None, help="写出结构化验证计划。")
    parser.add_argument(
        "--heartbeat-seconds",
        type=heartbeat_interval,
        default=DEFAULT_HEARTBEAT_SECONDS,
        help="执行期间输出耗时心跳的间隔秒数，默认 30。",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.paths is not None:
        paths = _sorted_unique(args.paths)
    else:
        paths = collect_changed_paths(staged=bool(args.staged), base=str(args.base or ""))

    if args.ruff_only:
        python_paths = _python_paths(paths, existing_only=True)
        if not python_paths:
            return 0
        prefix = [sys.executable, "-m", "ruff", "check", "--force-exclude"]
        for command in _ruff_commands(prefix, python_paths):
            result = subprocess.run(command, cwd=ROOT, check=False)
            if result.returncode:
                return result.returncode
        return 0

    plan = build_plan(paths)
    payload = plan_payload(plan)
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    print_plan(plan)
    if args.execute:
        return execute_plan(plan, heartbeat_seconds=args.heartbeat_seconds)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
