from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ApiError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    detail: Any | None = None


class ApiEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    data: Any | None = None
    error: ApiError | None = None
    meta: dict[str, Any] = Field(default_factory=dict)


def api_success_payload(data: Any, *, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    return ApiEnvelope(ok=True, data=data, error=None, meta=meta or {}).model_dump(mode="json")


def api_error_payload(
    code: str,
    message: str,
    *,
    detail: Any | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return ApiEnvelope(
        ok=False,
        data=None,
        error=ApiError(code=code, message=message, detail=detail),
        meta=meta or {},
    ).model_dump(mode="json")
