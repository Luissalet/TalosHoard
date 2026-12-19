from fastapi.testclient import TestClient


def test_link_health_leaves_all_collectors_off(tmp_path, monkeypatch):
    from mcp_server import catalog
    from talos_hoard import app as shell
    from funes_hoard.hoard_link import family

    def forbidden(*args, **kwargs):
        raise AssertionError("Probe activated a collector or recorded an event")

    monkeypatch.setattr(shell, "factory", forbidden)
    monkeypatch.setattr(family, "record_call", forbidden)
    app = shell.create_app(tmp_path, port=59126)
    with TestClient(app, base_url="http://127.0.0.1:59126") as client:
        before = sorted(tmp_path.rglob("*"))
        tools = client.get("/api/agent/tools").json()["tools"]
        probe = next(tool for tool in tools if tool["name"] == "talos_link_health")
        assert probe["annotations"]["readOnlyHint"] is True
        assert not probe["inputSchema"].get("required")
        assert next(tool for tool in catalog() if tool["name"] == probe["name"]) == probe
        body = {"name": probe["name"], "arguments": {}}
        headers = {"Authorization": "Bearer " + app.state.token}
        assert client.post("/api/agent/call", json=body).status_code == 401
        result = client.post("/api/agent/call", json=body, headers=headers)
        assert result.status_code == 200
        assert result.json() == {"ok": True, "app": "talos", "status": "ready"}
        assert client.post("/api/agent/call", json={**body, "arguments": {"extra": 1}},
                           headers=headers).status_code == 400
        for path in ("/api/agent/call/", "/api/agent/CALL", "/api/agent/CALL/"):
            assert client.post(path, json=body, headers=headers).status_code == 404
        assert all(module.app is None for module in app.state.modules.values())
        assert sorted(tmp_path.rglob("*")) == before
