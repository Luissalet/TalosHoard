"""One ASGI process with explicit, independently owned module lifetimes.

Catalog discovery never starts an engine. Disabled modules have no persistent
database connection, worker, collector, watcher or listening socket.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import time
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import datetime, timedelta
from inspect import signature
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StrictBool

from funes_hoard.hoard_link.atomic import write_json_atomic


class Toggle(BaseModel):
    enabled: StrictBool


class Module:
    def __init__(self, spec, data_dir, factory):
        self.spec = spec
        self.data_dir = Path(data_dir)
        self.factory = factory
        self.app = None
        self.stack = None
        self.lock = asyncio.Lock()
        self.error = ""
        self.requests = {}
        self.stopping = False
        self.desired = False
        self.revision = 0

    def status(self):
        return {**self.spec, "enabled": self.app is not None,
                "data_dir": str(self.data_dir), "error": self.error}

    async def set_enabled(self, enabled, revision=None):
        async with self.lock:
            if revision is not None and revision != self.revision:
                return self.status()
            if enabled == (self.app is not None):
                return self.status()
            self.error = ""
            if enabled:
                stack = AsyncExitStack()
                try:
                    app = await asyncio.to_thread(self.factory, self.spec["id"], self.data_dir)
                    await stack.enter_async_context(app.router.lifespan_context(app))
                except Exception as exc:
                    await stack.aclose()
                    self.error = f"{type(exc).__name__}: {exc}"
                    raise
                self.app, self.stack = app, stack
            else:
                # Close before reporting OFF: no call can start while shutdown is
                # in progress, and the ones under way are waited for.
                self.stopping = True
                try:
                    pending = list(self.requests)
                    for task in pending:
                        if self.requests.get(task):
                            task.cancel()
                    if pending:
                        await asyncio.gather(*pending, return_exceptions=True)
                    await self.stack.aclose()
                finally:
                    self.stopping = False
                self.app = self.stack = None
            return self.status()

    async def request(self, method, path, **kwargs):
        # Only the start of a call waits for the module to be on. Calls run side by side: a tool that asks another app
        # may be asked back by it before it ends, and a long one (minutes, transcription) must not stop the rest.
        task = asyncio.current_task()
        async with self.lock:
            if self.app is None:
                raise HTTPException(409, detail={"error": "module_disabled", "module": self.spec["id"]})
            app, nested = self.app, task in self.requests
            if not nested:
                self.requests[task] = False
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
                return await client.request(method, path, **kwargs)
        finally:
            if not nested:
                self.requests.pop(task, None)


def link_health_definition(product):
    return {"name": product + "_link_health",
            "description": "Check the HTTP tool connection. Comprobar la conexión HTTP de herramientas.",
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
            "annotations": {"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False}}


def read_choices(path):
    """Which modules are on and where each one keeps its data. A power cut can leave this file empty: then its twin is read,
    and without one the app opens with everything off instead of not opening."""
    for one in (path, path.with_name("modules.last.json")):
        try:
            saved = json.loads(one.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(saved, dict):
            return saved
    if path.exists():
        path.replace(path.with_name("modules.broken.json"))
    return {}


def keep_choices(path, payload):
    write_json_atomic(path, payload)
    write_json_atomic(path.with_name("modules.last.json"), payload)


def create_runtime(*, name, product, root, data_dir, specs, factory, port):
    root, data_dir = Path(root), Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    token_path = data_dir / "mcp-token"
    if not token_path.exists():
        token_path.write_text(secrets.token_hex(32), encoding="utf-8")
    token = token_path.read_text(encoding="utf-8").strip()
    settings_path = data_dir / "modules.json"
    saved = read_choices(settings_path)
    if saved:
        keep_choices(settings_path, saved)
    paths = saved.get("data_paths", {})
    modules = {s["id"]: Module(s, paths.get(s["id"], data_dir / s["id"]), factory) for s in specs}
    for key, module in modules.items():
        module.desired = key in saved.get("enabled", [])
    catalog = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
    by_name = {t["name"]: t for t in catalog}

    screen_privacy = None
    if product == "talos":
        from funes_hoard.sources import SourceCallError

        from .screen_privacy import offline_screen_privacy

        screen_privacy = offline_screen_privacy(modules["screen"].data_dir)
        native_sources = {}
        for source, target in (("argus", "screen"), ("echo", "clipboard"), ("scribe", "audio")):
            async def native_source(path, payload, key=target):
                module = modules[key]
                if module.app is None:
                    raise SourceCallError("disabled")
                native_token = (module.data_dir / "mcp-token").read_text(encoding="utf-8").strip()
                try:
                    response = await module.request("GET" if payload is None else "POST", path,
                        json=payload, headers={"Host": f"127.0.0.1:{port}", "Authorization": "Bearer " + native_token})
                except HTTPException as exc:
                    raise SourceCallError("disabled") from exc
                if response.status_code >= 400:
                    raise SourceCallError(f"http_{response.status_code}")
                return response.json()
            native_sources[source] = (native_source, f"http://127.0.0.1:{port}/{target}", str(modules[target].data_dir / "mcp-token"))

        def audio_services():
            running = modules["audio"].app
            if running is None:
                from funes_hoard.hoard_link.agentkit import AppError
                raise AppError("module_disabled", "Turn on the Audio module to read or change its meetings.", status=409)
            return running.state.services

        from funes_hoard.audio_memory.meeting_changes import make_proposals
        proposals = make_proposals(data_dir, audio_services)

        def build_native(key, path):
            if key == "audio":
                from funes_hoard.hoard_link import family
                from funes_hoard.hoard_link.tokens import read_or_create_token
                activity_path = modules["activity"].data_dir
                read_or_create_token(activity_path / "mcp-token")
                family.configure("funes", str(activity_path), token_file=str(activity_path / "mcp-token"))
            takes = key == "audio" and any(p.kind is p.VAR_KEYWORD or p.name == "proposals" for p in signature(factory).parameters.values())
            instance = factory(key, path, proposals=proposals) if takes else factory(key, path)
            if key == "activity":
                instance.state.sources_registry.native_sources = native_sources
            return instance
        for module in modules.values():
            module.factory = build_native

    # Curated summaries, procedures and finished minutes for the family's central memory (OFF by default).
    knowledge = None
    if product == "talos":
        from .knowledge import TOOLS as KNOWLEDGE_TOOLS, TOOL_NAMES as KNOWLEDGE_NAMES
        from . import moments
        from .knowledge import DECLINED_CODES, KnowledgeError, KnowledgePublisher, default_id, export_dir_for, make_scope, utc_iso

        MOMENTS_TOOL = moments.TOOL
        audio_dir = modules["audio"].data_dir
        knowledge = KnowledgePublisher(data_dir, export_dir_for(data_dir, audio_dir), audio_dir=audio_dir,
                                       mode=(saved.get("knowledge") or {}).get("publish", "off"),
                                       on_change=lambda: persist())

    def persist():
        payload = {"enabled": [k for k, m in modules.items() if m.desired], "data_paths": paths}
        if knowledge is not None:
            payload["knowledge"] = {"publish": knowledge.mode}
        keep_choices(settings_path, payload)

    async def knowledge_loop():
        # Push mode only: replay the knowledge outbox and send meeting minutes that became final.
        interval = max(5.0, float(os.environ.get("TALOS_KNOWLEDGE_TICK_S", "60") or 60))
        while True:
            await asyncio.sleep(interval)
            if knowledge.mode == "push":
                try:
                    await asyncio.to_thread(knowledge.tick)
                except Exception:  # noqa: BLE001 - the next tick retries; the health block shows the last error
                    pass

    @asynccontextmanager
    async def lifespan(app):
        ticker = None
        try:
            for key in saved.get("enabled", []):
                if key in modules:
                    try:
                        await modules[key].set_enabled(True)
                    except Exception:
                        pass  # The dashboard displays the module's error; others remain usable.
            if knowledge is not None:
                ticker = asyncio.create_task(knowledge_loop())
            yield
        finally:
            if ticker is not None:
                ticker.cancel()
                await asyncio.gather(ticker, return_exceptions=True)
            for module in reversed(list(modules.values())):
                if module.app is not None:
                    await module.set_enabled(False)
            if product == "talos":
                proposals.close()

    app = FastAPI(title=name, lifespan=lifespan)
    app.state.modules = modules
    app.state.token = token
    app.state.data_dir = data_dir
    app.state.knowledge = knowledge

    @app.middleware("http")
    async def local_request_guard(request, call_next):
        # Reuse the family's established host/origin protection.
        from .native import check_request, dock_origins
        headers = dict(request.headers)
        # A framed navigation from the Faustus dock is let in when its parent is a known Faustus origin.
        dock = await asyncio.to_thread(dock_origins, request.method, headers)
        verdict = check_request(request.method, headers, port, (), strict_ports=True, faustus_origins=dock)
        if verdict:
            return JSONResponse({"error": verdict[1]}, status_code=verdict[0])
        if product == "talos":
            from .compat_health import compatibility_health
            response = await compatibility_health(request, modules, catalog, name=name, product=product)
            if response is not None:
                return response
        if request.url.path in ("/api/copilot/info", "/api/copilot/proxy"):
            # The canonical launcher uses root URLs; keep each native page's
            # original assistant identity and persisted conversation space.
            try:
                referer = urlsplit(request.headers.get("referer", ""))
            except ValueError:
                referer = None
            if referer is not None and (referer.scheme, referer.netloc.lower()) == (request.url.scheme, request.url.netloc.lower()):
                key = referer.path.split("/", 2)[1] if referer.path.startswith("/") else ""
                if key in modules and referer.path.startswith("/" + key + "/"):
                    from .native_response import NativeResponse
                    return NativeResponse(modules[key], request.url.path.lstrip("/"), name=name, product=product, on_quit=persist, modules=module_rows())
        return await call_next(request)

    def module_rows():
        return [{"id": m.spec["id"], "name": m.spec["name"], "enabled": m.app is not None} for m in modules.values()]

    def authorize(request):
        auth = request.headers.get("authorization", "")
        if not secrets.compare_digest(auth, "Bearer " + token):
            raise HTTPException(401, "Invalid token")

    def module_for(key):
        if key not in modules:
            raise HTTPException(404, "Unknown module")
        return modules[key]

    @app.get("/api/health")
    async def health():
        body = {"service": product + "-hoard", "name": name, "version": "1.0.0", "status": "healthy",
                "modules": [m.status() for m in modules.values()]}
        if knowledge is not None:
            body["knowledge"] = await asyncio.to_thread(knowledge.status)
        return body

    @app.get("/api/modules")
    async def module_list():
        return {"name": name, "modules": [m.status() for m in modules.values()]}

    @app.put("/api/modules/{key}")
    async def toggle_module(key: str, body: Toggle):
        module = module_for(key)
        module.revision += 1
        revision = module.revision
        module.desired = body.enabled
        persist()
        try:
            result = await module.set_enabled(body.enabled, revision)
        except Exception as exc:
            if module.revision == revision:
                module.desired = False
            persist()
            raise HTTPException(503, f"No se pudo activar el modulo: {exc}") from exc
        persist()
        return result

    @app.post("/api/modules/stop-all")
    async def stop_all():
        requests = []
        for module in modules.values():
            module.revision += 1
            module.desired = False
            requests.append((module, module.revision))
        persist()
        for module, revision in requests:
            await module.set_enabled(False, revision)
        persist()
        return await module_list()

    link_health = link_health_definition(product)
    controls = [
        link_health,
        {"name": product + "_modules", "description": "List modules, their enabled state and data locations. Does not start engines.",
         "inputSchema": {"type": "object", "properties": {}}},
        {"name": product + "_set_module", "description": "Explicitly enable or disable one module. All modules default OFF. Enable only when the user requests this function.",
         "inputSchema": {"type": "object", "properties": {"module": {"type": "string", "enum": list(modules)}, "enabled": {"type": "boolean"}}, "required": ["module", "enabled"]}},
    ]

    @app.get("/api/agent/tools")
    async def tools():
        extra = [*KNOWLEDGE_TOOLS, MOMENTS_TOOL] if knowledge is not None else []
        return {"service": product + "-hoard", "tools": controls + extra + [{k: v for k, v in t.items() if k != "module"} for t in catalog],
                "instructions": "Independent modules, all OFF on first use. Never enable a collector merely to discover its tools. Existing tool names and schemas are preserved."}

    @app.post("/api/agent/call")
    async def call(request: Request):
        authorize(request)
        return await dispatch(await request.json(), {k: v for k, v in request.headers.items() if k.startswith(("x-hoard-", "x-agent-"))})

    async def dispatch(payload, headers=None):
        tool, args = payload.get("name"), payload.get("arguments") or {}
        if tool == link_health["name"]:
            if payload.get("arguments") not in (None, {}):
                raise HTTPException(400, "Link health takes no arguments.")
            return {"ok": True, "app": product, "status": "ready"}
        if tool == product + "_modules":
            return await module_list()
        if tool == product + "_set_module":
            return await toggle_module(args.get("module"), Toggle(enabled=args.get("enabled")))
        if knowledge is not None and tool in KNOWLEDGE_NAMES:
            return await knowledge_call(tool, args)
        if product == "talos" and tool == MOMENTS_TOOL["name"]:
            session_id, at, seconds = args.get("session_id"), args.get("at"), args.get("seconds")
            if not isinstance(session_id, str) or not all(v is None or isinstance(v, (int, float)) for v in (at, seconds)):
                raise HTTPException(400, "Give a session_id, and at and seconds as numbers.")
            found = await asyncio.to_thread(moments.moments, app.state.materials, session_id, at, seconds or 30)
            if found is None:
                raise HTTPException(404, "Unknown session")
            return found
        if tool not in by_name:
            raise HTTPException(404, "Unknown tool")
        module = modules[by_name[tool]["module"]]
        module_token_file = module.data_dir / "mcp-token"
        module_token = module_token_file.read_text(encoding="utf-8").strip() if module_token_file.exists() else ""
        response = await module.request("POST", "/api/agent/call", json=payload,
                                        headers={**(headers or {}), "Host": f"127.0.0.1:{port}", "Authorization": "Bearer " + module_token})
        return JSONResponse(response.json(), status_code=response.status_code)

    @app.get("/legacy/funes/api/health")
    async def legacy_funes_health():
        if not any(modules[k].app is not None for k in ("activity", "audio")):
            return JSONResponse({"service": "funes-hoard", "status": "disabled", "absorbed_by": "talos"}, status_code=409)
        return {"service": "funes-hoard", "status": "healthy", "absorbed_by": "talos"}

    @app.get("/legacy/funes/api/agent/tools")
    async def legacy_funes_tools():
        return {"tools": [{k: v for k, v in t.items() if k != "module"} for t in catalog if t["module"] in ("activity", "audio")], "absorbed_by": "talos"}

    @app.post("/legacy/funes/api/agent/call")
    async def legacy_funes_call(request: Request):
        old_token = modules["activity"].data_dir / "mcp-token"
        if not old_token.exists() or not secrets.compare_digest(request.headers.get("authorization", ""), "Bearer " + old_token.read_text(encoding="utf-8").strip()):
            raise HTTPException(401, "Invalid legacy token")
        payload = await request.json()
        tool = by_name.get(payload.get("name"), {})
        if tool.get("module") not in ("activity", "audio"):
            raise HTTPException(404, "Unknown Funes tool")
        return await dispatch(payload)

    @app.get("/legacy/funes/")
    async def legacy_funes_ui():
        return RedirectResponse("/")

    if knowledge is not None:
        def knowledge_error(exc):
            return JSONResponse({"error": exc.code, "message": exc.message}, status_code=exc.status)

        async def module_json(key, method, path, **kwargs):
            module = modules[key]
            disabled = KnowledgeError("module_disabled", f"Turn on the {module.spec['name']} module first.", 409)
            if module.app is None:
                raise disabled
            headers = {"Host": f"127.0.0.1:{port}"}
            token_file = module.data_dir / "mcp-token"
            if token_file.exists():
                headers["Authorization"] = "Bearer " + token_file.read_text(encoding="utf-8").strip()
            try:
                response = await module.request(method, path, headers=headers, **kwargs)
            except HTTPException as exc:
                raise disabled from exc
            try:
                body = response.json()
            except ValueError:
                body = {}
            return response.status_code, body if isinstance(body, dict) else {}

        async def summary_row(args):
            scope = make_scope(args.get("sphere", "work"), args.get("project"), args.get("world"))
            text, day = args.get("text"), args.get("day")
            if text is None and day:
                status, body = await module_json("activity", "GET", "/api/day-narrative", params={"day": str(day)})
                if status >= 400 or not isinstance(body.get("text"), str) or not body["text"].strip():
                    raise KnowledgeError("no_narrative", "There is no stored 'Write my day' narrative for that day; write it first.", 404)
                first = datetime.fromisoformat(body["day"])
                start, end = first.astimezone().isoformat(), (first + timedelta(days=1)).astimezone().isoformat()
                text, recorded = body["text"], body.get("generated_at") or time.time()
            elif text is None:
                raise KnowledgeError("bad_arguments", "Give the curated `text` with `start` and `end`, or a `day` whose narrative is stored.")
            else:
                start, end, recorded = args.get("start"), args.get("end"), time.time()
            start = utc_iso(start, "start")
            return {"id": args.get("id") or default_id(scope["project"] or "session", start), "kind": "project_session",
                    "title": args.get("title"), "text": text, "scope": scope, "started_at": start, "ended_at": end,
                    "recorded_at": recorded}

        async def procedure_row(args):
            scope = make_scope(args.get("sphere", "work"), args.get("project"), args.get("world"))
            start, end = utc_iso(args.get("start"), "start"), utc_iso(args.get("end"), "end")
            title, text = args.get("title"), args.get("text")
            if text is None:
                payload = {"start": start, "end": end, "format": "md",
                           "locale": args.get("locale") if args.get("locale") in ("es", "en") else "es"}
                if isinstance(title, str) and title.strip():
                    payload["title"] = title.strip()[:120]
                status, body = await module_json("activity", "POST", "/api/agent/activity_procedure_draft", json=payload)
                if status >= 400:
                    raise KnowledgeError(str(body.get("error") or "draft_failed"),
                                         str(body.get("message") or "The procedure draft failed."), status if status < 500 else 502)
                if not body.get("steps") or not isinstance(body.get("text"), str):
                    raise KnowledgeError("empty_procedure", "Nothing was observed in that window: there is no procedure to publish.", 409)
                text = body["text"]
            label = title if isinstance(title, str) and title.strip() else "procedure"
            return {"id": args.get("id") or default_id(label, start), "kind": "procedure", "title": title, "text": text,
                    "scope": scope, "started_at": start, "ended_at": end, "recorded_at": time.time()}

        async def knowledge_call(tool, args):
            try:
                if not isinstance(args, dict):
                    raise KnowledgeError("bad_arguments", "Arguments must be an object.")
                if tool == "knowledge_status":
                    status = await asyncio.to_thread(knowledge.status)
                    entries = await asyncio.to_thread(knowledge.entries)
                    minutes = await asyncio.to_thread(knowledge.minutes_entries)
                    return {**status, "entries": entries, "minutes": minutes, "file": str(knowledge.export_path)}
                if tool in ("summary_publish", "procedure_publish"):
                    if knowledge.mode == "off":
                        raise KnowledgeError("knowledge_publish_off", 'Publishing to the central memory is off. Set knowledge.publish '
                                                                      'to "file" or "push" in Talos.', 409)
                    row = await (summary_row(args) if tool == "summary_publish" else procedure_row(args))
                    return await asyncio.to_thread(knowledge.publish, row)
                kind = "project_session" if tool == "summary_unpublish" else "procedure"
                return await asyncio.to_thread(knowledge.unpublish, kind, args.get("id"))
            except KnowledgeError as exc:
                return knowledge_error(exc)

        async def json_body(request):
            try:
                body = await request.json()
            except ValueError:
                return None
            return body if isinstance(body, dict) else None

        @app.get("/api/knowledge")
        async def knowledge_get():
            return await knowledge_call("knowledge_status", {})

        @app.get("/api/knowledge/minutes/{session_id}")
        async def knowledge_minutes(session_id: str):
            # Whether one meeting's final minutes leave Talos and how; never their text.
            try:
                return await asyncio.to_thread(knowledge.minutes_state, session_id)
            except KnowledgeError as exc:
                return knowledge_error(exc)

        @app.put("/api/knowledge/settings")
        async def knowledge_settings(request: Request):
            body = await json_body(request) or {}
            try:
                return await asyncio.to_thread(knowledge.set_mode, body.get("publish"))
            except KnowledgeError as exc:
                return knowledge_error(exc)

        def knowledge_route(tool):
            async def route(request: Request):
                return await knowledge_call(tool, await json_body(request))
            route.__name__ = "knowledge_" + tool
            return route

        for _route, _tool in (("summaries/publish", "summary_publish"), ("summaries/unpublish", "summary_unpublish"),
                              ("procedures/publish", "procedure_publish"), ("procedures/unpublish", "procedure_unpublish")):
            app.add_api_route("/api/knowledge/" + _route, knowledge_route(_tool), methods=["POST"])

    if product == "talos":
        # What the other apps of the family can find, preview and take from here (docs: x-family.materials).
        from .materials import install as install_materials
        install_materials(app, lambda key: modules[key].data_dir)
        # Changes to a meeting kept apart until the person keeps or discards each one (docs: proposals).
        from funes_hoard.hoard_link import fam_proposals
        fam_proposals.install_fastapi(app, proposals)

    @app.get("/")
    async def index():
        return page("index")

    @app.get("/static/{name}.html", include_in_schema=False)
    async def static_page(name: str):
        return page(name)

    def page(which):
        from .frame import frame
        path = root / "web" / f"{which}.html"
        if not re.fullmatch(r"[a-z-]+", which) or not path.exists():
            raise HTTPException(404, "Unknown page")
        here = "/" if which == "index" else f"/static/{which}.html"
        return HTMLResponse(frame(path.read_bytes(), module_rows(), here, name=name), headers={"Cache-Control": "no-cache"})

    from .native import install_copilot
    install_copilot(app, product, str(data_dir), app_name=name, inject=False)

    if knowledge is not None and hasattr(knowledge.client, "related"):
        # «Related across the family» for the minutes (and published procedures) on screen. The scope is always the
        # one Talos files that item under, decided here from its uri: the page's own `scope` is ignored, minutes that
        # are not final or are tagged private are refused, and Talos's own items are left out of the answer.
        related = knowledge.client.related()

        def related_scope(request):
            try:
                # «Lo que ya se sabe» asks with a POST: its uri comes in the body, already read by the route.
                body = getattr(request, "_json", None)
                return knowledge.related_scope(request.query_params.get("uri") or (body.get("uri") if isinstance(body, dict) else None))
            except KnowledgeError as exc:
                if exc.code in DECLINED_CODES:  # refused on purpose: the panel stays silent (no «no responde», no Retry)
                    raise related.Declined(exc.code) from None
                raise HTTPException(exc.status, detail={"error": exc.code, "message": exc.message}) from None

        related.install_fastapi(app, scope=related_scope, exclude_app=product)
        # «Enlaces de la familia»: hoard:// URIs written in the minutes and the procedures open the exact place in the app
        # that owns them (resolve, describe and open relayed with Talos's token; the page's script at
        # /api/family/uri-links.js). The same private package, so Talos speaks as `talos`.
        knowledge.client.open_links().install_fastapi(app)

    if knowledge is not None and hasattr(knowledge.client, "gestures"):
        # Space, Ctrl K and the tray: one module for every page, speaking as `talos`.
        knowledge.client.gestures().install_fastapi(app, app_id=product, name="Talos", root=root, inject=False)
    if knowledge is not None and hasattr(knowledge.client, "compress"):
        knowledge.client.compress(app)                      # text goes smaller to a phone

    app.mount("/static", StaticFiles(directory=root / "web"), name="static")

    @app.api_route("/{key}/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])
    async def module_route(key: str, path: str, request: Request):
        module = module_for(key)
        if module.app is None and not path.startswith("api/"):
            return RedirectResponse("/#" + key, status_code=303)
        from .native_response import NativeResponse
        privacy = screen_privacy if key == "screen" and path == "api/private" and request.method in ("GET", "POST") else None
        return NativeResponse(module, path, name=name, product=product, on_quit=persist,
                              when_disabled=privacy, modules=module_rows())

    return app
