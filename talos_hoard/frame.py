"""The bar and the look every Talos page shares, whatever engine draws the page."""
from __future__ import annotations

import re
from html import escape

ORDER = ("audio", "activity", "screen", "clipboard", "services", "disk")
ENGLISH = {"audio": "Audio", "activity": "Activity", "screen": "Screen", "clipboard": "Clipboard", "services": "Services", "disk": "Disk"}
PAGES = (("/static/analysis.html", "Reuniones y procedimientos", "Meetings and procedures"),
         ("/static/follow-up.html", "Seguimiento de reuniones", "Meeting follow-up"),
         ("/static/knowledge.html", "Memoria central", "Central memory"),
         ("/", "Funciones", "Features"))
INLINE = ("/static/analysis.html", "/static/knowledge.html", "/")
ICON = ('<svg class="h-ic" viewBox="0 0 16 16" aria-hidden="true"><path d="{}"/></svg>').format
SEARCH, MORE = "M7 2.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9ZM10.4 10.4l3.1 3.1", "M3.5 8h.01M8 8h.01M12.5 8h.01"
STYLE = b'<link rel="stylesheet" href="/static/hoard-theme.css"><link rel="stylesheet" href="/static/frame.css">'
GESTURES = b'<script type="module" src="/api/family/gestures.js"></script>'


def bar(modules, current="", *, name="Talos") -> str:
    """``modules``: ``[{id, name, enabled}]``; ``current``: a module id or the address of one of ``PAGES``."""
    by_id = {m["id"]: m for m in modules}
    tabs = []
    for key in [k for k in ORDER if k in by_id] + [k for k in by_id if k not in ORDER]:
        module = by_id[key]
        on = module.get("enabled")
        tabs.append(f'<a href="{"/" + key + "/" if on else "/#" + key}"{" aria-current=page" if key == current else ""}{"" if on else " data-off"}'
                    f' data-es="{escape(module["name"])}" data-en="{escape(ENGLISH.get(key, module["name"]))}">{escape(module["name"])}</a>')

    def link(href, es, en, extra):
        here = " aria-current=page" if href == current else ""
        return f'<a class="{extra}" href="{href}"{here} data-es="{es}" data-en="{en}">{es}</a>'

    wide = "".join(link(*page, "h-btn h-btn-0 t-ancho") for page in PAGES if page[0] in INLINE)
    menu = "".join(link(*page, "h-fila") for page in PAGES)
    return (f'<nav class="fusion-bar h-barra h-arriba h" aria-label="{escape(name)}">'
            f'<a class="t-marca" href="/" title="Talos"><span class="h-canal"></span><span>Talos</span></a>'
            f'<div class="t-mods">{"".join(tabs)}</div>'
            f'<button type="button" class="h-btn t-hacer" data-t="do" aria-label="Buscar o hacer">{ICON(SEARCH)}'
            f'<span data-en="Find or do">Buscar o hacer</span><kbd class="h-tecl">Ctrl K</kbd></button>{wide}'
            f'<details class="t-mas"><summary class="h-btn h-btn-0 h-btn-i" aria-label="Más">{ICON(MORE)}</summary>'
            f'<div class="h-suelto">{menu}<hr><button type="button" class="h-fila" data-t="theme"></button>'
            f'<button type="button" class="h-fila" data-t="lang"></button></div></details></nav><script src="/static/frame.js"></script>')


def frame(body: bytes, modules, current="", *, name="Talos", title="") -> bytes:
    """Put the bar, the shared look and the common gestures in one HTML page."""
    if title:
        body = re.sub(rb"<title>.*?</title>", lambda _: f"<title>{escape(title)}</title>".encode(), body, count=1, flags=re.S)
    body = re.sub(rb'data-hoard-app="[^"]*"', b'data-hoard-app="talos"', body, count=1)
    body = body.replace(b"</head>", STYLE + b"</head>", 1)
    body = re.sub(rb"<body([^>]*)>", lambda m: b'<body class="h"' + re.sub(rb'\s*class="[^"]*"', b"", m[1]) + b">" + bar(modules, current, name=name).encode(), body, count=1)
    if b"/api/family/gestures.js" not in body:
        body = body.replace(b"</body>", GESTURES + b"</body>", 1)
    return body
