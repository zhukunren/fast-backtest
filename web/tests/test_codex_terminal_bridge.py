from __future__ import annotations

from web.server import app


def _isolate_bridge_files(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("WEB_CODEX_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("WEB_CODEX_WORKSPACE_ROOT", str(tmp_path / "workspaces"))
    monkeypatch.setenv("WEB_CODEX_WORKSPACE_MODE", "directory")


def _write_library_strategy(root, name: str) -> None:
    strategy_dir = root / name
    strategy_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n\n[backtest]\nstart_time = 20240101\nend_time = 20241231\n",
        encoding="utf-8",
    )
    (strategy_dir / "strategy.py").write_text("class Strategy:\n    pass\n", encoding="utf-8")


def test_codex_terminal_status_reports_control_plane(monkeypatch, tmp_path) -> None:
    import web.codex_bridge as codex_bridge

    _isolate_bridge_files(monkeypatch, tmp_path)
    monkeypatch.setattr(
        codex_bridge,
        "_sidecar_health",
        lambda _url: {"available": False, "error": "test_unavailable"},
    )

    with app.test_client() as client:
        response = client.get("/api/codex-terminal/status")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    assert payload["bridge"]["mode"] == "control-plane"
    assert payload["policy"]["default_sandbox"] == "workspace-write"
    assert payload["transport"]["available"] is False


def test_codex_terminal_launch_plan_uses_real_codex_argv(monkeypatch, tmp_path) -> None:
    _isolate_bridge_files(monkeypatch, tmp_path)

    with app.test_client() as client:
        response = client.post(
            "/api/codex-terminal/launch-plan",
            json={
                "prompt": "run preflight",
                "model": "gpt-5.1-codex",
                "no_alt_screen": True,
            },
        )

    assert response.status_code == 200
    payload = response.get_json()
    argv = payload["launch_plan"]["argv"]
    assert "codex" in argv[0].lower()
    assert "--cd" in argv
    assert "--sandbox" in argv
    assert "workspace-write" in argv
    assert "--ask-for-approval" in argv
    assert "on-request" in argv
    assert "--no-alt-screen" in argv
    assert "run preflight" == argv[-1]


def test_codex_terminal_launch_plan_blocks_danger_full_access_by_default(monkeypatch, tmp_path) -> None:
    _isolate_bridge_files(monkeypatch, tmp_path)

    with app.test_client() as client:
        response = client.post(
            "/api/codex-terminal/launch-plan",
            json={"sandbox": "danger-full-access"},
        )

    assert response.status_code == 400
    payload = response.get_json()
    assert payload["error"] == "launch_option_blocked"
    assert payload["detail"]["sandbox"] == "danger-full-access"


def test_codex_terminal_session_refuses_fake_terminal_without_transport(monkeypatch, tmp_path) -> None:
    import web.codex_bridge as codex_bridge

    _isolate_bridge_files(monkeypatch, tmp_path)
    monkeypatch.setattr(
        codex_bridge,
        "_sidecar_health",
        lambda _url: {"available": False, "error": "test_unavailable"},
    )

    with app.test_client() as client:
        response = client.post(
            "/api/codex-terminal/sessions",
            json={"prompt": "hello"},
        )

    assert response.status_code == 501
    payload = response.get_json()
    assert payload["error"] == "terminal_transport_unavailable"
    assert payload["detail"]["launch_plan"]["prompt"] == "hello"


def test_codex_terminal_session_records_when_sidecar_transport_is_available(monkeypatch, tmp_path) -> None:
    import web.codex_bridge as codex_bridge

    _isolate_bridge_files(monkeypatch, tmp_path)
    monkeypatch.setattr(
        codex_bridge,
        "_sidecar_health",
        lambda _url: {"available": True, "payload": '{"ok":true}'},
    )

    with app.test_client() as client:
        response = client.post(
            "/api/codex-terminal/sessions",
            json={"prompt": "hello"},
        )

    assert response.status_code == 201
    payload = response.get_json()
    assert payload["ok"] is True
    assert payload["session"]["status"] == "pending_client_attach"
    assert payload["session"]["reason"] == "spawn_delegated_to_pty_sidecar"
    assert payload["session"]["terminal_token"]
    assert payload["session"]["workspace_path"].startswith(str(tmp_path / "workspaces"))


def test_codex_terminal_session_status_updates_are_persisted(monkeypatch, tmp_path) -> None:
    import web.codex_bridge as codex_bridge

    _isolate_bridge_files(monkeypatch, tmp_path)
    monkeypatch.setattr(
        codex_bridge,
        "_sidecar_health",
        lambda _url: {"available": True, "payload": '{"ok":true}'},
    )

    with app.test_client() as client:
        create_response = client.post("/api/codex-terminal/sessions", json={"prompt": "hello"})
        session_id = create_response.get_json()["session"]["session_id"]
        running_response = client.post(f"/api/codex-terminal/sessions/{session_id}/running", json={"pid": 123})
        exit_response = client.post(f"/api/codex-terminal/sessions/{session_id}/exit", json={"exit_code": 0})
        list_response = client.get("/api/codex-terminal/sessions")

    assert running_response.status_code == 200
    assert exit_response.status_code == 200
    assert list_response.get_json()["sessions"][0]["status"] == "exited"


def test_codex_terminal_attach_token_and_transcript_tail(monkeypatch, tmp_path) -> None:
    import json
    import web.codex_bridge as codex_bridge

    _isolate_bridge_files(monkeypatch, tmp_path)
    monkeypatch.setattr(
        codex_bridge,
        "_sidecar_health",
        lambda _url: {"available": True, "payload": '{"ok":true}'},
    )

    with app.test_client() as client:
        create_response = client.post("/api/codex-terminal/sessions", json={"prompt": "hello"})
        session = create_response.get_json()["session"]
        transcript_path = tmp_path / "data" / "transcripts" / f"{session['session_id']}.jsonl"
        transcript_path.parent.mkdir(parents=True, exist_ok=True)
        transcript_path.write_text(json.dumps({"type": "output", "data": "hello"}) + "\n", encoding="utf-8")
        attach_response = client.post(f"/api/codex-terminal/sessions/{session['session_id']}/attach-token")
        transcript_response = client.get(f"/api/codex-terminal/sessions/{session['session_id']}/transcript?lines=10")

    assert attach_response.status_code == 200
    assert attach_response.get_json()["session"]["terminal_token"]
    assert transcript_response.status_code == 200
    assert transcript_response.get_json()["entries"][0]["data"] == "hello"


def test_codex_terminal_reconcile_marks_missing_sidecar_session_detached(monkeypatch, tmp_path) -> None:
    import web.codex_bridge as codex_bridge

    _isolate_bridge_files(monkeypatch, tmp_path)
    monkeypatch.setattr(
        codex_bridge,
        "_sidecar_health",
        lambda _url: {"available": True, "payload": '{"ok":true}'},
    )
    monkeypatch.setattr(codex_bridge, "_sidecar_sessions", lambda _url: set())

    with app.test_client() as client:
        create_response = client.post("/api/codex-terminal/sessions", json={"prompt": "hello"})
        session_id = create_response.get_json()["session"]["session_id"]
        client.post(f"/api/codex-terminal/sessions/{session_id}/running", json={"pid": 123})
        reconcile_response = client.post("/api/codex-terminal/reconcile")
        list_response = client.get("/api/codex-terminal/sessions")

    assert reconcile_response.status_code == 200
    assert reconcile_response.get_json()["changed"][0]["status"] == "detached"
    assert list_response.get_json()["sessions"][0]["status"] == "detached"


def test_codex_terminal_cleanup_dry_run_and_apply(monkeypatch, tmp_path) -> None:
    import web.codex_bridge as codex_bridge

    _isolate_bridge_files(monkeypatch, tmp_path)
    monkeypatch.setattr(
        codex_bridge,
        "_sidecar_health",
        lambda _url: {"available": True, "payload": '{"ok":true}'},
    )

    with app.test_client() as client:
        create_response = client.post("/api/codex-terminal/sessions", json={"prompt": "hello"})
        session = create_response.get_json()["session"]
        workspace = tmp_path / "workspaces" / "local" / session["session_id"]
        assert workspace.is_dir()
        client.post(f"/api/codex-terminal/sessions/{session['session_id']}/exit", json={"exit_code": 0})
        dry_run_response = client.post("/api/codex-terminal/cleanup", json={})
        assert workspace.is_dir()
        apply_response = client.post("/api/codex-terminal/cleanup", json={"apply": True})
        list_response = client.get("/api/codex-terminal/sessions")

    assert dry_run_response.status_code == 200
    assert dry_run_response.get_json()["apply"] is False
    assert apply_response.status_code == 200
    assert apply_response.get_json()["cleaned"][0]["session_id"] == session["session_id"]
    assert not workspace.exists()
    assert list_response.get_json()["sessions"][0]["status"] == "cleaned"


def test_strategy_bound_codex_session_writes_context(monkeypatch, tmp_path) -> None:
    import web.codex_bridge as codex_bridge
    import web.library as library
    import web.server as server_module

    library_root = tmp_path / "strategy_library"
    _write_library_strategy(library_root, "demo_alpha")
    _isolate_bridge_files(monkeypatch, tmp_path)
    monkeypatch.setattr(codex_bridge, "_sidecar_health", lambda _url: {"available": True, "payload": '{"ok":true}'})
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(server_module, "LIBRARY_ROOT", library_root)

    with app.test_client() as client:
        response = client.post("/api/library/demo_alpha/codex-session", json={})

    assert response.status_code == 201
    payload = response.get_json()
    context_path = payload["context_path"]
    assert payload["strategy"] == "demo_alpha"
    assert payload["session"]["terminal_token"]
    assert (tmp_path / "workspaces" / "local" / payload["session"]["session_id"] / ".codex_context.md").is_file()
    assert "demo_alpha" in open(context_path, encoding="utf-8").read()


def test_codex_session_library_import_requires_workspace_relative_source(monkeypatch, tmp_path) -> None:
    import web.codex_bridge as codex_bridge
    import web.library as library
    import web.server as server_module

    library_root = tmp_path / "strategy_library"
    _write_library_strategy(library_root, "demo_alpha")
    _isolate_bridge_files(monkeypatch, tmp_path)
    monkeypatch.setattr(codex_bridge, "_sidecar_health", lambda _url: {"available": True, "payload": '{"ok":true}'})
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(server_module, "LIBRARY_ROOT", library_root)

    with app.test_client() as client:
        create_response = client.post("/api/library/demo_alpha/codex-session", json={})
        session = create_response.get_json()["session"]
        workspace = tmp_path / "workspaces" / "local" / session["session_id"]
        candidate_dir = workspace / "candidate"
        _write_library_strategy(workspace, "candidate")
        outside_dir = tmp_path / "outside"
        _write_library_strategy(tmp_path, "outside")

        blocked_response = client.post(
            f"/api/codex-terminal/sessions/{session['session_id']}/library-import",
            json={"name": "outside_copy", "source_dir": str(outside_dir)},
        )
        import_response = client.post(
            f"/api/codex-terminal/sessions/{session['session_id']}/library-import",
            json={"name": "demo_candidate", "source_dir": "candidate"},
        )

    assert candidate_dir.is_dir()
    assert blocked_response.status_code == 400
    assert import_response.status_code == 201
    assert (library_root / "demo_candidate" / "config.ini").is_file()
    assert (library_root / "demo_candidate" / "strategy.py").is_file()


def test_codex_terminal_page_routes_render_frontend_entry() -> None:
    with app.test_client() as client:
        codex_response = client.get("/codex")
        terminal_response = client.get("/terminal")

    assert codex_response.status_code == 200
    assert terminal_response.status_code == 200


def test_strategy_codex_and_modern_routes_require_existing_strategy(monkeypatch, tmp_path) -> None:
    import web.library as library
    import web.server as server_module

    library_root = tmp_path / "strategy_library"
    _write_library_strategy(library_root, "demo_alpha")
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(server_module, "LIBRARY_ROOT", library_root)

    with app.test_client() as client:
        codex_response = client.get("/strategy/demo_alpha/codex")
        modern_response = client.get("/strategy/demo_alpha/modern")
        missing_response = client.get("/strategy/missing_demo/codex")

    assert codex_response.status_code == 200
    assert modern_response.status_code == 200
    assert missing_response.status_code == 404
