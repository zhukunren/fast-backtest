"""HTTP response compression for browser-readable static and JSON payloads."""
from __future__ import annotations

import gzip

from flask import Request, Response


_MIN_COMPRESS_BYTES = 1024
_COMPRESSIBLE_MIME_TYPES = frozenset({
    "application/javascript",
    "application/json",
    "application/manifest+json",
    "application/xml",
    "image/svg+xml",
    "text/css",
    "text/html",
    "text/javascript",
    "text/plain",
    "text/xml",
})


def compress_response(response: Response, *, request: Request) -> Response:
    """Gzip compress eligible responses when the client explicitly accepts it."""
    if (
        response.direct_passthrough
        or response.status_code in {204, 304}
        or response.headers.get("Content-Encoding")
        or response.mimetype not in _COMPRESSIBLE_MIME_TYPES
        or request.accept_encodings.best_match(["gzip"]) != "gzip"
    ):
        return response

    payload = response.get_data()
    if len(payload) < _MIN_COMPRESS_BYTES:
        return response
    compressed = gzip.compress(payload, compresslevel=6, mtime=0)
    if len(compressed) >= len(payload):
        return response

    response.set_data(compressed)
    response.headers["Content-Encoding"] = "gzip"
    response.headers["Content-Length"] = str(len(compressed))
    response.headers.add("Vary", "Accept-Encoding")
    return response


__all__ = ["compress_response"]
