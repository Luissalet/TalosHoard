"""Direct ASGI dispatch: keep SSE, range requests and large files streaming."""
import asyncio
import json
import re

from starlette.responses import JSONResponse, Response


class NativeResponse(Response):
    def __init__(self, module, path, *, name, product, on_quit, when_disabled=None, extra_tool=None):
        super().__init__()
        self.module, self.path = module, path
        self.name, self.product, self.on_quit = name, product, on_quit
        self.when_disabled = when_disabled
        self.extra_tool = extra_tool

    def decorate(self, body, headers):
        key, path, product, name = self.module.spec["id"], self.path, self.product, self.name
        ctype = headers.get("content-type", "")
        if self.extra_tool is not None and "application/json" in ctype:
            try:
                catalogue = json.loads(body)
            except ValueError:
                return body
            tools = catalogue.get("tools") if isinstance(catalogue, dict) else None
            if not isinstance(tools, list):
                return body
            if not any(isinstance(tool, dict) and tool.get("name") == self.extra_tool["name"] for tool in tools):
                tools.append(self.extra_tool)
            return json.dumps(catalogue, ensure_ascii=False).encode()
        if "text/html" in ctype:
            body = re.sub(rb'<title>.*?</title>', lambda m: ("<title>" + name + " · " + self.module.spec["name"] + "</title>").encode(), body, count=1)
            body = re.sub(rb'data-hoard-app="[^"]*"', f'data-hoard-app="{product}"'.encode(), body)
            extra = b'<link rel="stylesheet" href="/static/product-theme.css"><link rel="stylesheet" href="/static/module-shell.css">'
            body = body.replace(b"</head>", extra + b"</head>", 1)
            bar = (f'<nav class="fusion-bar" aria-label="{name}"><a href="/"><img src="/static/icon-192.png" width="28" height="28" alt="">{name}</a>'
                   f'<span>{self.module.spec["name"]}</span><a class="fusion-functions" href="/">Funciones</a></nav>').encode()
            body = re.sub(rb'(<body[^>]*>)', lambda m: m[0] + bar, body, count=1)
            body = body.replace(b'"/api/copilot/', f'"/{key}/api/copilot/'.encode()).replace(b"'/api/copilot/", f"'/{key}/api/copilot/".encode())
        if path == "manifest.webmanifest" and "json" in ctype:
            manifest = json.loads(body)
            manifest.update(name=name + " · " + self.module.spec["name"], short_name=name.split("'")[0],
                            start_url=f"/{key}/", scope=f"/{key}/")
            manifest["icons"] = [{"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png"},
                                 {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png"}]
            body = json.dumps(manifest).encode()
        if path == "sw.js":
            body = body.replace(b'const CACHE_NAME = ', f'const CACHE_NAME = "{key}-" + '.encode())
            body = body.replace(b'"/api/"', f'"/{key}/api/"'.encode()).replace(b'"/assets/"', f'"/{key}/assets/"'.encode())
            body = body.replace(b'name !== CACHE_NAME', f'name.startsWith("{key}-") && name !== CACHE_NAME'.encode())
            headers["service-worker-allowed"] = f"/{key}/"
        if key == "disk" and ("text/html" in ctype or "javascript" in ctype):
            body = re.sub(rb'([\x22\x27\x60])/(?!disk/|static/|/)(?=[a-zA-Z])', rb'\1/disk/', body)
        return body

    async def __call__(self, scope, receive, send):
        module = self.module
        task = asyncio.current_task()
        async with module.lock:
            if module.app is None or module.stopping:
                if self.when_disabled is not None:
                    return await self.when_disabled(scope, receive, send)
                return await JSONResponse({"error": "module_disabled", "module": module.spec["id"]}, status_code=409)(scope, receive, send)
            native = module.app
            module.requests[task] = self.path.endswith("/live")
        child_scope = dict(scope, path="/" + self.path, raw_path=("/" + self.path).encode(), root_path="")
        headers = [(k, v) for k, v in scope["headers"] if k not in (b"authorization", b"accept-encoding")]      # plain, so it can be read here; the shell compresses
        token_path = module.data_dir / "mcp-token"
        if token_path.exists():
            headers.append((b"authorization", b"Bearer " + token_path.read_text(encoding="utf-8").strip().encode()))
        child_scope["headers"] = headers
        start, chunks, buffered = None, [], False

        async def forward(message):
            nonlocal start, buffered
            if message["type"] == "http.response.start":
                start = dict(message)
                hdr = {k.decode().lower(): v.decode() for k, v in message.get("headers", [])}
                ctype = hdr.get("content-type", "")
                buffered = "text/html" in ctype or self.path in ("manifest.webmanifest", "sw.js") or (module.spec["id"] == "disk" and "javascript" in ctype)
                if self.extra_tool is not None and message["status"] == 200 and "application/json" in ctype:
                    buffered = True
                if "text/event-stream" in ctype:
                    module.requests[task] = True
                if hdr.get("location", "").startswith("/"):
                    start["headers"] = [(k, ("/" + module.spec["id"] + v.decode()).encode() if k.lower() == b"location" else v) for k, v in message["headers"]]
                if not buffered:
                    await send(start)
                return
            if message["type"] == "http.response.body" and buffered:
                chunks.append(message.get("body", b""))
                if not message.get("more_body", False):
                    hdr = {k.decode().lower(): v.decode() for k, v in start.get("headers", [])}
                    body = self.decorate(b"".join(chunks), hdr)
                    hdr.pop("content-length", None)
                    hdr["content-length"] = str(len(body))
                    start["headers"] = [(k.encode(), v.encode()) for k, v in hdr.items()]
                    await send(start)
                    await send({"type": "http.response.body", "body": body})
                return
            await send(message)

        try:
            await native(child_scope, receive, forward)
        finally:
            module.requests.pop(task, None)
        if module.spec["id"] == "disk" and self.path == "api/quit" and scope["method"] == "POST":
            module.desired = False
            self.on_quit()
            await module.set_enabled(False)
