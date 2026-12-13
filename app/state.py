from __future__ import annotations


class StateHub:
    """Bağlı duvar kağıdı istemcilerine durum yayını yapar."""

    def __init__(self) -> None:
        self._clients: set = set()

    async def add(self, websocket) -> None:
        self._clients.add(websocket)

    def discard(self, websocket) -> None:
        self._clients.discard(websocket)

    @property
    def count(self) -> int:
        return len(self._clients)

    async def broadcast(self, payload: dict) -> None:
        if not self._clients:
            return
        dead = []
        for websocket in list(self._clients):
            try:
                await websocket.send_json(payload)
            except Exception:
                dead.append(websocket)
        for websocket in dead:
            self._clients.discard(websocket)
