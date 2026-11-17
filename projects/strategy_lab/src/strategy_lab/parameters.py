"""Typed finite parameter spaces shared by the existing authoring protocols."""

from __future__ import annotations

import copy
import math
from collections.abc import Mapping

from .identity import canonical, digest


def permuted(index: int, size: int, seed: str) -> int:
    if size <= 1:
        return 0
    key = int(digest(seed), 16)
    multiplier = key % size or 1
    while math.gcd(multiplier, size) != 1:
        multiplier = (multiplier + 1) % size or 1
    return (multiplier * index + (key // size) % size) % size


def decode(index: int, names: tuple[str, ...], grid: Mapping) -> dict:
    output = {}
    for name in reversed(names):
        index, choice = divmod(index, len(grid[name]))
        output[name] = grid[name][choice]
    return output


def normalize_grid(metadata, grid):
    from strategies.api import resolve_declared_parameters

    defaults = dict(resolve_declared_parameters(metadata))
    if not isinstance(grid, dict) or set(grid) - set(defaults):
        raise ValueError("parameter_grid must use declared parameters")
    result = {}
    for name in sorted(grid, key=str.casefold):
        choices = grid[name]
        if not isinstance(name, str) or not name.isidentifier() or not isinstance(choices, list) or not choices:
            raise ValueError("parameter domains need identifier keys and nonempty lists")
        normalized = []
        for choice in choices:
            if type(choice) not in {bool, int, float, str}:
                raise ValueError(f"{name}: parameter values must be finite scalars")
            canonical(choice)
            values = resolve_declared_parameters({**metadata, "runtime_parameters": {**defaults, name: choice}})
            normalized.append(values[name])
        if len({canonical(value) for value in normalized}) != len(normalized):
            raise ValueError(
                f"{name}: duplicate choices after declared-type normalization (duplicate normalized parameters)"
            )
        result[name] = normalized
    return result


def active_variants(grid, defaults, names, *, key):
    names = tuple(sorted(names, key=str.casefold))
    if len(set(names)) != len(names) or set(names) - set(defaults):
        raise ValueError("active parameters must be unique declared parameter names")
    domains = {name: grid.get(name, [defaults[name]]) for name in names}
    capacity = math.prod(len(domains[name]) for name in names)
    for index in range(capacity):
        yield copy.deepcopy(decode(permuted(index, capacity, key), names, domains))
