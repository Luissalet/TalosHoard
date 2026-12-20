import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from talos_hoard.native import SPECS
from talos_hoard.runtime import create_runtime


ROOT = Path(__file__).resolve().parents[1]
HOST = "http://127.0.0.1:55641"
IDENTITIES = [
    ("cassandra", "services", ("services",)),
    ("argus", "screen", ("screen",)),
    ("echo", "clipboard", ("clipboard",)),
    ("funes", "legacy/funes", ("activity", "audio")),
    ("diskhoard", "disk", ("disk",)),
]


@pytest.fixture
def host(tmp_path):
    def no_engine(*_args):
        pytest.fail("A probe tried to create a module")

    return create_runtime(name="Talos test", product="talos", root=ROOT / "talos_hoard",
                          data_dir=tmp_path, specs=SPECS, factory=no_engine, port=55641)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("identity,prefix,keys", IDENTITIES)
@pytest.mark.parametrize("enabled", [False, True])
def test_compatibility_health_never_reaches_native_dispatch(host, tmp_path, identity, prefix, keys, enabled):
    folder = ROOT / "compatibility" / identity
    manifest = read_json(folder / "faustus-plugin.json")
    bridge = read_json(folder / "bridge.json")
    name = manifest["x-family"]["link_check"]["health_tool"]
    assert name == f"{identity}_link_health"
    probe = next(t for t in bridge["tools"] if t["schema"]["name"] == name)
    assert probe["health_route"] == prefix

    profile_files = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    native = FastAPI()
    if enabled:
        for key in keys:
            host.state.modules[key].app = native

    @native.get("/api/agent/tools")
    def native_tools():
        return Response('{"tools":[{"name":"fixture_native_tool"}],"instructions":"fixture instruction"}',
                        media_type="application/json", headers={"X-Fixture": "preserved"})

    @native.api_route("/{path:path}", methods=["GET", "POST"])
    def unexpected_native_call(path):
        pytest.fail(f"The probe reached a native route: {path}")

    client = TestClient(host, base_url=HOST)
    base = f"/{prefix}/api/agent"

    variants = [base + "/call", base + "/call/?check=1", base.upper() + "/CALL",
                base + "/%63all", base.replace("/agent", "//agent") + "/call"]
    for path in variants:
        response = client.post(path, json={"name": name, "tool": name, "arguments": {}, "caller": "fixture"},
                               follow_redirects=False)
        assert response.status_code == 200, response.text
        assert response.json() == {"ok": True, "app": identity, "absorbed_by": "talos",
                                   "modules": dict.fromkeys(keys, enabled)}

    for path in (base + "/tools", base.upper() + "/TOOLS/", base + "/%74ools"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 200, response.text
        body = response.json()
        assert sum(tool["name"] == name for tool in body["tools"]) == 1
        tool = next(tool for tool in body["tools"] if tool["name"] == name)
        assert tool == probe["schema"] and tool["annotations"]["readOnlyHint"] is True
        assert not tool["inputSchema"].get("required")
        if enabled and prefix != "legacy/funes":
            assert response.headers["X-Fixture"] == "preserved"
            assert body["instructions"] == "fixture instruction"
            assert body["tools"][0] == {"name": "fixture_native_tool"}
        else:
            declared = manifest["x-family"]["link_check"].get("tools")
            if declared is None:
                declared = [t["schema"]["name"] for t in bridge["tools"]]
            # The frozen compatibility bridge may predate newer native tools.
            native_catalog = read_json(ROOT / "talos_hoard" / "catalog.json")
            expected = {t["name"] for t in native_catalog if t["module"] in keys} | {name}
            assert {t["name"] for t in body["tools"]} == expected
            assert set(declared) == expected
            assert len(declared) == len(expected)

    assert client.post(base + "/call", json={"tool": name, "arguments": {}}).status_code == 200
    assert client.post(base + "/call/", json={"name": name, "arguments": {"x": 1}}).status_code == 400
    assert client.post(base + "/call", json={"name": name, "tool": "native_write"}).status_code == 404
    assert client.post(base + "/" + name, json={}).status_code == 404
    assert client.post("/api/agent/call", json={"name": name}).status_code == 404
    assert client.post(base + "/call", json={"name": name},
                       headers={"Origin": "https://foreign.invalid"}).status_code == 403
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == profile_files
    assert not any(module.requests for module in host.state.modules.values())


def test_legacy_funes_keeps_authorization_for_ordinary_tools(host):
    client = TestClient(host, base_url=HOST)
    payload = {"name": "scribe_status", "arguments": {}}
    assert client.post("/legacy/funes/api/agent/call", json=payload).status_code == 401
    assert client.get("/legacy/funes/api/health").status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize("identity,prefix,keys", IDENTITIES)
async def test_compatibility_mcp_calls_the_passive_route_without_a_module_token(host, tmp_path, monkeypatch,
                                                                          identity, prefix, keys):
    monkeypatch.setenv("HOARD_COMPAT_ID", identity)
    monkeypatch.setenv("HOARD_COMPAT_URL", HOST)
    monkeypatch.setenv("TALOS_DATA_DIR", str(tmp_path / "unprovisioned"))
    monkeypatch.setenv("HOARD_AGENT_ID", "fixture-agent")
    spec = importlib.util.spec_from_file_location("compat_fixture", ROOT / "compatibility" / "mcp_server.py")
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    tools = await bridge.list_tools()
    name = f"{identity}_link_health"
    tool = next(tool for tool in tools if tool.name == name)
    assert tool.annotations.readOnlyHint is True

    bridge.app = SimpleNamespace(request_context=SimpleNamespace(meta=None))
    real_client = httpx.AsyncClient
    requests = []

    async def observe(request):
        requests.append(request.url.path)
        assert request.headers["X-Agent-Id"] == "fixture-agent"
        assert "Authorization" not in request.headers

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(
        **kwargs, transport=httpx.ASGITransport(app=host), event_hooks={"request": [observe]}))
    result = await bridge.call_tool(name, {})
    assert not result.isError
    assert result.structuredContent == {"ok": True, "app": identity, "absorbed_by": "talos",
                                        "modules": dict.fromkeys(keys, False)}
    assert requests == [f"/{prefix}/api/agent/call"]
