from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path
from types import ModuleType
from uuid import uuid4

from projects.factor_research.factorlab.security import validate_factor_code_security
from projects.factor_research.factorlab.validator import validate_factor_structure

from .base import FactorMeta, normalize_factor_meta


def _canonical_factor_ref(ref: str) -> str:
    text = str(ref or "").strip()
    if text == "factors":
        return "projects.factor_research.factors"
    if text.startswith("factors."):
        return f"projects.factor_research.{text}"
    return text


def _resolve_module_source(ref: str) -> tuple[Path, bool, str]:
    candidate = Path(ref)
    if candidate.suffix.lower() == ".py" and candidate.exists():
        return candidate.resolve(), True, ref

    module_ref = _canonical_factor_ref(ref)
    spec = importlib.util.find_spec(module_ref)
    if spec is None or not spec.origin:
        raise FileNotFoundError(f"无法定位因子模块源码: {ref}")
    path = Path(spec.origin).resolve()
    if not path.exists():
        raise FileNotFoundError(f"因子模块源码不存在: {path}")
    return path, False, module_ref


def _load_module_from_path(path: Path) -> ModuleType:
    module_name = f"_factor_dynamic_{uuid4().hex}"
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    if spec is None or spec.loader is None:
        raise ImportError(f"无法从路径加载因子模块: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_factor(ref: str) -> ModuleType:
    source_path, is_path_ref, module_ref = _resolve_module_source(ref)
    source = source_path.read_text(encoding="utf-8")
    validate_factor_code_security(source, source=str(source_path))
    errors = validate_factor_structure(source)
    if errors:
        raise ValueError(f"因子结构校验失败: {'; '.join(errors)}")

    if is_path_ref:
        module = _load_module_from_path(source_path)
    else:
        module = importlib.import_module(module_ref)
    meta = normalize_factor_meta(getattr(module, "FACTOR_META", None), getattr(module, "__name__", ref))
    setattr(module, "_FACTOR_META_NORMALIZED", meta)
    setattr(module, "__factor_source_path__", str(source_path))
    return module


def get_factor_meta(module: ModuleType) -> FactorMeta:
    cached = getattr(module, "_FACTOR_META_NORMALIZED", None)
    if isinstance(cached, FactorMeta):
        return cached
    meta = normalize_factor_meta(
        getattr(module, "FACTOR_META", None),
        getattr(module, "__name__", "<factor>"),
    )
    setattr(module, "_FACTOR_META_NORMALIZED", meta)
    return meta


def get_factor_source_path(module: ModuleType) -> Path | None:
    raw_path = str(getattr(module, "__factor_source_path__", "") or "").strip()
    if not raw_path:
        raw_file = str(getattr(module, "__file__", "") or "").strip()
        raw_path = raw_file
    if not raw_path:
        return None
    return Path(raw_path).resolve()
