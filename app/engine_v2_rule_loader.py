from __future__ import annotations

import importlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

from core.exceptions import ConfigurationError


def load_engine_v2_rule_profile(module_name: str, *, repo_root: Path) -> Any:
    """Load a single-file Engine V2 rule profile module.

    The module is intentionally only a rule profile provider. Signal strategy
    files remain separate and are loaded through the existing strategy path.
    """

    reference = str(module_name or "").strip()
    if not reference:
        raise ConfigurationError("run.v2_rule_module must be non-empty when loading a V2 rule profile.")

    _ensure_engine_v2_importable(repo_root)
    module = _load_rule_module(reference, repo_root=repo_root)
    _reject_signal_strategy_module(module, reference=reference)
    profile = _resolve_rule_profile(module, reference=reference)

    from engine_v2.rules import RuleProfileSpec

    if not isinstance(profile, RuleProfileSpec):
        raise ConfigurationError(
            "V2 rule module must provide a RuleProfileSpec via build_rule_profile(), "
            "RuleProfile, or RULE_PROFILE."
        )
    return profile


def _ensure_engine_v2_importable(repo_root: Path) -> None:
    src_path = Path(repo_root).resolve() / "projects" / "engine_v2" / "src"
    if not src_path.is_dir():
        raise ConfigurationError(f"Engine V2 source path does not exist: {src_path}")
    if not any(Path(path).resolve() == src_path for path in sys.path if path):
        sys.path.insert(0, str(src_path))


def _load_rule_module(reference: str, *, repo_root: Path) -> ModuleType:
    if _looks_like_path(reference):
        return _load_rule_module_from_path(reference, repo_root=repo_root)
    try:
        return importlib.import_module(reference)
    except Exception as exc:
        raise ConfigurationError(f"Failed to import V2 rule module {reference!r}: {exc}") from exc


def _looks_like_path(reference: str) -> bool:
    return reference.endswith(".py") or "/" in reference or "\\" in reference


def _load_rule_module_from_path(reference: str, *, repo_root: Path) -> ModuleType:
    path = Path(reference).expanduser()
    if not path.is_absolute():
        path = Path(repo_root).resolve() / path
    path = path.resolve()

    repo = Path(repo_root).resolve()
    try:
        path.relative_to(repo)
    except ValueError as exc:
        raise ConfigurationError(f"V2 rule module path must stay under repo root: {path}") from exc

    if not path.is_file():
        raise ConfigurationError(f"V2 rule module file does not exist: {path}")

    module_name = f"_engine_v2_rule_{abs(hash(path))}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ConfigurationError(f"Failed to create import spec for V2 rule module: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        raise ConfigurationError(f"Failed to import V2 rule module file {path}: {exc}") from exc
    return module


def _reject_signal_strategy_module(module: ModuleType, *, reference: str) -> None:
    banned_names = ("trade_function", "generate_intents", "Strategy", "STRATEGY_META")
    present = [name for name in banned_names if hasattr(module, name)]
    if present:
        raise ConfigurationError(
            f"V2 rule module {reference!r} looks like a signal strategy file; "
            f"unexpected names: {present}. Use run.v2_rule_module only for backtest/trading rules."
        )


def _resolve_rule_profile(module: ModuleType, *, reference: str) -> Any:
    builder = getattr(module, "build_rule_profile", None)
    if callable(builder):
        return builder()
    for attr_name in ("RuleProfile", "RULE_PROFILE"):
        if hasattr(module, attr_name):
            return getattr(module, attr_name)
    raise ConfigurationError(
        f"V2 rule module {reference!r} must define build_rule_profile(), RuleProfile, or RULE_PROFILE."
    )


__all__ = ["load_engine_v2_rule_profile"]
