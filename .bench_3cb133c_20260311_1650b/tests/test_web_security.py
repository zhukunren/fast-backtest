from ai.web_server import app, _client_ip


def test_client_ip_does_not_trust_xff_by_default():
    with app.test_request_context(
        "/login",
        headers={"X-Forwarded-For": "1.2.3.4, 10.0.0.1"},
        environ_base={"REMOTE_ADDR": "9.9.9.9"},
    ):
        assert _client_ip() == "9.9.9.9"


def test_logout_requires_post_method():
    client = app.test_client()
    response = client.get("/logout")
    assert response.status_code in {404, 405}


def test_logout_requires_valid_csrf_token():
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["user_id"] = "alice"
        sess["csrf_token"] = "token-123"

    bad = client.post(
        "/logout",
        data={"csrf_token": "wrong-token"},
        headers={"Origin": "http://localhost"},
    )
    assert bad.status_code == 403

    ok = client.post(
        "/logout",
        data={"csrf_token": "token-123"},
        headers={"Origin": "http://localhost"},
    )
    assert ok.status_code in {302, 303}


def test_api_state_change_requires_origin_or_referer():
    client = app.test_client()
    forbidden = client.post("/api/generate", json={"strategy_request": "x"})
    assert forbidden.status_code == 403

    allowed_origin = client.post(
        "/api/generate",
        json={"strategy_request": "x"},
        headers={"Origin": "http://localhost"},
    )
    assert allowed_origin.status_code == 401
