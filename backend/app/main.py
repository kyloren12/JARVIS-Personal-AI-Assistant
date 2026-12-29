"""FastAPI application entry point: API, WebSocket, auth middleware, and static frontend."""

from __future__ import annotations

import asyncio
import json
import logging
import platform
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from . import __version__
from .api import is_local_request, router
from .config import FRONTEND_DIST
from .context import AppContext
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("jarvis.main")

ALLOWED_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    ctx = AppContext()
    app.state.ctx = ctx
    loop = asyncio.get_running_loop()
    ctx.hub.bind_loop(loop)
    ctx.system_monitor.start_power_listener(ctx.thread_stop)
    ctx.background_tasks.append(asyncio.create_task(ctx.reminders.run(ctx.stop_event), name="jarvis-reminders"))
    ctx.background_tasks.append(asyncio.create_task(ctx.system_monitor.run(ctx.stop_event), name="jarvis-system"))
    logger.info("JARVIS backend %s ready on %s", __version__, platform.system())
    try:
        yield
    finally:
        await ctx.shutdown()
        logger.info("JARVIS backend stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title="JARVIS Personal AI Assistant",
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def auth_and_activity(request: Request, call_next: Any) -> Any:
        path = request.url.path
        ctx: AppContext | None = getattr(app.state, "ctx", None)
        if path.startswith("/api") and not is_local_request(request) and ctx is not None:
            # Health and one-time device pairing are the only unauthenticated remote endpoints.
            if path not in {"/api/health", "/api/devices/pair"}:
                remote_enabled = bool(ctx.settings.get()["remote"].get("enabled"))
                if not remote_enabled:
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "Remote access is disabled. Enable it on the JARVIS computer in Settings → Companion devices."},
                    )
                auth = request.headers.get("authorization", "")
                token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
                device = ctx.devices.verify_token(token) if token else None
                if not device:
                    return JSONResponse(status_code=401, content={"detail": "A valid paired-device bearer token is required."})
                request.state.device = device
        if ctx is not None and (request.method != "GET" or path == "/api/bootstrap"):
            ctx.system_monitor.mark_activity()
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        messages = []
        for err in exc.errors():
            loc = ".".join(str(x) for x in err.get("loc", []) if x != "body")
            messages.append(f"{loc or 'request'}: {err.get('msg', 'invalid value')}")
        return JSONResponse(status_code=422, content={"detail": "; ".join(messages) or "Invalid request"})

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else json.dumps(exc.detail)
        return JSONResponse(status_code=exc.status_code, content={"detail": detail}, headers=getattr(exc, "headers", None))

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled API error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": f"Internal server error: {exc}"})

    app.include_router(router)

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        ctx: AppContext = websocket.app.state.ctx
        host = ((websocket.client.host if websocket.client else "") or "").replace("::ffff:", "")
        local = host in {"127.0.0.1", "::1", "localhost", "testclient"} or host.startswith("127.")
        if not local:
            remote_enabled = bool(ctx.settings.get()["remote"].get("enabled"))
            if not remote_enabled:
                await websocket.close(code=4403)
                return
            token = websocket.query_params.get("token") or ""
            auth = websocket.headers.get("authorization", "")
            if not token and auth.lower().startswith("bearer "):
                token = auth[7:].strip()
            device = ctx.devices.verify_token(token) if token else None
            if not device:
                await websocket.close(code=4401)
                return
        await ctx.hub.connect(websocket)
        try:
            hello = await ctx.build_bootstrap()
            await websocket.send_json({"type": "hello", "data": hello})
            while True:
                raw = await websocket.receive_text()
                try:
                    message = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(message, dict) and message.get("type") == "ping":
                    await websocket.send_json({"type": "pong", "data": {}})
        except WebSocketDisconnect:
            pass
        except Exception:  # noqa: BLE001 - client disconnect or serialization error
            logger.debug("WebSocket closed with an error", exc_info=True)
        finally:
            ctx.hub.disconnect(websocket)

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_frontend(full_path: str) -> Any:
        if full_path.startswith("api") or full_path.startswith("ws"):
            raise HTTPException(status_code=404, detail="Not found")
        dist = FRONTEND_DIST
        index = dist / "index.html"
        if not index.exists():
            return JSONResponse(
                {
                    "name": "JARVIS",
                    "version": __version__,
                    "message": "Frontend build not found. Run 'npm run build' in frontend/, or use the Vite dev server at http://localhost:3000.",
                }
            )
        if full_path:
            candidate = (dist / full_path).resolve()
            try:
                candidate.relative_to(dist.resolve())
            except ValueError:
                candidate = None  # type: ignore[assignment]
            if candidate is not None and candidate.is_file():
                return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
