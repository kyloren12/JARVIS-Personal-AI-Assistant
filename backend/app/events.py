"""Real-time WebSocket hub. Thread-safe publish for background workers."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger("jarvis.events")


class EventHub:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = asyncio.Lock()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._clients.add(websocket)
        logger.info("WebSocket connected (%d clients)", len(self._clients))

    def disconnect(self, websocket: WebSocket) -> None:
        self._clients.discard(websocket)

    @property
    def client_count(self) -> int:
        return len(self._clients)

    def publish(self, event_type: str, data: Any) -> None:
        """Publish a frame from any thread."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            if not loop.is_running():
                return
            asyncio.run_coroutine_threadsafe(self._broadcast(event_type, data), loop)
        except RuntimeError:
            pass

    def publish_threadsafe(self, event_type: str, data: Any) -> None:
        self.publish(event_type, data)

    async def _broadcast(self, event_type: str, data: Any) -> None:
        if not self._clients:
            return
        try:
            text = json.dumps({"type": event_type, "data": data}, default=str)
        except (TypeError, ValueError):
            return
        dead: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await asyncio.wait_for(ws.send_text(text), timeout=3.0)
            except Exception:  # noqa: BLE001 - dead socket, drop it
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)
