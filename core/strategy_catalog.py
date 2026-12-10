"""Resolve strategy sources shared by the CLI and published Web profiles."""

from __future__ import annotations

import configparser
import hashlib
import json
import re
from pathlib import Path

STRATEGY_LIBRARY = Path(__file__).resolve().parents[1] / "strategy_library"
PUBLISHED_STRATEGIES = STRATEGY_LIBRARY / "published"
STRATEGY_FAMILIES = ("builtin", "custom", "generated", "validated")
_MODULE = re.compile(r"strategy_library\.(builtin|custom|generated|validated)\.([A-Za-z][A-Za-z0-9_]*)")


def research_strategy_directory(repo_root: Path) -> Path:
    """Location of working research sources in a development checkout."""
    return repo_root / "research" / "strategies"


def is_research_strategy(path: Path, repo_root: Path) -> bool:
    """Recognize a regular, directly owned research module in this checkout."""
    directory = research_strategy_directory(repo_root.resolve())
    return (
        path.parent == directory
        and path.suffix == ".py"
        and path.stem.isidentifier()
        and path.resolve() == path
        and path.is_file()
    )


def generated_source_path(path: Path, repo_root: Path) -> Path:
    """Resolve an existing generated strategy, giving the product library priority."""
    root = repo_root.resolve()
    if path.parent == root / "strategy_library" / "generated" and not path.exists():
        research = research_strategy_directory(root) / path.name
        if is_research_strategy(research, root):
            return research
    return path


def research_strategy_sources(library: Path) -> list[Path]:
    root = library.resolve().parent
    return sorted(
        (
            source
            for source in research_strategy_directory(root).glob("*.py")
            if not source.stem.startswith("_")
            and source.stem != "common"
            and is_research_strategy(source, root)
            and not (library / "generated" / source.name).exists()
        ),
        key=lambda source: source.name.casefold(),
    )


def strategy_module_from_path(path: Path, repo_root: Path) -> str | None:
    """Map a local source back to its public Python name, including workspace drafts."""
    try:
        relative = path.resolve().relative_to(repo_root.resolve())
    except (OSError, RuntimeError, ValueError):
        return None
    if relative.suffix.casefold() != ".py":
        return None
    if len(relative.parts) == 3 and relative.parts[:2] == ("research", "strategies"):
        return f"strategy_library.generated.{relative.stem}"
    return ".".join(relative.with_suffix("").parts)


def published_alias(ref: str, repo_root: Path) -> Path | None:
    """Old Web module/file names and published module names identify a profile."""
    if "strategy_library" not in ref:
        return None
    path = Path(ref)
    if path.is_absolute():
        try:
            path = path.relative_to(repo_root.resolve())
        except ValueError:
            return None
    parts = path.as_posix().replace("\\", "/").split("/") if "/" in ref or "\\" in ref else ref.split(".")
    if (
        len(parts) == 4
        and tuple(parts[:2]) in {("web", "strategy_library"), ("strategy_library", "published")}
        and re.fullmatch(r"[A-Za-z0-9_-]+", parts[2])
        and parts[3] in {"strategy", "strategy.py"}
    ):
        return repo_root / "strategy_library" / "published" / parts[2]
    return None


def has_publication(directory: Path) -> bool:
    config = directory / "config.ini"
    try:
        return not directory.name.startswith(("_", ".")) and config.is_file() and config.resolve() == config.absolute()
    except (OSError, RuntimeError):
        return False


def publication_directories(root: Path = PUBLISHED_STRATEGIES) -> list[Path]:
    """A publication config opts a strategy into the catalog; cached artifacts alone never do."""
    return sorted(
        (config.parent for config in root.glob("*/config.ini") if has_publication(config.parent)),
        key=lambda path: path.name.casefold(),
    )


def resolve_profile_source(directory: Path, module: object, *, library: Path | None = None) -> Path | None:
    """Published profiles may select a library module. Portable packages own their local Python file."""
    text = str(module or "").strip()
    match = _MODULE.fullmatch(text)
    try:
        owner = directory.resolve()
        if directory.absolute() != owner:
            return None
        if match:
            if library is None:
                library = owner.parent.parent
                if library.name != "strategy_library":
                    return None
            published = library.resolve() / "published"
            if owner.parent != published or match[2] == "common":
                return None
            path = library.resolve() / match[1] / (match[2] + ".py")
            if path.resolve() != path:
                return None
        else:
            relative = Path(text.replace("\\", "/"))
            if (
                ":" in text
                or relative.is_absolute()
                or relative.drive
                or relative.suffix != ".py"
                or ".." in relative.parts
            ):
                return None
            path = owner / relative
            if path.resolve() != path or not path.is_relative_to(owner):
                return None
        return path if path.is_file() else None
    except (OSError, RuntimeError, ValueError):
        return None


def published_source(directory: Path, *, library: Path | None = None) -> Path | None:
    if not has_publication(directory):
        return None
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(directory / "config.ini", encoding="utf-8-sig")
    return resolve_profile_source(directory, parser.get("strategy", "module", fallback=""), library=library)


def _family_sources(library: Path) -> set[Path]:
    return {
        path.resolve()
        for family in STRATEGY_FAMILIES
        for path in (library / family).glob("*.py")
        if path.is_file()
        and path.resolve() == path.absolute()
        and not path.stem.startswith("_")
        and path.stem != "common"
    }


def matching_source(library: Path, name: str, content: bytes) -> Path | None:
    """Find a unique shared owner; a named strategy cannot be replaced by an upload."""
    paths = _family_sources(library)
    named = [p for p in paths if p.stem.casefold() == name.casefold()]
    matches = [
        p
        for p in sorted(named or paths, key=lambda path: path.as_posix().casefold())
        if _MODULE.fullmatch(f"strategy_library.{p.parent.name}.{p.stem}")
        and p.stat().st_size == len(content)
        and p.read_bytes() == content
    ]
    if (named and not matches) or len(matches) > 1:
        raise ValueError("已有同名或多个匹配的共享策略，请显式配置发布模块")
    return matches[0] if matches else None


def original_generated_source(profile: Path, source: Path, *, library: Path) -> Path | None:
    """Find the original of a byte-identical published migration copy."""
    if not source.is_relative_to(profile.absolute()):
        return None
    description = profile / "strategy_description.json"
    try:
        if description.resolve() != description.absolute():
            return None
        metadata = json.loads(description.read_bytes())["source"]
        original_file = metadata["original_file"]
        if not re.fullmatch(r"strategy_library/generated/[A-Za-z][A-Za-z0-9_]*\.py", original_file):
            return None
        original_module = original_file.removesuffix(".py").replace("/", ".")
        original = resolve_profile_source(profile, original_module, library=library)
        if original is None:
            return None
        content = source.read_bytes()
        if hashlib.sha256(content).hexdigest() == metadata["sha256"] and original.read_bytes() == content:
            return original
    except (KeyError, OSError, RuntimeError, TypeError, ValueError):
        pass
    return None


def library_sources(library: Path = STRATEGY_LIBRARY) -> list[Path]:
    """Enumerate the unified library once for an explicit whole-library CLI run."""
    sources = _family_sources(library)
    sources.update(research_strategy_sources(library))
    for profile in publication_directories(library / "published"):
        source = published_source(profile, library=library)
        if source is None:
            raise ValueError(f"发布配置缺少可解析的策略源码: {profile}")
        if source not in sources and original_generated_source(profile, source, library=library) not in sources:
            sources.add(source)
    return sorted(sources, key=lambda path: path.as_posix().casefold())


def bind_profile_module(config: bytes, module: str) -> bytes:
    """Change only the source declaration when materializing a portable profile."""
    text = config.decode("utf-8")
    section = ""
    lines = text.splitlines(keepends=True)
    for index, line in enumerate(lines):
        header = re.match(r"^\s*\[([^\]]+)\]", line.lstrip("\ufeff"))
        if header:
            section = header[1]
        elif section == "strategy":
            changed, count = re.subn(
                r"^([ \t]*module[ \t]*[=:][ \t]*)[^\s;#]+", lambda m: m[1] + module, line, flags=re.IGNORECASE
            )
            if count:
                lines[index] = changed
                return "".join(lines).encode("utf-8")
    raise ValueError("strategy profile is missing [strategy] module")
