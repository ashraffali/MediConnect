import asyncio
from collections import defaultdict
from typing import Any

from fastapi import WebSocket


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[str | None, set[WebSocket]] = defaultdict(set)
        self._medicine_subscriptions: dict[WebSocket, set[str]] = {}
        self._pharmacy_channels: dict[WebSocket, str] = {}
        self._administrators: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(
        self,
        websocket: WebSocket,
        user_id: str | None,
        role: str | None = None,
        pharmacy_id: str | None = None,
    ) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[user_id].add(websocket)
            self._medicine_subscriptions[websocket] = set()
            if role == "admin":
                self._administrators.add(websocket)
            if role == "pharmacy" and pharmacy_id:
                self._pharmacy_channels[websocket] = pharmacy_id

    async def subscribe_medicines(self, websocket: WebSocket, medicine_ids: list[str]) -> None:
        subscriptions = {medicine_id for medicine_id in medicine_ids[:50] if isinstance(medicine_id, str) and medicine_id}
        async with self._lock:
            if websocket in self._medicine_subscriptions:
                self._medicine_subscriptions[websocket] = subscriptions

    async def disconnect(self, websocket: WebSocket, user_id: str | None) -> None:
        async with self._lock:
            self._connections[user_id].discard(websocket)
            if not self._connections[user_id]:
                self._connections.pop(user_id, None)
            self._medicine_subscriptions.pop(websocket, None)
            self._pharmacy_channels.pop(websocket, None)
            self._administrators.discard(websocket)

    async def broadcast(
        self,
        message: dict[str, Any],
        user_id: str | None = None,
        medicine_id: str | None = None,
        pharmacy_id: str | None = None,
    ) -> None:
        async with self._lock:
            targets = [
                (connected_user, connection)
                for connected_user, sockets in self._connections.items()
                if user_id is None or connected_user == user_id
                for connection in sockets
                if (medicine_id is None and pharmacy_id is None)
                or connection in self._administrators
                or (medicine_id is not None and medicine_id in self._medicine_subscriptions.get(connection, set()))
                or (pharmacy_id is not None and pharmacy_id == self._pharmacy_channels.get(connection))
            ]
        if not targets:
            return
        results = await asyncio.gather(
            *(connection.send_json(message) for _, connection in targets),
            return_exceptions=True,
        )
        stale = [target for target, result in zip(targets, results) if isinstance(result, Exception)]
        for connected_user, connection in stale:
            await self.disconnect(connection, connected_user)


manager = ConnectionManager()