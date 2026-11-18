"""Bounded, ordered native compilation workers; never execute feature/account data."""

from __future__ import annotations

import multiprocessing
import os
import tempfile
import time
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from . import runtime_guard
from .native_buffer import ProposalBuffer, SpoolRows
from .native_module import NativeModuleProgram, SelectionRejected, audit_candidate

_PROGRAM = None
_SPOOL_DIRECTORY = None


def _initialize(source, source_hash, expected_runtime, protocol, spool_directory):
    global _PROGRAM, _SPOOL_DIRECTORY
    _SPOOL_DIRECTORY = spool_directory
    for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS"):
        os.environ[name] = "1"
    # Numeric thread limits are explicitly installed before source import.
    # runtime_identity binds semantic numeric settings, not these worker limits.
    if runtime_guard.runtime_identity() != expected_runtime:
        raise ValueError("native compilation worker runtime differs from frozen parent")
    _PROGRAM = NativeModuleProgram(source, protocol=protocol)
    if _PROGRAM.source_sha256 != source_hash:
        raise ValueError("native compilation worker source differs from frozen parent")


def compile_proposal(program, cursor, seed, variants=1, *, spool_root=None):
    started = time.perf_counter()
    selection = program.selection(cursor, seed)
    buffer = ProposalBuffer(spool_root)
    assembly_id = None
    try:
        for parameter_index, parameters in enumerate(program.parameter_options(selection, seed)):
            try:
                candidate = program.compile(selection, parameters)
                candidate.pop("descriptor")
                if assembly_id is not None and candidate["assembly_id"] != assembly_id:
                    raise ValueError(
                        "parameter variants changed the assembly structure; use explicit selection choices"
                    )
                if buffer.add_candidate(candidate):
                    assembly_id = candidate["assembly_id"]
                if buffer.counts["candidates"] == variants:
                    break
            except SelectionRejected as error:
                buffer.add_rejection((parameter_index, str(error)))
        candidates, rejected = buffer.finish()
    finally:
        buffer.close()
    return cursor, candidates, rejected, time.perf_counter() - started


def _compile_batch(request):
    start, stop, seed, variants = request
    return [
        compile_proposal(_PROGRAM, cursor, seed, variants, spool_root=_SPOOL_DIRECTORY) for cursor in range(start, stop)
    ]


def _audit_batch(rows):
    return [audit_candidate(_PROGRAM, row) for row in rows]


class NativeCompilationPool:
    def __init__(self, program, runtime, workers=1, batch_size=100, *, scratch_parent=None):
        if type(workers) is not int or workers < 1 or workers > 64:
            raise ValueError("native compilation workers must be between 1 and 64")
        self.program, self.workers = program, workers
        self.batch_size = min(batch_size, max(1, 64 // min(program.parameter_capacity, 64)))
        self._scratch = tempfile.TemporaryDirectory(prefix="native-compile-", dir=scratch_parent)
        self.spool_peak_bytes = 0
        self.executor = None
        if workers > 1:
            self.executor = ProcessPoolExecutor(
                max_workers=workers,
                mp_context=multiprocessing.get_context("spawn"),
                initializer=_initialize,
                initargs=(str(program.path), program.source_sha256, runtime, program.protocol, self._scratch.name),
            )

    def __enter__(self):
        return self

    def __exit__(self, exc_type, error, traceback):
        try:
            if self.executor is not None:
                self.executor.shutdown(wait=True, cancel_futures=True)
        finally:
            self._scratch.cleanup()

    def _validated(self, result):
        for rows in result[1:3]:
            if isinstance(rows, SpoolRows):
                rows.validate(self._scratch.name)
        amount = 0
        for path in sorted(Path(self._scratch.name).iterdir(), key=lambda p: p.name.casefold()):
            try:
                amount += path.stat().st_size
            except FileNotFoundError:
                pass
        self.spool_peak_bytes = max(self.spool_peak_bytes, amount)
        return result

    def _release(self, result):
        root = Path(self._scratch.name).resolve()
        paths = {Path(rows.path).resolve() for rows in result[1:3] if isinstance(rows, SpoolRows)}
        for path in paths:
            if path.parent != root:
                raise ValueError("refuse to remove compiler spool outside its owner")
            path.unlink(missing_ok=True)

    def proposals(self, start, stop, seed, variants=1):
        if self.executor is None:
            for cursor in range(start, stop):
                result = self._validated(
                    compile_proposal(self.program, cursor, seed, variants, spool_root=self._scratch.name)
                )
                try:
                    yield result
                finally:
                    self._release(result)
            return
        requests = (
            (position, min(position + self.batch_size, stop), seed, variants)
            for position in range(start, stop, self.batch_size)
        )
        pending = deque()
        exhausted = False
        while pending or not exhausted:
            while not exhausted and len(pending) < self.workers * 2:
                request = next(requests, None)
                if request is None:
                    exhausted = True
                    break
                pending.append(self.executor.submit(_compile_batch, request))
            if pending:
                # Consume in submission order, independently of process finish order.
                for result in pending.popleft().result():
                    try:
                        yield self._validated(result)
                    finally:
                        self._release(result)

    def audit_rows(self, rows):
        if self.executor is None:
            for row in rows:
                yield row, audit_candidate(self.program, row)
            return
        pending = deque()
        iterator = iter(rows)
        exhausted = False
        while pending or not exhausted:
            while not exhausted and len(pending) < self.workers * 2:
                batch = []
                for _ in range(self.batch_size):
                    row = next(iterator, None)
                    if row is None:
                        exhausted = True
                        break
                    batch.append(row)
                if batch:
                    pending.append((batch, self.executor.submit(_audit_batch, [row[:8] for row in batch])))
            if pending:
                batch, future = pending.popleft()
                yield from zip(batch, future.result(), strict=True)
