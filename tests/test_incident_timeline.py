import json
import time
from ipaddress import IPv4Address

from fastapi.testclient import TestClient

from talos_hoard.app import create_app


def make_incident(services, service_url):
    service = services.registry.upsert_user({"id": "fixture", "name": "Fixture watch", "url": service_url})
    ts = time.time() - 150
    ident = services.incidents.open(service.id, "down", "up", "down", "Fixture stopped", ts)
    context = {
        "correlated": [],
        "gpu": [{"gpu": 0, "peak_ts": ts - 15, "peak_pct": 45, "last": {"ts": ts - 5, "mem_pct": 30, "mem_used_mb": 300, "mem_total_mb": 1000, "util_pct": 0}}],
        "log_tail": [{"ts": ts + 1, "line": "fixture output"}, {"line": "untimed fixture"}],
    }
    services.db.execute("UPDATE incidents SET context=?, context_final=1 WHERE id=?", (json.dumps(context), ident))
    services.incidents.add_action(ident, {"ts": ts + 2, "kind": "restart"})
    services.incidents.close(service.id, ts + 5, "up", incident_id=ident)
    return ident


def test_incident_timeline_orders_and_retains_untimed_evidence(tmp_path, monkeypatch):
    for name in ("AUTOSTART", "GPU", "BUS", "EXTERNALS", "HUB_REGISTRY", "DEFAULT_LOGS"):
        monkeypatch.setenv("CASSANDRA_" + name, "0")
    monkeypatch.setenv("CASSANDRA_ROOTS", str(tmp_path))
    port = 5220
    base = f"http://{IPv4Address(0x7F000001)}:{port}"
    app = create_app(tmp_path, port=port)
    headers = {"Authorization": f"Bearer {app.state.token}"}
    with TestClient(app, base_url=base) as client:
        client.put("/api/modules/services", json={"enabled": True}).raise_for_status()
        services = app.state.modules["services"].app.state.services
        ident = make_incident(services, base)
        detail = client.get(f"/services/api/incidents/{ident}").json()
        expected = ["gpu", "gpu", "opened", "log", "action", "closed", "log"]
        assert [row["kind"] for row in detail["timeline"]] == expected
        assert detail["timeline"][-1]["ts"] is None
        response = client.post("/api/agent/call", headers=headers, json={
            "name": "svc_why_down", "arguments": {"service": "fixture", "incident_id": ident},
        })
        assert response.is_success, response.text
        assert response.json()["timeline"] == detail["timeline"]
