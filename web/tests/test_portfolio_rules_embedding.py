"""Only the fixed teaching document may be embedded by the Web frontend."""

import pytest
from flask import Flask, Response

from web import server
from web.request_security import apply_security_response_headers


def _policy_directives(response):
    return {
        directive.split(" ", 1)[0]: directive.split(" ", 1)[1]
        for directive in response.headers["Content-Security-Policy"].split("; ")
    }


def _assert_embedding_policy(response, *, allowed=False):
    policy = _policy_directives(response)
    assert response.headers["X-Frame-Options"] == ("SAMEORIGIN" if allowed else "DENY")
    assert policy["frame-ancestors"] == ("'self'" if allowed else "'none'")
    assert policy["script-src"] == "'self'"
    assert policy["object-src"] == "'none'"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "no-referrer"


def test_only_portfolio_rules_document_allows_same_origin_embedding(tmp_path, monkeypatch):
    paths = (
        "portfolio-rules/index.html",
        "portfolio-rules/index.htm",
        "portfolio-rules/extra/index.html",
        "portfolio-rules-copy/index.html",
        "other/index.html",
    )
    for filename in paths:
        document = tmp_path / filename
        document.parent.mkdir(parents=True, exist_ok=True)
        document.write_text("<!doctype html><title>持仓规则</title>", encoding="utf-8")
    monkeypatch.setattr(server, "_frontend_dist_root", tmp_path)
    monkeypatch.setattr(
        server, "_resolve_vue_entry", lambda: {"mode": "prod", "css_urls": [], "js_url": "/__frontend/main.js"}
    )

    with server.app.test_client() as client:
        for filename in paths:
            response = client.get(f"/__frontend/{filename}")
            assert response.status_code == 200
            assert response.mimetype == "text/html"
            _assert_embedding_policy(response, allowed=filename == paths[0])

        response = client.get("/codex")
        assert response.status_code == 200
        _assert_embedding_policy(response)


def test_missing_portfolio_rules_document_keeps_frame_denial(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "_frontend_dist_root", tmp_path)

    with server.app.test_client() as client:
        response = client.get("/__frontend/portfolio-rules/index.html")

    assert response.status_code == 404
    _assert_embedding_policy(response)


def test_portfolio_rules_revalidation_preserves_embedding_policy(tmp_path, monkeypatch):
    for directory in ("portfolio-rules", "other"):
        document = tmp_path / directory / "index.html"
        document.parent.mkdir()
        document.write_text("<!doctype html><title>持仓规则</title>", encoding="utf-8")
    monkeypatch.setattr(server, "_frontend_dist_root", tmp_path)

    with server.app.test_client() as client:
        for directory in ("portfolio-rules", "other"):
            url = f"/__frontend/{directory}/index.html"
            first = client.get(url)
            assert first.status_code == 200
            revalidated = client.get(url, headers={"If-None-Match": first.headers["ETag"]})
            assert revalidated.status_code == 304
            _assert_embedding_policy(revalidated, allowed=directory == "portfolio-rules")


@pytest.mark.parametrize(
    ("status", "mimetype", "endpoint"),
    (
        (302, "text/html", "pages.frontend_asset"),
        (404, "text/html", "pages.frontend_asset"),
        (500, "text/html", "pages.frontend_asset"),
        (200, "text/plain", "pages.frontend_asset"),
        (304, "text/plain", "pages.frontend_asset"),
        (200, "text/html", "codex_api.status"),
        (304, "text/html", "codex_api.status"),
    ),
)
def test_other_response_types_and_endpoints_keep_frame_denial(status, mimetype, endpoint):
    app = Flask(__name__)
    app.add_url_rule(
        "/__frontend/<path:filename>",
        endpoint=endpoint,
        view_func=lambda filename: Response("teaching document", status=status, mimetype=mimetype),
    )
    app.after_request(apply_security_response_headers)

    with app.test_client() as client:
        response = client.get("/__frontend/portfolio-rules/index.html")

    assert response.status_code == status
    _assert_embedding_policy(response)
