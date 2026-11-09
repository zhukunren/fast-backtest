"""Server-owned identities for Codex tasks, separate from process leases."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from flask import g, jsonify, request

from web.request_security import _validate_browser_origin, authorize_sensitive_request

_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}\Z")
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
MAX_IDENTITY_FILE_BYTES = 64 * 1024


@dataclass(frozen=True, slots=True)
class CodexPrincipal:
    user_id: str
    operator: bool = False

    def __post_init__(self) -> None:
        if not _ID.fullmatch(self.user_id):
            raise ValueError("invalid Codex user identity")


OPERATOR = CodexPrincipal("operator", operator=True)


def _user_for_token(token: str) -> CodexPrincipal | None:
    configured = os.environ.get("WEB_CODEX_USERS_FILE", "").strip()
    if not configured:
        return None
    file = Path(configured)
    if not file.is_absolute():
        raise ValueError("Codex identity file must be absolute")
    with file.open("rb") as handle:
        encoded = handle.read(MAX_IDENTITY_FILE_BYTES + 1)
    if len(encoded) > MAX_IDENTITY_FILE_BYTES:
        raise ValueError("Codex identity file exceeds size limit")
    payload = json.loads(encoded)
    if (
        not isinstance(payload, dict)
        or set(payload) != {"version", "users"}
        or type(payload["version"]) is not int
        or payload["version"] != 1
    ):
        raise ValueError("invalid Codex identity configuration")
    users = payload["users"]
    if not isinstance(users, list) or not 1 <= len(users) <= 256:
        raise ValueError("invalid Codex user inventory")
    supplied = hashlib.sha256(token.encode("utf-8")).hexdigest()
    found = None
    identities: set[str] = set()
    digests: set[str] = set()
    for entry in users:
        if not isinstance(entry, dict) or set(entry) != {"id", "token_sha256"}:
            raise ValueError("invalid Codex user record")
        identity, digest = entry["id"], entry["token_sha256"]
        if not isinstance(identity, str) or not _ID.fullmatch(identity) or identity.casefold() == OPERATOR.user_id:
            raise ValueError("invalid Codex user identity")
        if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
            raise ValueError("invalid Codex token digest")
        if identity.casefold() in identities or digest in digests:
            raise ValueError("duplicate Codex user identity or token")
        identities.add(identity.casefold())
        digests.add(digest)
        if hmac.compare_digest(supplied, digest):
            found = CodexPrincipal(identity)
    return found


def authorize_codex_request():
    if request.method == "OPTIONS":
        return None
    origin_error = _validate_browser_origin()
    if origin_error is not None:
        return origin_error
    authorization = request.headers.get("Authorization", "")
    if not authorization:
        if os.environ.get("WEB_CODEX_USERS_FILE") and not os.environ.get("WEB_ADMIN_TOKEN"):
            # A loopback reverse proxy must not turn a researcher who omits a
            # bearer credential into the implicit local operator.
            return jsonify({"error": "codex_auth_required"}), 401
        error = authorize_sensitive_request()
        if error is None:
            g.codex_principal = OPERATOR
        return error
    scheme, separator, token = authorization.partition(" ")
    if scheme.casefold() != "bearer" or not separator or not 32 <= len(token) <= 256 or not token.isascii():
        return jsonify({"error": "codex_auth_required"}), 401
    access_token = os.environ.get("WEB_ACCESS_TOKEN", "")
    if access_token and hmac.compare_digest(access_token, token):
        g.codex_principal = OPERATOR
        return None
    operator_token = os.environ.get("WEB_ADMIN_TOKEN", "")
    if operator_token and hmac.compare_digest(operator_token, token):
        g.codex_principal = OPERATOR
        return None
    try:
        principal = _user_for_token(token)
    except (OSError, ValueError, TypeError):
        return jsonify({"error": "codex_identity_unavailable"}), 503
    if principal is None:
        return jsonify({"error": "codex_auth_required"}), 401
    g.codex_principal = principal
    return None


def current_principal() -> CodexPrincipal:
    principal = getattr(g, "codex_principal", None)
    if not isinstance(principal, CodexPrincipal):
        raise RuntimeError("Codex request has no authenticated principal")
    return principal
