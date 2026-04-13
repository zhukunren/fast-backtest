"""Local benchmark batch aggregation and leaderboard for Engine V3."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping


def _as_optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _normalized_text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _resolve_batch_index_paths(batch_root: Path | str) -> tuple[Path, ...]:
    root = Path(batch_root).resolve()
    if not root.exists():
        raise FileNotFoundError(f"batch root does not exist: {root}")
    if root.is_file():
        if root.name.casefold() != "batch_index.json":
            raise ValueError(f"batch root expects a directory or batch_index.json: {root}")
        return (root,)

    direct_batch_index = root / "batch_index.json"
    if direct_batch_index.exists():
        return (direct_batch_index,)

    candidates = tuple(
        path / "batch_index.json"
        for path in sorted(root.iterdir(), key=lambda item: item.name.casefold())
        if path.is_dir() and (path / "batch_index.json").exists()
    )
    if not candidates:
        raise ValueError(f"no batch_index.json files found under batch root: {root}")
    return candidates


def _load_batch_payload(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["_batch_index_path"] = str(path)
    payload["_batch_dir"] = str(path.parent.resolve())
    return payload


@dataclass(frozen=True, slots=True)
class BenchmarkLeaderboardArtifactPaths:
    benchmark_leaderboard_json: str
    leaderboard_json: str
    summary_md: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class BenchmarkBatchSummaryItem:
    batch_id: str
    batch_dir: str
    generated_at_utc: str | None
    requested_workload_count: int
    completed_count: int
    failed_count: int
    best_workload_id: str | None
    best_top_strategy_id: str | None
    best_final_net_value: float | None
    average_top_final_net_value: float | None
    dataset_ids: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["dataset_ids"] = list(self.dataset_ids)
        return payload


@dataclass(frozen=True, slots=True)
class BenchmarkLeaderboardItem:
    rank: int
    batch_id: str
    batch_dir: str
    workload_id: str
    dataset_id: str | None
    top_strategy_id: str | None
    top_final_net_value: float | None
    warning_count: int
    completed_template_count: int
    failed_template_count: int
    run_id: str | None
    run_dir: str | None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class BenchmarkLeaderboardReport:
    batch_root: str
    output_dir: str
    batch_count: int
    leaderboard_count: int
    total_completed_workloads: int
    total_failed_workloads: int
    summary_top_n: int
    batch_summaries: tuple[BenchmarkBatchSummaryItem, ...]
    leaderboard: tuple[BenchmarkLeaderboardItem, ...]
    artifact_paths: BenchmarkLeaderboardArtifactPaths

    def as_dict(self) -> dict[str, Any]:
        return {
            "batch_root": self.batch_root,
            "output_dir": self.output_dir,
            "batch_count": self.batch_count,
            "leaderboard_count": self.leaderboard_count,
            "total_completed_workloads": self.total_completed_workloads,
            "total_failed_workloads": self.total_failed_workloads,
            "summary_top_n": self.summary_top_n,
            "batch_summaries": [item.as_dict() for item in self.batch_summaries],
            "leaderboard": [item.as_dict() for item in self.leaderboard],
            "artifact_paths": self.artifact_paths.as_dict(),
        }


def _batch_items(payload: Mapping[str, Any]) -> tuple[Mapping[str, Any], ...]:
    raw_items = payload.get("items")
    if not isinstance(raw_items, list):
        return ()
    values: list[Mapping[str, Any]] = []
    for item in raw_items:
        if isinstance(item, Mapping):
            values.append(item)
    return tuple(values)


def _best_item(items: tuple[Mapping[str, Any], ...]) -> Mapping[str, Any] | None:
    values: list[tuple[float, str, Mapping[str, Any]]] = []
    for item in items:
        top_final_net_value = _as_optional_float(item.get("top_final_net_value"))
        if top_final_net_value is None:
            continue
        workload_id = str(item.get("workload_id") or "").strip()
        values.append((top_final_net_value, workload_id, item))
    if not values:
        return None
    values.sort(key=lambda entry: (-entry[0], entry[1].casefold()))
    return values[0][2]


def _build_batch_summary(payload: Mapping[str, Any]) -> BenchmarkBatchSummaryItem:
    items = _batch_items(payload)
    best_item = _best_item(items)
    numeric_values = [
        value
        for value in (_as_optional_float(item.get("top_final_net_value")) for item in items)
        if value is not None
    ]
    dataset_ids = tuple(
        sorted(
            {
                dataset_id
                for dataset_id in (_normalized_text(item.get("dataset_id")) for item in items)
                if dataset_id is not None
            },
            key=str.casefold,
        )
    )
    average_top_final_net_value = None
    if numeric_values:
        average_top_final_net_value = sum(numeric_values) / len(numeric_values)
    return BenchmarkBatchSummaryItem(
        batch_id=str(payload.get("batch_id") or "").strip(),
        batch_dir=str(payload.get("_batch_dir") or "").strip(),
        generated_at_utc=_normalized_text(payload.get("generated_at_utc")),
        requested_workload_count=len(list(payload.get("requested_workload_ids") or [])),
        completed_count=int(payload.get("completed_count") or 0),
        failed_count=int(payload.get("failed_count") or 0),
        best_workload_id=None if best_item is None else _normalized_text(best_item.get("workload_id")),
        best_top_strategy_id=None if best_item is None else _normalized_text(best_item.get("top_strategy_id")),
        best_final_net_value=None if best_item is None else _as_optional_float(best_item.get("top_final_net_value")),
        average_top_final_net_value=average_top_final_net_value,
        dataset_ids=dataset_ids,
    )


def _leaderboard_sort_key(item: BenchmarkLeaderboardItem) -> tuple[int, float, str, str]:
    if item.top_final_net_value is None:
        return (1, 0.0, item.batch_id.casefold(), item.workload_id.casefold())
    return (0, -float(item.top_final_net_value), item.batch_id.casefold(), item.workload_id.casefold())


def _build_leaderboard_items(payload: Mapping[str, Any]) -> list[BenchmarkLeaderboardItem]:
    batch_id = str(payload.get("batch_id") or "").strip()
    batch_dir = str(payload.get("_batch_dir") or "").strip()
    items: list[BenchmarkLeaderboardItem] = []
    for raw_item in _batch_items(payload):
        workload_id = str(raw_item.get("workload_id") or "").strip()
        if not workload_id:
            continue
        items.append(
            BenchmarkLeaderboardItem(
                rank=0,
                batch_id=batch_id,
                batch_dir=batch_dir,
                workload_id=workload_id,
                dataset_id=_normalized_text(raw_item.get("dataset_id")),
                top_strategy_id=_normalized_text(raw_item.get("top_strategy_id")),
                top_final_net_value=_as_optional_float(raw_item.get("top_final_net_value")),
                warning_count=int(raw_item.get("warning_count") or 0),
                completed_template_count=int(raw_item.get("completed_template_count") or 0),
                failed_template_count=int(raw_item.get("failed_template_count") or 0),
                run_id=_normalized_text(raw_item.get("run_id")),
                run_dir=_normalized_text(raw_item.get("run_dir")),
            )
        )
    return items


def _assign_ranks(items: list[BenchmarkLeaderboardItem]) -> tuple[BenchmarkLeaderboardItem, ...]:
    ordered = sorted(items, key=_leaderboard_sort_key)
    ranked: list[BenchmarkLeaderboardItem] = []
    for index, item in enumerate(ordered, start=1):
        ranked.append(
            BenchmarkLeaderboardItem(
                rank=index,
                batch_id=item.batch_id,
                batch_dir=item.batch_dir,
                workload_id=item.workload_id,
                dataset_id=item.dataset_id,
                top_strategy_id=item.top_strategy_id,
                top_final_net_value=item.top_final_net_value,
                warning_count=item.warning_count,
                completed_template_count=item.completed_template_count,
                failed_template_count=item.failed_template_count,
                run_id=item.run_id,
                run_dir=item.run_dir,
            )
        )
    return tuple(ranked)


def _build_summary_markdown(report: BenchmarkLeaderboardReport) -> str:
    lines = [
        "# Engine V3 Local Benchmark Leaderboard",
        "",
        f"- batch_root: `{report.batch_root}`",
        f"- batch_count: {report.batch_count}",
        f"- total_completed_workloads: {report.total_completed_workloads}",
        f"- total_failed_workloads: {report.total_failed_workloads}",
        f"- leaderboard_count: {report.leaderboard_count}",
        "",
        "## Batch Summaries",
        "",
        "| Batch | Completed | Failed | Best Workload | Best Net Value | Avg Net Value |",
        "| --- | ---: | ---: | --- | ---: | ---: |",
    ]
    if report.batch_summaries:
        for item in report.batch_summaries:
            best_workload = "-" if item.best_workload_id is None else f"`{item.best_workload_id}`"
            best_value = "-" if item.best_final_net_value is None else f"{item.best_final_net_value:.6f}"
            avg_value = "-" if item.average_top_final_net_value is None else f"{item.average_top_final_net_value:.6f}"
            lines.append(
                f"| `{item.batch_id}` | {item.completed_count} | {item.failed_count} | {best_workload} | {best_value} | {avg_value} |"
            )
    else:
        lines.append("| - | - | - | - | - | - |")

    lines.extend(
        [
            "",
            f"## Workload Leaderboard (Top {report.summary_top_n})",
            "",
            "| Rank | Batch | Workload | Dataset | Strategy | Final Net Value | Warnings |",
            "| ---: | --- | --- | --- | --- | ---: | ---: |",
        ]
    )
    preview = report.leaderboard[: report.summary_top_n]
    if preview:
        for item in preview:
            dataset = "-" if item.dataset_id is None else f"`{item.dataset_id}`"
            strategy = "-" if item.top_strategy_id is None else f"`{item.top_strategy_id}`"
            value = "-" if item.top_final_net_value is None else f"{item.top_final_net_value:.6f}"
            lines.append(
                f"| {item.rank} | `{item.batch_id}` | `{item.workload_id}` | {dataset} | {strategy} | {value} | {item.warning_count} |"
            )
    else:
        lines.append("| - | - | - | - | - | - | - |")
    return "\n".join(lines) + "\n"


def build_local_benchmark_leaderboard(
    batch_root: Path | str,
    output_dir: Path | str,
    *,
    top_n: int = 10,
) -> BenchmarkLeaderboardReport:
    resolved_top_n = int(top_n)
    if resolved_top_n <= 0:
        raise ValueError("top_n must be positive")

    batch_index_paths = _resolve_batch_index_paths(batch_root)
    payloads = [_load_batch_payload(path) for path in batch_index_paths]
    batch_summaries = tuple(
        sorted(
            (_build_batch_summary(payload) for payload in payloads),
            key=lambda item: item.batch_id.casefold(),
        )
    )
    leaderboard = _assign_ranks(
        [item for payload in payloads for item in _build_leaderboard_items(payload)]
    )

    resolved_output_dir = Path(output_dir).resolve()
    resolved_output_dir.mkdir(parents=True, exist_ok=True)
    artifact_paths = BenchmarkLeaderboardArtifactPaths(
        benchmark_leaderboard_json=str((resolved_output_dir / "benchmark_leaderboard.json").resolve()),
        leaderboard_json=str((resolved_output_dir / "leaderboard.json").resolve()),
        summary_md=str((resolved_output_dir / "summary.md").resolve()),
    )
    report = BenchmarkLeaderboardReport(
        batch_root=str(Path(batch_root).resolve()),
        output_dir=str(resolved_output_dir),
        batch_count=len(batch_summaries),
        leaderboard_count=len(leaderboard),
        total_completed_workloads=sum(item.completed_count for item in batch_summaries),
        total_failed_workloads=sum(item.failed_count for item in batch_summaries),
        summary_top_n=resolved_top_n,
        batch_summaries=batch_summaries,
        leaderboard=leaderboard,
        artifact_paths=artifact_paths,
    )
    Path(artifact_paths.benchmark_leaderboard_json).write_text(
        json.dumps(report.as_dict(), ensure_ascii=True, indent=2),
        encoding="utf-8",
    )
    Path(artifact_paths.leaderboard_json).write_text(
        json.dumps([item.as_dict() for item in report.leaderboard], ensure_ascii=True, indent=2),
        encoding="utf-8",
    )
    Path(artifact_paths.summary_md).write_text(
        _build_summary_markdown(report),
        encoding="utf-8",
    )
    return report
