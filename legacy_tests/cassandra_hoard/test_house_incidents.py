"""What the app that looks after the Sparks tells on the bus becomes incidents with the times they really had."""

from __future__ import annotations

import httpx

from cassandra_hoard.audit import BusMirror
from cassandra_hoard.house_incidents import EVENT, HouseIncidents
from conftest import Harness, T0
from test_audit import FakeHub


def mirror(h: Harness, hub: FakeHub, emitted: list) -> BusMirror:
    client = httpx.Client(transport=httpx.MockTransport(hub.handler))
    return BusMirror(h.services.db, "http://hub.test", clock_fn=h.clock, client=client, incidents=h.services.incidents, emit=lambda t, d: emitted.append((t, d)),
                     house_incidents=HouseIncidents(h.services.db, h.services.incidents))


def told(ref: str, *, app: str = "", kind: str = "app", t: float = T0 - 7200, ended: float | None = None, tries: int = 1) -> dict:
    return {"id": ref, "kind": kind, "app": app, "name": app.title() or "Spark3", "t": t, "ended": ended, "tries": tries, "detail": "HTTP 503",
            "es": "Hermes se colgó a las 03:12 y volvió en 2 min", "en": "Hermes hung at 03:12 and was back in 2 min", "url": "http://127.0.0.1:5205/vigilancia"}


def test_the_days_without_this_machine_are_kept_with_their_own_times(tmp_path):
    h = Harness(tmp_path, {"argus": 5183})
    try:
        hub, emitted = FakeHub(), []
        bus = mirror(h, hub, emitted)
        hub.add(EVENT, "prometheus", told("a1", app="hermes", ended=T0 - 7080), T0)
        hub.add(EVENT, "prometheus", told("b2", kind="spark", t=T0 - 600), T0)
        bus.tick()
        rows = {i["context"]["house"]["id"]: i for i in h.services.incidents.list(limit=10)}
        assert (rows["a1"]["service"], rows["a1"]["kind"], rows["a1"]["opened_at"], rows["a1"]["closed_at"]) == ("hermes", "house", T0 - 7200, T0 - 7080)
        assert rows["b2"]["service"] == "prometheus" and rows["b2"]["open"]
        assert emitted == []                            # whoever had to know was told by the app itself
        h.services.incidents.close("prometheus", T0, "up")
        assert h.services.incidents.get(rows["b2"]["id"])["open"]            # that app answering again says nothing about the Spark
        hub.add(EVENT, "prometheus", told("b2", kind="spark", t=T0 - 600, ended=T0 + 60, tries=2), T0 + 60)
        hub.add(EVENT, "prometheus", told("a1", app="hermes", ended=T0 - 7080), T0 + 61)      # told again from another Hub
        bus.tick()
        rows = h.services.incidents.list(limit=10)
        assert len(rows) == 2 and not any(i["open"] for i in rows)
        assert next(i for i in rows if i["service"] == "prometheus")["closed_at"] == T0 + 60
    finally:
        h.close()


def test_a_fall_the_poller_saw_too_is_one_incident(tmp_path):
    h = Harness(tmp_path, {"argus": 5183})
    try:
        hub = FakeHub()
        mine = h.services.incidents.open("argus", "down", "up", "down", "no answer", T0 - 7150)
        h.services.incidents.close("argus", T0 - 7090, "up", incident_id=mine)
        hub.add(EVENT, "prometheus", told("c3", app="argus", ended=T0 - 7080), T0)
        mirror(h, hub, []).sync_once()
        rows = h.services.incidents.list(limit=10)
        assert len(rows) == 1 and rows[0]["context"]["house"]["id"] == "c3" and [a["kind"] for a in rows[0]["actions"]][-1] == "house"
    finally:
        h.close()


def test_the_page_tells_it_in_the_language_of_the_reader(tmp_path):
    h = Harness(tmp_path, {"argus": 5183})
    try:
        hub = FakeHub()
        hub.add(EVENT, "prometheus", told("d4", app="hermes", ended=T0 - 7080), T0)
        hub.add(EVENT, "prometheus", {"id": "", "t": "x"}, T0)          # a broken one stops nothing
        mirror(h, hub, []).sync_once()
        from cassandra_hoard.incidents import explain, explain_es
        item = h.services.incidents.list(limit=1)[0]
        assert explain_es(item, "Hermes", None, T0)[:2] == ["Hermes se colgó a las 03:12 y volvió en 2 min.", "Se arregló al primer intento."]
        assert explain(item, "Hermes", None, T0)[0] == "Hermes hung at 03:12 and was back in 2 min."
    finally:
        h.close()
