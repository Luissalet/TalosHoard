# Native assistant identities and conversation spaces

The authenticated `talos_link_health` agent tool checks the shell connection with every native module OFF.

The shared launcher may fetch `/api/copilot/info` and `/api/copilot/proxy` at the root. When Referer belongs to this same origin and points inside an existing native module path, these requests dispatch directly into that module. Explicit `/<module>/api/copilot/*` routes also dispatch natively without redirecting to the central shell. Root, missing-module, foreign or malformed Referer requests retain the central assistant. Shared launcher/panel assets can still use the central transport.

Each original engine retains its `app_id`, `tool_server_id`, mapped data folder’s saved `copilot-space-id`, and frontend context. A disabled module returns409 before opening its engine, token or conversation history. No assistant query enables a module. The info endpoint returns the last published destination and settings link immediately, or an unknown destination and a null settings link before discovery. The launcher explicitly requests `?recheck=1` when opening Copilot. The panel and proxy still resolve an endpoint when they need to connect.

Talos origins: screen→argus, clipboard→echo, activity/audio→funes, services→cassandra, disk→diskhoard. Audio configures the shared Funes identity before constructing its native SPA, including when activity is OFF; both use the original Funes conversation space. The disk ASGI adapter passes diskhoard to its existing stdlib relay.

Verification: synthetic native ASGI apps use the real copilot transport with httpx.MockTransport, exercise every original identity, persisted space, root/prefixed info/proxy, context injection and OFF file/engine invariance. Tests do not start recorders, audio engines, hardware backends, production services or real model calls. Existing stream/shutdown/MCP tests cover the surrounding module lifetime. Talos additionally exercises its disk adapter with a synthetic engine and checks audio construction order with a synthetic factory.
