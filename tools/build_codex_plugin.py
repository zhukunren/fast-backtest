"""Build the desktop review ZIP and the independent TuShare terminal collector."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.export_full_repo import _committed_files, export_full_repo

PLUGIN = ROOT / "plugins" / "jshs-strategy-research"
MANIFEST = ".codex-plugin/plugin.json"
RUNTIME_PATH = "skills/jshs-workspace-setup/runtime"
ROOT_FILES = {"LICENSE", "main.py", "requirements.txt", "constraints-ci.txt"}
RUNTIME_PACKAGES = {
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
    "trading",
}
RUNTIME_CONFIG = {"config/config.ini", "config/config.example.ini", "config/strategy-deployment.json"}
AUTHOR_TOOLS = (
    "tools/_support/__init__.py",
    "tools/_support/agent_backtest_feedback.py",
    "tools/agent_strategy_backtest.py",
    "tools/codex_strategy.py",
)
COLLECTOR_TOOL = "tools/collect_plugin_market_data.py"
COLLECTOR_FILES = {
    "tools/_support/__init__.py",
    "tools/update_panel_online.py",
    *(
        f"tools/_support/{name}.py"
        for name in (
            "panel_build_outputs",
            "panel_build_sources",
            "panel_build_stats",
            "panel_daily_catalog",
            "panel_daily_checkpoint",
            "panel_daily_sink",
            "panel_daily_sources",
            "panel_name_history",
            "panel_online_io",
            "panel_online_stream",
        )
    ),
}
EXCLUDED_NAME = re.compile(r"(^|[/_.-])(paper|eswa|softwarex|manuscript|replication|jss)([/_.-]|$)", re.I)


def runtime_member(relative: str) -> bool:
    if EXCLUDED_NAME.search(relative):
        return False
    if relative in ROOT_FILES | RUNTIME_CONFIG:
        return True
    path = Path(relative)
    if path.parts[0] not in RUNTIME_PACKAGES:
        return False
    if path.suffix == ".py":
        return True
    return relative.startswith(("strategies/templates/", "strategies/authoring/recipes/")) and path.suffix in {
        ".json",
        ".md",
        ".toml",
    }


def committed_members(paths) -> dict[str, bytes]:
    actual = _committed_files(sorted(paths, key=str.casefold))
    files = {}
    for path, content in actual.items():
        if content is None:
            raise ValueError(f"Release input must be committed: {path}")
        files[path] = content
    return files


def public_workspace(target: Path, version: str) -> tuple[dict[str, bytes], str]:
    failures = export_full_repo(target=target)
    if failures:
        raise ValueError("V1 public export failed:\n" + "\n".join(failures))
    manifest = json.loads((target / "FULL_PUBLIC_RELEASE_MANIFEST.json").read_text(encoding="utf-8"))
    if manifest["untracked_release_inputs"] or not manifest["generated_from_tracked_files"]:
        raise ValueError("The V1 export has untracked release inputs.")
    source_commit = manifest["source_commit"]
    if not re.fullmatch(r"[0-9a-f]{40,64}", source_commit):
        raise ValueError("The V1 export is missing its Git revision.")
    paths = sorted((p for p in target.rglob("*") if p.is_file()), key=lambda p: p.as_posix().casefold())
    files = {
        path.relative_to(target).as_posix(): path.read_bytes()
        for path in paths
        if runtime_member(path.relative_to(target).as_posix())
    }
    files.update(committed_members(AUTHOR_TOOLS))
    files[".jshs-release.json"] = json_bytes({"source_commit": source_commit, "plugin_version": version})
    return files, source_commit


def json_bytes(payload) -> bytes:
    return (json.dumps(payload, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode("utf-8")


def write_zip(path: Path, files: dict[str, bytes]) -> dict[str, object]:
    seen = set()
    for name in files:
        if EXCLUDED_NAME.search(name) or Path(name).suffix in {
            ".pdf",
            ".tex",
            ".bib",
            ".parquet",
            ".csv",
            ".db",
            ".pyc",
        }:
            raise ValueError(f"Unexpected release file: {name}")
        normalized = unicodedata.normalize("NFC", name).casefold()
        if normalized in seen:
            raise ValueError(f"Conflicting release path: {name}")
        seen.add(normalized)
    if len(files) > 5000 or sum(map(len, files.values())) > 512 * 1024**2:
        raise ValueError("Bundle exceeds OpenAI archive limits.")
    with ZipFile(path, "x", compression=ZIP_DEFLATED) as archive:
        for name in sorted(files, key=str.casefold):
            archive.writestr(ZipInfo(name), files[name], compress_type=ZIP_DEFLATED)
    if path.stat().st_size > 100_000_000:
        raise ValueError("Compressed bundle exceeds 100 MB.")
    return {
        "name": path.name,
        "files": len(files),
        "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def https_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise argparse.ArgumentTypeError("Use a public HTTPS address without embedded credentials.")
    return value


def build(output: Path, urls: dict[str, str | None]) -> dict[str, object]:
    plugin_files = {}
    allowed_suffixes = {".json", ".md", ".py", ".ps1", ".sh", ".svg", ".txt", ".yaml"}
    for path in sorted(PLUGIN.rglob("*"), key=lambda p: p.as_posix().casefold()):
        if path.is_file() and path.suffix in allowed_suffixes:
            if path.is_symlink():
                raise ValueError(f"Plugin files must be regular files: {path}")
            content = path.read_bytes()
            if path.suffix == ".sh":
                content = content.replace(b"\r\n", b"\n")
            plugin_files[path.relative_to(PLUGIN).as_posix()] = content
    manifest = json.loads(plugin_files[MANIFEST])
    manifest["interface"].update({key: value for key, value in urls.items() if value})
    plugin_files[MANIFEST] = json_bytes(manifest)
    plugin_files["LICENSE"] = (ROOT / "LICENSE").read_bytes()
    output.mkdir(parents=True, exist_ok=False)

    with tempfile.TemporaryDirectory(prefix=".package-", dir=output) as temporary:
        stage = Path(temporary)
        files, source_commit = public_workspace(stage / "public-v1", manifest["version"])
        plugin_files.update({f"{RUNTIME_PATH}/{name}": content for name, content in files.items()})
        collector = committed_members(COLLECTOR_FILES)
        collector[COLLECTOR_TOOL] = (ROOT / COLLECTOR_TOOL).read_bytes()
        collector["LICENSE"] = plugin_files["LICENSE"]
        collector["README.md"] = (ROOT / "docs/full/plugin_local_market_data.md").read_bytes()
        packages = [
            write_zip(stage / "jshs-strategy-research.zip", plugin_files),
            write_zip(stage / "jshs-tushare-local-collector.zip", collector),
        ]
        for package in packages:
            name = str(package["name"])
            (stage / name).rename(output / name)
    report = {"source_commit": source_commit, "plugin_version": manifest["version"], "packages": packages}
    (output / "sha256.json").write_bytes(json_bytes(report))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--website-url", type=https_url)
    parser.add_argument("--support-url", type=https_url)
    parser.add_argument("--privacy-url", type=https_url)
    args = parser.parse_args()
    report = build(
        args.output.resolve(),
        {"websiteURL": args.website_url, "supportURL": args.support_url, "privacyPolicyURL": args.privacy_url},
    )
    print(json_bytes(report).decode("utf-8"), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
