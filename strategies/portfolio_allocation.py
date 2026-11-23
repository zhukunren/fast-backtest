"""Pure, deterministic portfolio formulas shared by declarative and custom authors."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from .advanced import PortfolioConstructionSpec
from .target_weights import ResolvedPortfolioPolicy, finite_weight

if TYPE_CHECKING:
    from .portfolio import TargetWeightContext


def allocate_target_weights(
    candidates: pd.DataFrame,
    *,
    policy: ResolvedPortfolioPolicy,
    method: str = "equal_weight",
    target_exposure: float = 1.0,
    eligibility_col: str = "eligible",
    score_col: str = "score",
    volatility_col: str = "volatility",
) -> Mapping[str, float]:
    exposure = min(finite_weight(target_exposure, name="target_exposure"), policy.max_gross_exposure)
    if target_exposure > 1:
        raise ValueError("target_exposure must not exceed one")
    if not isinstance(candidates, pd.DataFrame) or not candidates.columns.is_unique:
        raise ValueError("allocation requires a DataFrame with unique columns")
    if "stock_code" not in candidates or eligibility_col not in candidates:
        raise ValueError("allocation requires stock_code and the declared eligibility column")
    eligible = candidates[eligibility_col]
    if not pd.api.types.is_bool_dtype(eligible.dtype) or eligible.isna().any():
        raise ValueError("eligibility must be non-null boolean")
    selected_codes = candidates.loc[eligible, "stock_code"]
    if not selected_codes.map(lambda value: isinstance(value, str)).all():
        raise ValueError("allocation stock codes must be strings")
    codes = selected_codes.str.strip().str.upper()
    if codes.duplicated().any() or codes.eq("").any():
        raise ValueError("allocation contains duplicate or empty stock codes")
    if method == "equal_weight":
        scores = np.ones(len(codes), dtype=float)
    elif method in {"score_weight", "inverse_volatility"}:
        col = score_col if method == "score_weight" else volatility_col
        if col not in candidates:
            raise ValueError(f"allocation input column missing: {col}")
        scores = np.array([finite_weight(value, name=col) for value in candidates.loc[eligible, col]], dtype=float)
        if method == "inverse_volatility":
            if np.any(scores <= 0):
                raise ValueError("volatility must be positive")
            # A common scale preserves relative weights without overflow for tiny volatility.
            scores = scores.min() / scores if len(scores) else scores
    else:
        raise ValueError(f"unsupported allocation method: {method}")
    ranked = sorted(zip(codes, scores), key=lambda item: (-float(item[1]), item[0].casefold()))
    if policy.max_positions:
        ranked = ranked[: policy.max_positions]
    if not ranked or ranked[0][1] <= 0 or exposure <= 0:
        return {}
    scale = float(ranked[0][1])
    total = math.fsum(float(score) / scale for _, score in ranked)
    return {
        code: min(exposure * (float(score) / scale) / total, policy.max_single_weight)
        for code, score in sorted(ranked, key=lambda item: item[0].casefold())
        if score > 0
    }


def resolve_target_weight_provider(
    strategy: object, construction: PortfolioConstructionSpec
) -> Callable[[TargetWeightContext], Mapping[str, float] | None]:
    if construction.mode != "target_weight":
        raise ValueError("dynamic provider requires portfolio_construction.mode=target_weight")
    custom = getattr(strategy, "build_target_weights", None)
    if construction.allocation_method == "custom":
        if not callable(custom):
            raise ValueError("custom allocation requires callable build_target_weights")
        return custom
    if callable(custom):
        raise ValueError("built-in allocation_method conflicts with build_target_weights")

    def allocate(context: TargetWeightContext) -> Mapping[str, float]:
        if context.policy is None:
            raise ValueError("target allocation requires a resolved portfolio policy")
        candidates = context.market_slice
        eligibility = construction.eligibility_col
        if "new_buy_eligible" in candidates and eligibility in candidates:
            if not pd.api.types.is_bool_dtype(candidates[eligibility].dtype) or candidates[eligibility].isna().any():
                raise ValueError("eligibility must be non-null boolean")
            candidates[eligibility] = candidates[eligibility] & candidates["new_buy_eligible"]
        return allocate_target_weights(
            candidates,
            policy=context.policy,
            method=construction.allocation_method,
            target_exposure=construction.target_exposure,
            eligibility_col=construction.eligibility_col,
            score_col=construction.score_col,
            volatility_col=construction.volatility_col,
        )

    return allocate
