"""FastAPI application factory: request guard, API routers, PWA files, static SPA."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from . import __version__
from .api import ROUTERS, make_agent_router
from .config import Config
from .services import Services
from funes_hoard.hoard_link.guard import install_guard
from funes_hoard.hoard_link.service import install_error_handlers, install_spa

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(config: Config | None = None, link_provider=None, emit=None, proposals=None) -> FastAPI:
    """`link_provider` returns the host app's Hoard Link, used to write meeting minutes; `emit` overrides family.emit (tests);
    `proposals` keeps apart what an agent wants to change (`meeting_changes.make_proposals`)."""
    config = config or Config.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        services = Services(config, link_provider=link_provider, emit=emit)
        app.state.services = services
        await asyncio.to_thread(services.start)
        logging.getLogger("funes_hoard.audio_memory").info("Funes audio %s — data in %s", __version__, config.data_dir)
        try:
            yield
        finally:
            await asyncio.to_thread(services.stop)

    app = FastAPI(title="Funes Audio", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.config = config
    # This module runs inside Funes and shares its family bus identity.

    install_guard(app, port_getter=lambda: config.port, allowed_env="SCRIBE_ALLOWED_HOSTS", allowed_hosts=config.allowed_hosts)
    install_error_handlers(app)

    for router in ROUTERS:
        app.include_router(router)
    app.include_router(make_agent_router(proposals))
    app.state.proposals = proposals

    install_spa(app, STATIC_DIR)

    return app
