from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import sys
import time
from pathlib import Path
from urllib.parse import quote

import requests

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.local_artifact_paths import model_cache_dir


MODEL_REPOSITORY = "Qwen/Qwen2.5-Coder-1.5B-Instruct"
MODEL_REVISION = "2e1fd397ee46e1388853d2af2c993145b0f1098a"
DEFAULT_OUTPUT_DIR = model_cache_dir(
    "Qwen2.5-Coder-1.5B-Instruct",
    MODEL_REVISION,
)
MODEL_FILES = (
    ".gitattributes",
    "LICENSE",
    "README.md",
    "config.json",
    "generation_config.json",
    "merges.txt",
    "model.safetensors",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.json",
)
EXPECTED_WEIGHT_BYTES = 3_087_467_144
EXPECTED_WEIGHT_SHA256 = "c1b9b30e907950516ba3c646bdf570d8084c25a6410a0cdca80cf04b11bc13a8"
EXPECTED_HF_OBJECT_ID = "b6cf5fd6630a3eb466d3643e8e224d9a73f739047eeb4c9960800e530dfcbb3e"
DEFAULT_WEIGHT_URL = (
    "https://www.modelscope.cn/models/Qwen/Qwen2.5-Coder-1.5B-Instruct/"
    "resolve/master/model.safetensors"
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download_file(
    *,
    endpoint: str,
    repository: str,
    revision: str,
    filename: str,
    target: Path,
    timeout_sec: int,
) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".partial")
    offset = partial.stat().st_size if partial.exists() else 0
    headers = {"Range": f"bytes={offset}-"} if offset else {}
    url = (
        f"{endpoint.rstrip('/')}/{repository}/resolve/{revision}/"
        f"{quote(filename, safe='/')}"
    )
    with requests.get(
        url,
        headers=headers,
        stream=True,
        allow_redirects=True,
        timeout=(20, timeout_sec),
    ) as response:
        response.raise_for_status()
        append = bool(offset and response.status_code == 206)
        if offset and not append:
            offset = 0
        mode = "ab" if append else "wb"
        written = offset
        next_report = written + 256 * 1024 * 1024
        started = time.perf_counter()
        with partial.open(mode) as handle:
            for chunk in response.iter_content(chunk_size=8 * 1024 * 1024):
                if not chunk:
                    continue
                handle.write(chunk)
                written += len(chunk)
                if written >= next_report:
                    elapsed = max(time.perf_counter() - started, 1e-9)
                    print(
                        f"[DOWNLOAD] {filename}: {written / 1024**3:.2f} GiB "
                        f"({(written - offset) / 1024**2 / elapsed:.1f} MiB/s)",
                        flush=True,
                    )
                    next_report += 256 * 1024 * 1024
    partial.replace(target)


def _download_weight_parallel(
    *,
    url: str,
    target: Path,
    total_bytes: int,
    timeout_sec: int,
    workers: int,
    chunk_bytes: int = 64 * 1024 * 1024,
) -> None:
    parts_dir = target.parent / f".{target.name}.parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    ranges = [
        (index, start, min(total_bytes - 1, start + chunk_bytes - 1))
        for index, start in enumerate(range(0, total_bytes, chunk_bytes))
    ]

    def fetch(item: tuple[int, int, int]) -> tuple[int, int]:
        index, start, end = item
        expected = end - start + 1
        part = parts_dir / f"{index:05d}.part"
        if part.exists() and part.stat().st_size == expected:
            return index, expected
        temp = part.with_suffix(".partial")
        with requests.get(
            url,
            headers={"Range": f"bytes={start}-{end}"},
            stream=True,
            timeout=(20, timeout_sec),
        ) as response:
            response.raise_for_status()
            if response.status_code != 206:
                raise RuntimeError(
                    f"weight endpoint ignored byte range {start}-{end}: "
                    f"HTTP {response.status_code}"
                )
            written = 0
            with temp.open("wb") as handle:
                for chunk in response.iter_content(chunk_size=8 * 1024 * 1024):
                    if chunk:
                        handle.write(chunk)
                        written += len(chunk)
            if written != expected:
                raise RuntimeError(
                    f"incomplete weight part {index}: {written} != {expected}"
                )
        temp.replace(part)
        return index, expected

    completed_bytes = 0
    started = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(fetch, item) for item in ranges]
        for future in concurrent.futures.as_completed(futures):
            index, size = future.result()
            completed_bytes += size
            elapsed = max(time.perf_counter() - started, 1e-9)
            print(
                f"[PART] {index + 1}/{len(ranges)}; "
                f"{completed_bytes / 1024**3:.2f}/{total_bytes / 1024**3:.2f} GiB; "
                f"{completed_bytes / 1024**2 / elapsed:.1f} MiB/s",
                flush=True,
            )
    partial = target.with_suffix(target.suffix + ".partial")
    with partial.open("wb") as output:
        for index, start, end in ranges:
            part = parts_dir / f"{index:05d}.part"
            expected = end - start + 1
            if not part.is_file() or part.stat().st_size != expected:
                raise RuntimeError(f"missing verified weight part: {part}")
            with part.open("rb") as handle:
                for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
                    output.write(chunk)
    if partial.stat().st_size != total_bytes:
        raise RuntimeError(
            f"joined model weight size mismatch: {partial.stat().st_size} != {total_bytes}"
        )
    partial.replace(target)
    for part in sorted(parts_dir.iterdir(), key=lambda path: path.name.casefold()):
        if part.is_file():
            part.unlink()
    parts_dir.rmdir()


def download_model(
    *,
    output_dir: Path,
    endpoint: str,
    timeout_sec: int,
    weight_url: str = DEFAULT_WEIGHT_URL,
    workers: int = 6,
) -> dict[str, object]:
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, object]] = []
    for filename in MODEL_FILES:
        target = output_dir / filename
        if filename == "model.safetensors" and target.exists():
            size_ok = target.stat().st_size == EXPECTED_WEIGHT_BYTES
            digest_ok = size_ok and sha256_file(target) == EXPECTED_WEIGHT_SHA256
            if digest_ok:
                print(f"[CACHED] {filename}")
            else:
                target.unlink()
        if not target.exists():
            print(f"[FETCH] {filename}", flush=True)
            if filename == "model.safetensors":
                _download_weight_parallel(
                    url=weight_url,
                    target=target,
                    total_bytes=EXPECTED_WEIGHT_BYTES,
                    timeout_sec=timeout_sec,
                    workers=workers,
                )
            else:
                _download_file(
                    endpoint=endpoint,
                    repository=MODEL_REPOSITORY,
                    revision=MODEL_REVISION,
                    filename=filename,
                    target=target,
                    timeout_sec=timeout_sec,
                )
        digest = sha256_file(target)
        size = target.stat().st_size
        if filename == "model.safetensors":
            if size != EXPECTED_WEIGHT_BYTES:
                raise RuntimeError(
                    f"unexpected model weight size: {size} != {EXPECTED_WEIGHT_BYTES}"
                )
            if digest != EXPECTED_WEIGHT_SHA256:
                raise RuntimeError(
                    f"unexpected model weight SHA-256: {digest} != {EXPECTED_WEIGHT_SHA256}"
                )
        records.append({"path": filename, "bytes": size, "sha256": digest})
    manifest: dict[str, object] = {
        "schema_version": 1,
        "repository": MODEL_REPOSITORY,
        "revision": MODEL_REVISION,
        "hf_object_id": EXPECTED_HF_OBJECT_ID,
        "endpoint": endpoint,
        "weight_endpoint": weight_url,
        "files": records,
    }
    (output_dir / "paper_model_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=True, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Download and verify the frozen local model used by the paper agent study."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
    )
    parser.add_argument("--endpoint", default="https://hf-mirror.com")
    parser.add_argument("--weight-url", default=DEFAULT_WEIGHT_URL)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--read-timeout", type=int, default=300)
    args = parser.parse_args()
    manifest = download_model(
        output_dir=args.output_dir,
        endpoint=str(args.endpoint),
        timeout_sec=max(30, int(args.read_timeout)),
        weight_url=str(args.weight_url),
        workers=max(1, int(args.workers)),
    )
    print(json.dumps(manifest, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
