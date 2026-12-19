"""Passive health for the absorbed HTTP identities, outside native dispatch."""
from __future__ import annotations

import json
from posixpath import normpath

from fastapi.responses import JSONResponse

from .native_response import NativeResponse


PROBES = {
    "services": ("cassandra", ("services",)),
    "screen": ("argus", ("screen",)),
    "clipboard": ("echo", ("clipboard",)),
    "legacy/funes": ("funes", ("activity", "audio")),
    "disk": ("diskhoard", ("disk",)),
}
PROBE_NAMES = frozenset(f"{identity}_link_health" for identity, _ in PROBES.values())


def definition(identity):
    return {
        "name": f"{identity}_link_health",
        "description": "Check the HTTP tool connection. Comprobar la conexión HTTP de herramientas.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False},
    }


async def compatibility_health(request, modules, catalog, *, name, product):
    # Use the same dispatch for canonical, encoded and trailing-slash paths.
    path = normpath("/" + request.url.path.lstrip("/")).casefold()
    prefix, separator, endpoint = path.rpartition("/api/agent/")
    if not separator:
        return None
    probe = PROBES.get(prefix.lstrip("/"))
    if probe and any(key not in modules for key in probe[1]):
        probe = None

    if request.method == "GET" and endpoint == "tools" and probe:
        identity, keys = probe
        tool = definition(identity)
        if len(keys) == 1 and (module := modules[keys[0]]).app is not None and not module.stopping:
            return NativeResponse(module, "api/agent/tools", name=name, product=product, on_quit=None, extra_tool=tool)
        tools = [{k: v for k, v in t.items() if k != "module"} for t in catalog if t["module"] in keys]
        return JSONResponse({"tools": [*tools, tool], "absorbed_by": product})

    if request.method != "POST":
        return None
    if endpoint in PROBE_NAMES:
        return JSONResponse({"error": "Use POST /api/agent/call."}, status_code=404)
    if endpoint != "call":
        return None
    try:
        payload = await request.json()
    except ValueError:
        return None
    if not isinstance(payload, dict):
        return None
    supplied = (payload.get("name"), payload.get("tool"))
    if not any(isinstance(value, str) and value in PROBE_NAMES for value in supplied):
        return None
    if not probe:
        return JSONResponse({"error": "Unknown link health tool."}, status_code=404)
    identity, keys = probe
    expected = f"{identity}_link_health"
    if any(value is not None and value != expected for value in supplied):
        return JSONResponse({"error": "Unknown link health tool."}, status_code=404)
    if payload.get("arguments") not in (None, {}):
        return JSONResponse({"error": "Link health takes no arguments."}, status_code=400)

    # Only the host/origin guard applies to this probe, as with HTTP health.
    # Native calls, including legacy Funes calls, keep their existing authorizers.
    enabled = {key: modules[key].app is not None and not modules[key].stopping for key in keys}
    return JSONResponse({"ok": True, "app": identity, "absorbed_by": product, "modules": enabled})
