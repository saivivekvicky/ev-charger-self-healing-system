"""Realtime event delivery for alert and notification WebSocket updates."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Iterable

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class RealtimeEventService:
    """Manage WebSocket clients and broadcast structured events safely."""

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()
        self._lock = asyncio.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None

    def set_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections.add(websocket)
        logger.info("WebSocket connected clients=%s", len(self._connections))

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections.discard(websocket)
        logger.info("WebSocket disconnected clients=%s", len(self._connections))

    def broadcast_from_sync(self, payload: dict[str, object]) -> None:
        if self._loop is None or self._loop.is_closed():
            return

        coroutine = self._broadcast(payload)
        try:
            asyncio.run_coroutine_threadsafe(coroutine, self._loop)
        except RuntimeError:
            coroutine.close()

    async def _broadcast(self, payload: dict[str, object]) -> None:
        async with self._lock:
            connections: Iterable[WebSocket] = tuple(self._connections)

        if not connections:
            return

        dead: list[WebSocket] = []
        message = json.dumps(payload, default=str)

        for socket in connections:
            try:
                await socket.send_text(message)
            except Exception:
                dead.append(socket)

        if dead:
            async with self._lock:
                for socket in dead:
                    self._connections.discard(socket)


_REALTIME_EVENT_SERVICE = RealtimeEventService()


def get_realtime_event_service() -> RealtimeEventService:
    return _REALTIME_EVENT_SERVICE
