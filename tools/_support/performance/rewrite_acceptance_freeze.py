"""Freeze the independent pre-isolation oracle and full current Web workload."""

from __future__ import annotations

import ast
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from tools._support.performance.build_web27_protocol_support import EXPECTED_WEB_OWNER_COUNT, file_digest

_PRODUCT_ROOTS = {
    "src",
    "app",
    "backtest",
    "config",
    "core",
    "data",
    "factor_library",
    "factor_runtime",
    "quant_runtime",
    "runtime_lifecycle",
    "strategies",
    "strategy_library",
    "tools",
    "trading",
    "web",
}
_SOURCE_SUFFIXES = {".py", ".ini", ".json", ".toml", ".txt", ".lock"}


def hook_index_symbols(source: str) -> set[str]:
    """Read actual provider arguments, including literal codes outside metadata."""
    tree = ast.parse(source)
    readers = {"read_index_for_timing", "read_index_timing_frame", "read_index_daily_from_akshare"}
    names: dict[str, list[ast.AST]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            readers.update(alias.asname or alias.name for alias in node.names if alias.name in readers)
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and node.value is not None:
                    names.setdefault(target.id, []).append(node.value)

    def resolve(node: ast.AST, visited: frozenset[str] = frozenset()) -> set[str]:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return {node.value}
        if isinstance(node, ast.Name) and node.id not in visited:
            values = names.get(node.id, [])
            return {symbol for value in values for symbol in resolve(value, visited | {node.id})}
        raise ValueError("index provider symbol cannot be frozen statically: " + ast.unparse(node))

    result: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = (
            node.func.id
            if isinstance(node.func, ast.Name)
            else node.func.attr
            if isinstance(node.func, ast.Attribute)
            else ""
        )
        if name in readers:
            argument = (
                node.args[0]
                if node.args
                else next((kw.value for kw in node.keywords if kw.arg in {"symbol_code", "index_code"}), None)
            )
            if argument is None:
                raise ValueError("index provider call has no symbol")
            symbols = resolve(argument)
            if not symbols:
                raise ValueError("index provider symbol has no frozen value")
            result.update(symbols)
    return result


def _git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=root)


def _write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _source_paths(root: Path) -> list[str]:
    paths = _git(root, "ls-files", "-z").split(b"\0")
    paths += _git(root, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0")
    return sorted(
        {
            p
            for raw in paths
            if raw
            and (p := raw.decode("utf-8"))
            and Path(p).suffix in _SOURCE_SUFFIXES
            and (Path(p).parts[0] in _PRODUCT_ROOTS or len(Path(p).parts) == 1)
            and (root / p).is_file()
        },
        key=str.casefold,
    )


def _inventory(source_root: Path) -> dict:
    script = """
import json
from pathlib import Path
from strategies.api import load_strategy_descriptor
owners=[]
library=Path('strategy_library')
published=library/'published'
unified=published.is_dir() or Path('core/strategy_catalog.py').is_file()
if unified:
    from core.strategy_catalog import published_source
for config in sorted((published if unified else Path('web/strategy_library')).glob('*/config.ini'),key=lambda p:str(p).casefold()):
    source=published_source(config.parent.resolve(), library=library.resolve()).relative_to(Path.cwd()) if unified else config.with_name('strategy.py')
    descriptor=load_strategy_descriptor(str(source.resolve()))
    meta=descriptor.strategy.STRATEGY_META
    owners.append({'kind':'web','semantic_id':'web:'+config.parent.name,
        'source_path':source.as_posix(),'config_path':config.as_posix(),'baseline_module':source.with_suffix('').as_posix().replace('/','.'),
        'parameters':dict(descriptor.parameters),'mode':descriptor.plan.execution_mode,
        'scope':descriptor.spec.feature_scope,'contract_hash':descriptor.contract_hash,
        'requirements':descriptor.requirements.to_dict(),'meta':meta})
print(json.dumps({'owners':owners},default=str))
"""
    from core import checkout_import_roots

    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(map(str, checkout_import_roots(source_root))),
        "ALLOW_UNSAFE_STRATEGY_PATH": "1",
    }
    completed = subprocess.run(
        [sys.executable, "-B", "-c", script],
        cwd=source_root,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(completed.stdout.splitlines()[-1])


def freeze_repair_pair(workspace: Path, destination: Path, evidence: Path, *, baseline_ref: str) -> None:
    """Reconstruct the recorded pre-repair source, retaining unrelated overlays.

    Only files changed by the isolation repair are restored from its independent
    Git parent. Every saved original strategy is verified against that commit.
    This cannot manufacture missing baseline owners from candidate code.
    """
    workspace, destination, evidence = workspace.resolve(), destination.resolve(), evidence.resolve()
    commit = _git(workspace, "rev-parse", baseline_ref + "^{commit}").decode().strip()
    originals = json.loads((evidence / "source_before.json").read_text(encoding="utf-8"))
    changed = json.loads((evidence / "changed_python.json").read_text(encoding="utf-8"))
    for raw, source in originals.items():
        name = Path(raw).as_posix()
        prior = _git(workspace, "show", commit + ":" + name)
        if prior.decode("utf-8").replace("\r\n", "\n") != source:
            raise ValueError(f"independent Git oracle does not match saved pre-repair source: {name}")
    destination.mkdir(parents=True, exist_ok=False)
    baseline, candidate = destination / "baseline_source", destination / "candidate_source"
    paths = _source_paths(workspace)
    for name in paths:
        for root in (baseline, candidate):
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(workspace / name, target)
    restored = {Path(p).as_posix() for p in changed if Path(p).parts[0] in _PRODUCT_ROOTS}
    restored.update(Path(p).as_posix() for p in originals)
    restored.add("config/strategy-deployment.json")
    restored.update(
        str(Path(p).with_name("strategy_description.json")).replace("\\", "/")
        for p in originals
        if Path(p).parts[0] == "web"
    )
    for name in sorted(restored, key=str.casefold):
        target = baseline / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_git(workspace, "show", commit + ":" + name))
    inventory = _inventory(baseline)
    if len(inventory["owners"]) != EXPECTED_WEB_OWNER_COUNT:
        raise ValueError("independent baseline does not contain every current Web owner")
    selected = {item["semantic_id"]: baseline / item["source_path"] for item in inventory["owners"]}
    for original in originals:
        path = Path(original)
        if path.parts[:2] == ("web", "strategy_library") and path.name == "strategy.py":
            source = selected.get("web:" + path.parent.name)
            if source is None or file_digest(source) != file_digest(baseline / path):
                raise ValueError(f"frozen baseline does not execute the independently restored source: {original}")
    _write(destination / "strategy_inventory.json", inventory)
    # Full source closures are frozen independently, including framework and
    # inherited unrelated workspace changes on both sides.
    manifests = {}
    for label, root in (("baseline", baseline), ("candidate", candidate)):
        entries = [
            {"path": p.relative_to(root).as_posix(), "sha256": file_digest(p), "bytes": p.stat().st_size}
            for p in sorted(root.rglob("*"), key=lambda p: str(p).casefold())
            if p.is_file() and "__pycache__" not in p.parts
        ]
        _write(destination / (label + "_source_manifest.json"), {"files": entries})
        manifests[label] = entries
    archive = destination / "baseline_source.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
        for item in manifests["baseline"]:
            zipped.write(baseline / item["path"], item["path"])
    data_root = destination / "data"
    data_root.mkdir()
    inputs = []
    for name in ("stock_daily.parquet", "stock_daily.manifest.json", "stock_basic.csv", "trade_calendar.csv"):
        original, target = workspace / "data/panel_cache" / name, data_root / name
        before = file_digest(original)
        shutil.copy2(original, target)
        if file_digest(target) != before or file_digest(original) != before:
            raise ValueError(f"input changed while freezing: {original}")
        inputs.append(
            {"path": "data/" + name, "original": str(original), "sha256": before, "bytes": target.stat().st_size}
        )
    panel = json.loads((data_root / "stock_daily.manifest.json").read_text(encoding="utf-8"))
    from data.akshare_source import read_index_daily_from_akshare

    codes = {"399006.SZ"}
    for owner in inventory["owners"]:
        meta = owner["meta"]
        if meta.get("use_index_timing"):
            # Same explicit default used by strategies.timing.build_index_time_ok.
            codes.add(meta.get("index_code") or "399006.SZ")
        baseline_source = baseline / owner["source_path"]
        candidate_source = candidate / owner["source_path"]
        old_codes = hook_index_symbols(baseline_source.read_text(encoding="utf-8"))
        new_codes = hook_index_symbols(candidate_source.read_text(encoding="utf-8"))
        if old_codes != new_codes:
            raise ValueError("index provider dependencies differ for " + owner["semantic_id"])
        owner["required_index_codes"] = sorted(old_codes | {"399006.SZ"}, key=str.casefold)
        codes.update(old_codes)
        if meta.get("use_board_timing") or meta.get("require_board_member"):
            raise ValueError("board/reference inputs require an explicit frozen provider")
    _write(destination / "strategy_inventory.json", inventory)
    for code in sorted(codes, key=str.casefold):
        frame = read_index_daily_from_akshare(
            code,
            start_date="20180101",
            end_date=str(panel["max_trade_date"])[:10].replace("-", ""),
            columns=["trade_date", "open", "high", "low", "close", "volume"],
        )
        if frame.empty:
            raise ValueError(f"cannot freeze required index: {code}")
        target = data_root / (code + ".csv")
        frame.sort_values("trade_date", kind="mergesort").to_csv(target, index=False)
        inputs.append(
            {
                "path": "data/" + target.name,
                "original": str(target),
                "role": "index:" + code,
                "sha256": file_digest(target),
                "bytes": target.stat().st_size,
            }
        )
    _write(
        destination / "source_and_inputs.json",
        {
            "status": "frozen",
            "baseline_commit": commit,
            "baseline_provenance": {
                "repair_evidence": str(evidence),
                "restored_files": sorted(restored, key=str.casefold),
                "saved_originals_verified": len(originals),
                "unrelated_workspace_overlay": "retained identically on both sides",
            },
            "source_files": manifests["baseline"],
            "input_files": inputs,
            "source_archive_sha256": file_digest(archive),
            "candidate_manifest": str(destination / "candidate_source_manifest.json"),
            "candidate_manifest_sha256": file_digest(destination / "candidate_source_manifest.json"),
            "python": sys.version,
            "platform": sys.platform,
            "packages": sorted((dist.metadata["Name"], dist.version) for dist in importlib.metadata.distributions()),
        },
    )
