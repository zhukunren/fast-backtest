"""Bounded, ordered native compilation workers; never execute feature/account data."""

from __future__ import annotations

import hashlib
import json
import multiprocessing
import os
from collections import deque
from concurrent.futures import ProcessPoolExecutor

from .engine import runtime_identity
from .identity import canonical
from .native_module import NativeModuleProgram, SelectionRejected

_PROGRAM = None


def _initialize(source, source_hash, expected_runtime):
    global _PROGRAM
    for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS"):
        os.environ[name] = "1"
    # Numeric thread limits are explicitly installed before source import.
    # runtime_identity binds semantic numeric settings, not these worker limits.
    if runtime_identity() != expected_runtime:
        raise ValueError("native compilation worker runtime differs from frozen parent")
    _PROGRAM = NativeModuleProgram(source)
    if _PROGRAM.source_sha256 != source_hash:
        raise ValueError("native compilation worker source differs from frozen parent")


def compile_proposal(program, cursor, seed):
    selection = program.selection(cursor, seed)
    rejected = []
    candidate = None
    for parameter_index, parameters in enumerate(program.parameter_options(selection, seed)):
        try:
            candidate = program.compile(selection, parameters)
            candidate.pop("descriptor")
            break
        except SelectionRejected as error:
            rejected.append((parameter_index, str(error)))
    return cursor, candidate, rejected


def _compile_batch(request):
    start, stop, seed = request
    return [compile_proposal(_PROGRAM, cursor, seed) for cursor in range(start, stop)]


def audit_candidate(program, row):
    candidate = program.compile(json.loads(row[3]), json.loads(row[4]))
    return (
        candidate["candidate_id"],
        candidate["assembly_id"],
        candidate["contract_hash"],
        candidate["plan_hash"],
        hashlib.sha256(canonical(candidate["structure"]).encode("utf-8")).hexdigest(),
        hashlib.sha256(canonical(candidate["description"]).encode("utf-8")).hexdigest(),
    )


def _audit_batch(rows):
    return [audit_candidate(_PROGRAM, row) for row in rows]


class NativeCompilationPool:
    def __init__(self, program, runtime, workers=1, batch_size=100):
        if type(workers) is not int or workers < 1 or workers > 64:
            raise ValueError("native compilation workers must be between 1 and 64")
        self.program, self.workers, self.batch_size = program, workers, batch_size
        self.executor = None
        if workers > 1:
            self.executor = ProcessPoolExecutor(
                max_workers=workers,
                mp_context=multiprocessing.get_context("spawn"),
                initializer=_initialize,
                initargs=(str(program.path), program.source_sha256, runtime),
            )

    def __enter__(self):
        return self

    def __exit__(self, exc_type, error, traceback):
        if self.executor is not None:
            self.executor.shutdown(wait=True, cancel_futures=True)

    def proposals(self, start, stop, seed):
        if self.executor is None:
            for cursor in range(start, stop):
                yield compile_proposal(self.program, cursor, seed)
            return
        requests = (
            (position, min(position + self.batch_size, stop), seed) for position in range(start, stop, self.batch_size)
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
                yield from pending.popleft().result()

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
