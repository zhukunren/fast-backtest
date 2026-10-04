"""Factor library ownership, health, catalog, detail, and comparison."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping

from core.factor_config import FactorConfigData as FactorConfig
from core.factor_config import FactorConfigError, load_factor_config
from core.research_identity import stable_hash
from web.shared.generations import GenerationError

from .contracts import FACTOR_CLASSIFICATIONS, FactorCatalogItem, FactorDescription
from .generation import FactorGenerationStore, read_factor_artifact

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,79}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DESCRIPTION_SCHEMA_VERSION = 1
_STATIC_UNIVERSE_LIMITATION = (
    "Fixed static stock snapshot; point-in-time membership and survivorship-bias control are not available."
)
_DEFAULT_UNIVERSE_SCOPE = "静态股票快照"
_COMPARABILITY_FIELDS = (
    "dataset_id",
    "dataset_content_hash",
    "stock_snapshot_hash",
    "stock_code_list_hash",
    "universe",
    "start_date",
    "end_date",
    "read_lookback",
    "label_tail",
    "observation_time",
    "decision_time",
    "label_price",
    "horizons",
    "quantiles",
    "minimum_breadth",
    "factor_direction",
    "preprocessing",
    "thresholds",
    "neutralization",
    "missing_value_policy",
    "benchmark",
    "exact_horizon_policy",
    "missing_horizon_policy",
    "tie_policy",
    "metric_definitions",
    "qualification_horizon",
    "comparison",
    "runtime_schema_version",
)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read {path.name}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{path.name} must contain an object")
    return payload


def _numeric(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        selected = float(value)
    except (TypeError, ValueError):
        return None
    return selected if selected == selected and selected not in {float("inf"), float("-inf")} else None


def _description(factor_dir: Path, name: str) -> FactorDescription:
    source_path = factor_dir / "factor.py"
    description_path = factor_dir / "factor_description.json"
    if not source_path.is_file() or not description_path.is_file():
        raise ValueError("factor.py and factor_description.json are required")
    payload = _read_json(description_path)
    if payload.get("schema_version") != _DESCRIPTION_SCHEMA_VERSION:
        raise ValueError("factor_description.json schema_version is unsupported")
    if str(payload.get("name") or "") != name:
        raise ValueError("factor_description.json name does not match directory")
    source = payload.get("source")
    if not isinstance(source, Mapping):
        raise ValueError("factor_description.json source must be an object")
    if source.get("file") != "factor.py":
        raise ValueError("factor_description.json source.file must be factor.py")
    declared_hash = str(source.get("sha256") or "").casefold()
    if not _SHA256_RE.fullmatch(declared_hash) or declared_hash != _sha256_file(source_path):
        raise ValueError("factor_description.json source hash is stale")
    required = {key: str(payload.get(key) or "").strip() for key in ("title", "family", "hypothesis", "source_version")}
    missing = sorted((key for key, value in required.items() if not value), key=str.casefold)
    if missing:
        raise ValueError(f"factor_description.json missing fields: {missing}")
    return FactorDescription(
        name=name,
        title=required["title"],
        family=required["family"],
        hypothesis=required["hypothesis"],
        universe_scope=str(payload.get("universe_label") or _DEFAULT_UNIVERSE_SCOPE).strip(),
        source_version=required["source_version"],
        source_sha256=declared_hash,
    )


def _load_config(factor_dir: Path, name: str) -> FactorConfig:
    return load_factor_config(factor_dir / "config.ini", expected_name=name)


def _config_issues(path: Path, *, expected_name: str = "") -> list[str]:
    if not path.is_file():
        return ["missing config.ini"]
    try:
        config = load_factor_config(path, expected_name=expected_name or None)
    except FactorConfigError as exc:
        if "source_file" in str(exc):
            return ["config.ini factor.source_file references non-owned factor source"]
        return [f"invalid config.ini: {exc}"]
    if config.source_file != "factor.py":
        return ["config.ini factor.source_file references non-owned factor source"]
    return []


def _source_identity(factor_dir: Path, config: FactorConfig | None = None) -> dict[str, str]:
    return {
        "factor_sha256": _sha256_file(factor_dir / "factor.py"),
        "config_sha256": _sha256_file(factor_dir / "config.ini"),
        "description_sha256": _sha256_file(factor_dir / "factor_description.json"),
        "config_canonical_hash": "" if config is None else config.config_canonical_hash,
    }


def _comparability_payload(contract: Mapping[str, Any]) -> dict[str, Any]:
    return {field: contract.get(field) for field in _COMPARABILITY_FIELDS}


class FactorLibrary:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    @staticmethod
    def valid_name(name: str) -> bool:
        return bool(_NAME_RE.fullmatch(str(name)))

    def factor_dir(self, name: str) -> Path:
        selected = str(name)
        if not self.valid_name(selected):
            raise ValueError("invalid factor name")
        candidate = (self.root / selected).resolve()
        try:
            candidate.relative_to(self.root)
        except ValueError as exc:
            raise ValueError("factor path escapes library root") from exc
        return candidate

    def names(self) -> tuple[str, ...]:
        if not self.root.is_dir():
            return ()
        return tuple(
            path.name
            for path in sorted(self.root.iterdir(), key=lambda path: path.name.casefold())
            if path.is_dir() and self.valid_name(path.name)
        )

    def _identity_issues(
        self, factor_dir: Path, meta: Mapping[str, Any], *, config: FactorConfig | None = None
    ) -> list[str]:
        try:
            expected = _source_identity(factor_dir, config)
        except OSError as exc:
            return [f"source identity unavailable: {exc}"]
        declared = meta.get("source_identity")
        if not isinstance(declared, Mapping):
            return ["generation meta source_identity is missing"]
        return [f"stale {key}" for key, value in expected.items() if str(declared.get(key) or "") != value]

    @staticmethod
    def _contract_issues(
        contract: Mapping[str, Any], meta: Mapping[str, Any], config: FactorConfig | None
    ) -> list[str]:
        issues: list[str] = []
        expected_contract_hash = stable_hash(contract)
        if str(meta.get("run_contract_hash") or "") != expected_contract_hash:
            issues.append("stale run_contract_hash")
        if config is None:
            return issues
        expected = config.run_contract_fields()
        if str(contract.get("config_canonical_hash") or "") != config.config_canonical_hash:
            issues.append("config.ini canonical hash does not match RunContract")
        for field in (
            "start_date",
            "end_date",
            "read_lookback",
            "label_tail",
            "observation_time",
            "decision_time",
            "label_price",
            "factor_direction",
            "universe_prefixes",
            "preprocessing",
            "neutralization",
            "grouping",
            "missing_value_policy",
            "horizons",
            "benchmark",
            "exact_horizon_policy",
            "missing_horizon_policy",
            "quantiles",
            "tie_policy",
            "minimum_breadth",
            "metric_definitions",
            "qualification_horizon",
            "thresholds",
            "comparison",
        ):
            if stable_hash(contract.get(field)) != stable_hash(expected.get(field)):
                issues.append(f"config.ini {field} does not match RunContract")
        return issues

    def health(self, name: str) -> dict[str, Any]:
        try:
            factor_dir = self.factor_dir(name)
        except ValueError as exc:
            return {"name": str(name), "status": "invalid", "issues": [str(exc)]}
        issues: list[str] = []
        if not factor_dir.is_dir():
            return {"name": name, "status": "missing", "issues": ["factor directory does not exist"]}
        for filename in ("factor.py", "config.ini", "factor_description.json"):
            if not (factor_dir / filename).is_file():
                issues.append(f"missing {filename}")
        config: FactorConfig | None = None
        issues.extend(_config_issues(factor_dir / "config.ini", expected_name=name))
        try:
            config = _load_config(factor_dir, name)
        except FactorConfigError:
            config = None
        try:
            description = _description(factor_dir, name)
        except (OSError, ValueError) as exc:
            description = None
            issues.append(str(exc))
        store = FactorGenerationStore(factor_dir)
        generation = ""
        try:
            snapshot = store.resolve_current()
            generation = snapshot.generation_id
            meta = read_factor_artifact(snapshot, "meta.json")
            contract = read_factor_artifact(snapshot, "run_contract.json")
            issues.extend(self._identity_issues(factor_dir, meta, config=config))
            issues.extend(self._contract_issues(contract, meta, config))
        except (GenerationError, OSError) as exc:
            issues.append(f"current generation: {exc}")
        return {
            "name": name,
            "status": "healthy" if not issues else "invalid",
            "generation": generation,
            "description": None if description is None else description.to_dict(),
            "config": None if config is None else config.to_dict(),
            "config_canonical_hash": "" if config is None else config.config_canonical_hash,
            "run_contract_hash": str(meta.get("run_contract_hash") or "") if "meta" in locals() else "",
            "issues": issues,
        }

    def health_all(self) -> dict[str, Any]:
        items = [self.health(name) for name in self.names()]
        return {
            "schema_version": "factor-library-health-v1",
            "status": "healthy" if all(item["status"] == "healthy" for item in items) else "degraded",
            "items": items,
        }

    def _unpublished_item(self, name: str, description: FactorDescription, diagnostics: list[str]) -> FactorCatalogItem:
        return FactorCatalogItem(
            name=name,
            title=description.title,
            family=description.family,
            hypothesis=description.hypothesis,
            universe_scope=description.universe_scope,
            source_version=description.source_version,
            generation="",
            status="unpublished",
            classification="Invalid",
            evidence_tier="static_universe",
            static_universe_limitation=_STATIC_UNIVERSE_LIMITATION,
            objective_horizon=None,
            mean_ic=None,
            mean_rank_ic=None,
            ic_ir=None,
            rank_ic_ir=None,
            mean_long_short=None,
            valid_dates=0,
            coverage=None,
            neutralization_state="not_requested",
            evaluation_window={},
            last_run_time="",
            comparability_digest="",
            diagnostics=tuple(diagnostics),
            run_contract_hash="",
            config_canonical_hash="",
        )

    def item(self, name: str) -> FactorCatalogItem | None:
        factor_dir = self.factor_dir(name)
        if not factor_dir.is_dir():
            return None
        config: FactorConfig | None = None
        config_diagnostics = _config_issues(factor_dir / "config.ini", expected_name=name)
        try:
            config = _load_config(factor_dir, name)
        except FactorConfigError:
            config = None
        try:
            description = _description(factor_dir, name)
        except (OSError, ValueError):
            description = FactorDescription(name, name, "unknown", "", _DEFAULT_UNIVERSE_SCOPE, "", "")
        store = FactorGenerationStore(factor_dir)
        try:
            snapshot = store.resolve_current()
            meta = read_factor_artifact(snapshot, "meta.json")
            summary = read_factor_artifact(snapshot, "factor_summary.json")
            contract = read_factor_artifact(snapshot, "run_contract.json")
            metric_payload = read_factor_artifact(snapshot, "factor_metrics.json")
            exposure = read_factor_artifact(snapshot, "exposure_report.json")
        except GenerationError as exc:
            return self._unpublished_item(name, description, config_diagnostics + [str(exc)])
        diagnostics = config_diagnostics + self._identity_issues(factor_dir, meta, config=config)
        diagnostics.extend(self._contract_issues(contract, meta, config))
        metrics = metric_payload.get("metrics") if isinstance(metric_payload.get("metrics"), list) else []
        objective_horizon = (
            config.objective_horizon
            if config is not None
            else summary.get("objective_horizon", contract.get("qualification_horizon"))
        )
        selected_metric = next(
            (
                metric
                for metric in metrics
                if isinstance(metric, Mapping) and metric.get("horizon") == objective_horizon
            ),
            metrics[0] if metrics and isinstance(metrics[0], Mapping) else {},
        )
        evidence = summary.get("evidence") if isinstance(summary.get("evidence"), Mapping) else {}
        classification = str(summary.get("classification") or "Invalid")
        if classification not in FACTOR_CLASSIFICATIONS:
            classification = "Invalid"
            diagnostics.append("unsupported classification")
        if diagnostics:
            classification = "Invalid"
        status = "stale" if diagnostics else "ready"
        display_title = config.title if config is not None else description.title
        display_family = config.family if config is not None else description.family
        display_scope = config.universe_label if config is not None else description.universe_scope
        return FactorCatalogItem(
            name=name,
            title=display_title,
            family=display_family,
            hypothesis=description.hypothesis,
            universe_scope=display_scope,
            source_version=description.source_version,
            generation=snapshot.generation_id,
            status=status,
            classification=classification,
            evidence_tier=str(evidence.get("evidence_tier") or "static_universe"),
            static_universe_limitation=_STATIC_UNIVERSE_LIMITATION,
            objective_horizon=int(objective_horizon) if isinstance(objective_horizon, int) else None,
            mean_ic=_numeric(selected_metric.get("mean_ic")),
            mean_rank_ic=_numeric(selected_metric.get("mean_rank_ic")),
            ic_ir=_numeric(selected_metric.get("ic_ir")),
            rank_ic_ir=_numeric(selected_metric.get("rank_ic_ir")),
            mean_long_short=_numeric(selected_metric.get("mean_long_short")),
            valid_dates=int(selected_metric.get("valid_dates") or 0),
            coverage=_numeric(selected_metric.get("coverage")),
            neutralization_state=str(exposure.get("status") or "not_requested"),
            evaluation_window={
                "start_date": str(contract.get("start_date") or ""),
                "end_date": str(contract.get("end_date") or ""),
            },
            last_run_time=str(meta.get("generated_at") or ""),
            comparability_digest=stable_hash(_comparability_payload(contract)),
            diagnostics=tuple(diagnostics),
            run_contract_hash=str(meta.get("run_contract_hash") or ""),
            config_canonical_hash=str(contract.get("config_canonical_hash") or ""),
        )

    def catalog(self) -> dict[str, Any]:
        items = [item.to_dict() for name in self.names() if (item := self.item(name)) is not None]
        return {"schema_version": "factor-catalog-v1", "count": len(items), "items": items}

    def detail(self, name: str) -> dict[str, Any] | None:
        item = self.item(name)
        if item is None:
            return None
        factor_dir = self.factor_dir(name)
        try:
            config = _load_config(factor_dir, name)
            description = _description(factor_dir, name).to_dict()
            store = FactorGenerationStore(factor_dir)
            snapshot = store.resolve(item.generation)
            artifacts = {
                filename: read_factor_artifact(snapshot, filename)
                for filename in (
                    "meta.json",
                    "run_contract.json",
                    "factor_metrics.json",
                    "horizon_decay.json",
                    "causality.json",
                )
            }
            return {
                "schema_version": "factor-detail-v1",
                "item": item.to_dict(),
                "description": description,
                "config": config.to_dict(),
                "config_canonical_hash": config.config_canonical_hash,
                "run_contract_hash": artifacts["meta.json"].get("run_contract_hash", ""),
                "contract_identity": {
                    "generation": snapshot.generation_id,
                    "run_contract_hash": artifacts["meta.json"].get("run_contract_hash", ""),
                    "computed_run_contract_hash": stable_hash(artifacts["run_contract.json"]),
                    "config_canonical_hash": artifacts["run_contract.json"].get("config_canonical_hash", ""),
                    "current_config_canonical_hash": config.config_canonical_hash,
                },
                "meta": artifacts["meta.json"],
                "run_contract": artifacts["run_contract.json"],
                "factor_metrics": artifacts["factor_metrics.json"],
                "horizon_decay": artifacts["horizon_decay.json"],
                "causality": artifacts["causality.json"],
                "generations": list(store.list_ready()),
                "latest_attempt": store.latest_attempt(),
            }
        except (GenerationError, OSError, ValueError) as exc:
            return {"schema_version": "factor-detail-v1", "item": item.to_dict(), "error": str(exc)}

    def resource(self, name: str, filename: str, *, generation_id: str | None = None) -> dict[str, Any] | None:
        factor_dir = self.factor_dir(name)
        if not factor_dir.is_dir():
            return None
        store = FactorGenerationStore(factor_dir)
        snapshot = store.resolve(generation_id) if generation_id is not None else store.resolve_current()
        return read_factor_artifact(snapshot, filename)

    def activate(self, name: str, generation_id: str) -> dict[str, Any]:
        factor_dir = self.factor_dir(name)
        snapshot = FactorGenerationStore(factor_dir).activate(generation_id)
        return {"name": name, "generation": snapshot.generation_id, "status": "activated"}

    def compare(self, names: list[str]) -> dict[str, Any]:
        selected = list(dict.fromkeys(str(name) for name in names))
        if not 2 <= len(selected) <= 4:
            raise ValueError("factor comparison requires 2 to 4 unique names")
        details = []
        for name in selected:
            detail = self.detail(name)
            if detail is None or "run_contract" not in detail:
                raise ValueError(f"factor is unavailable for comparison: {name}")
            details.append(detail)
        contracts = [detail["run_contract"] for detail in details]
        not_ready = [detail["item"]["name"] for detail in details if detail["item"].get("status") != "ready"]
        if not_ready:
            return {
                "schema_version": "factor-compare-v1",
                "names": selected,
                "comparable": False,
                "diagnostics": [{"code": "factor_not_ready", "fields": not_ready}],
                "items": [detail["item"] for detail in details],
            }
        differing = [
            field
            for field in _COMPARABILITY_FIELDS
            if len(
                {
                    json.dumps(contract.get(field), ensure_ascii=True, sort_keys=True, default=str)
                    for contract in contracts
                }
            )
            > 1
        ]
        comparable = not differing
        payload: dict[str, Any] = {
            "schema_version": "factor-compare-v1",
            "names": selected,
            "comparable": comparable,
            "diagnostics": [] if comparable else [{"code": "contract_mismatch", "fields": differing}],
            "items": [detail["item"] for detail in details],
            "horizon_decay": {detail["item"]["name"]: detail["horizon_decay"] for detail in details},
        }
        if comparable:
            payload["daily_ic"] = {
                detail["item"]["name"]: self.resource(
                    detail["item"]["name"], "daily_ic.json", generation_id=detail["item"]["generation"]
                )
                for detail in details
            }
        return payload


__all__ = ["FactorLibrary"]
