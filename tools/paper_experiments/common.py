from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PROTOCOL_PATH = Path(__file__).with_name("protocol_v1.json")
PAPER_EXPERIMENT_SCHEMA_VERSION = 1
SUPPORTED_PROTOCOL_SCHEMA_VERSIONS = frozenset({1, 2})


class PaperExperimentError(RuntimeError):
    pass


def canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PaperExperimentError(f"cannot read JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise PaperExperimentError(f"JSON root must be an object: {path}")
    return value


def write_json(path: Path, value: object) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def load_protocol(path: Path | None = None) -> tuple[dict[str, Any], Path, str]:
    resolved = Path(path or DEFAULT_PROTOCOL_PATH).resolve()
    protocol = read_json(resolved)
    if protocol.get("schema_version") not in SUPPORTED_PROTOCOL_SCHEMA_VERSIONS:
        raise PaperExperimentError(
            f"unsupported paper experiment schema: {protocol.get('schema_version')!r}"
        )
    return protocol, resolved, sha256_file(resolved)


def _git(repo_root: Path, *args: str) -> str:
    command = [
        "git",
        "-c",
        f"safe.directory={Path(repo_root).resolve().as_posix()}",
        "-C",
        str(Path(repo_root).resolve()),
        *args,
    ]
    completed = subprocess.run(
        command,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if completed.returncode != 0:
        return ""
    return completed.stdout.strip()


def git_identity(repo_root: Path = ROOT) -> dict[str, object]:
    status = _git(repo_root, "status", "--porcelain=v1", "--untracked-files=all")
    return {
        "repo_root": str(Path(repo_root).resolve()),
        "commit": _git(repo_root, "rev-parse", "HEAD"),
        "tree": _git(repo_root, "rev-parse", "HEAD^{tree}"),
        "dirty": bool(status),
        "status_sha256": sha256_bytes(status.encode("utf-8")) if status else "",
    }


def environment_identity() -> dict[str, object]:
    import pandas as pd
    import psutil

    dependencies: dict[str, str] = {
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "psutil": psutil.__version__,
    }
    for name in ("pyarrow", "numba"):
        try:
            module = __import__(name)
        except ImportError:
            continue
        dependencies[name] = str(getattr(module, "__version__", "unknown"))
    return {
        "python": platform.python_version(),
        "executable": sys.executable,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_physical": psutil.cpu_count(logical=False),
        "cpu_logical": psutil.cpu_count(logical=True),
        "memory_bytes": int(psutil.virtual_memory().total),
        "dependencies": dependencies,
        "fixed_environment": {
            key: os.environ.get(key)
            for key in (
                "PYTHONHASHSEED",
                "OMP_NUM_THREADS",
                "OPENBLAS_NUM_THREADS",
                "MKL_NUM_THREADS",
                "NUMEXPR_NUM_THREADS",
                "NUMBA_NUM_THREADS",
            )
        },
    }


def ratio_stats(
    values: Sequence[float],
    *,
    seed: int,
    bootstrap_samples: int,
    confidence_level: float = 0.95,
) -> dict[str, object]:
    clean = np.asarray(
        [float(value) for value in values if value > 0 and math.isfinite(float(value))],
        dtype=np.float64,
    )
    if len(clean) == 0:
        return {
            "count": 0,
            "geometric_mean": None,
            "median": None,
            "ci_lower": None,
            "ci_upper": None,
        }
    logs = np.log(clean)
    rng = np.random.default_rng(int(seed))
    samples = rng.choice(
        logs,
        size=(int(bootstrap_samples), len(logs)),
        replace=True,
    ).mean(axis=1)
    alpha = 1.0 - float(confidence_level)
    return {
        "count": int(len(clean)),
        "geometric_mean": float(np.exp(logs.mean())),
        "median": float(np.median(clean)),
        "ci_lower": float(np.exp(np.quantile(samples, alpha / 2.0))),
        "ci_upper": float(np.exp(np.quantile(samples, 1.0 - alpha / 2.0))),
    }


def wilson_interval(successes: int, total: int, *, z: float = 1.959963984540054) -> tuple[float, float]:
    if total <= 0:
        return (math.nan, math.nan)
    proportion = successes / total
    denominator = 1.0 + z * z / total
    center = (proportion + z * z / (2.0 * total)) / denominator
    radius = (
        z
        * math.sqrt(
            proportion * (1.0 - proportion) / total
            + z * z / (4.0 * total * total)
        )
        / denominator
    )
    return (max(0.0, center - radius), min(1.0, center + radius))


def select_case(protocol: Mapping[str, object], case_id: str) -> dict[str, Any]:
    performance = protocol.get("performance")
    if not isinstance(performance, Mapping):
        raise PaperExperimentError("protocol.performance must be an object")
    cases = performance.get("cases")
    if not isinstance(cases, list):
        raise PaperExperimentError("protocol.performance.cases must be a list")
    for case in cases:
        if isinstance(case, dict) and str(case.get("id")) == str(case_id):
            return dict(case)
    raise PaperExperimentError(f"unknown performance case: {case_id}")


__all__ = [
    "DEFAULT_PROTOCOL_PATH",
    "PAPER_EXPERIMENT_SCHEMA_VERSION",
    "PaperExperimentError",
    "ROOT",
    "canonical_json_bytes",
    "environment_identity",
    "git_identity",
    "load_protocol",
    "ratio_stats",
    "read_json",
    "select_case",
    "sha256_bytes",
    "sha256_file",
    "wilson_interval",
    "write_json",
]
