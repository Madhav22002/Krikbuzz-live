import asyncio
from collections import defaultdict

from fastapi import WebSocket
from starlette.websockets import WebSocketDisconnect, WebSocketState


class ClientSession:
    def __init__(self, websocket: WebSocket) -> None:
        self.websocket = websocket
        self.lock = asyncio.Lock()
        self.replaying = True
        self.buffer: list[dict] = []
        self.last_seq = 0
        self.closed = False

    async def send(self, message: dict) -> None:
        if self.closed:
            return
        async with self.lock:
            if self.websocket.client_state != WebSocketState.CONNECTED:
                self.closed = True
                return
            try:
                await self.websocket.send_json(message)
            except Exception:
                self.closed = True


class MatchHub:
    def __init__(self) -> None:
        self._matches: dict[str, set[ClientSession]] = defaultdict(set)
        self._guard = asyncio.Lock()
        self.loop: asyncio.AbstractEventLoop | None = None
        self._heartbeat_task: asyncio.Task | None = None

    def bind_loop(self) -> None:
        self.loop = asyncio.get_running_loop()
        if self._heartbeat_task is None or self._heartbeat_task.done():
            self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

    async def shutdown(self) -> None:
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass
            self._heartbeat_task = None
        async with self._guard:
            sessions = [session for group in self._matches.values() for session in group]
            self._matches.clear()
        for session in sessions:
            session.closed = True
            try:
                await session.websocket.close()
            except Exception:
                pass

    async def add(self, match_id: str, session: ClientSession) -> None:
        async with self._guard:
            self._matches[match_id].add(session)

    async def remove(self, match_id: str, session: ClientSession) -> None:
        session.closed = True
        async with self._guard:
            self._matches[match_id].discard(session)

    async def broadcast(self, match_id: str, message: dict) -> None:
        await self.broadcast_local(match_id, message)
        from app.redis_bus import bus

        await bus.publish(match_id, message)

    async def broadcast_local(self, match_id: str, message: dict) -> None:
        async with self._guard:
            sessions = list(self._matches.get(match_id, set()))
        stale: list[ClientSession] = []
        for session in sessions:
            if session.closed:
                stale.append(session)
                continue
            async with session.lock:
                if session.replaying and message.get("type") != "ping":
                    session.buffer.append(message)
                    continue
                if message.get("type") == "ball" and int(message.get("seq", 0)) <= session.last_seq:
                    continue
            await session.send(message)
            if message.get("type") == "ball":
                session.last_seq = int(message["seq"])
            if session.closed:
                stale.append(session)
        for session in stale:
            await self.remove(match_id, session)

    def publish(self, match_id: str, message: dict) -> None:
        if self.loop is None:
            return
        asyncio.run_coroutine_threadsafe(self.broadcast(match_id, message), self.loop)

    async def replay_and_go_live(self, session: ClientSession, missed: list[dict]) -> None:
        for message in missed:
            await session.send(message)
            session.last_seq = int(message["seq"])
        async with session.lock:
            buffered_balls = sorted(
                [item for item in session.buffer if item.get("type") == "ball"],
                key=lambda item: int(item.get("seq", 0)),
            )
            buffered_other = [item for item in session.buffer if item.get("type") != "ball"]
            session.buffer = []
            session.replaying = False
        for message in buffered_balls:
            seq = int(message.get("seq", 0))
            if seq <= session.last_seq:
                continue
            await session.send(message)
            session.last_seq = seq
        for message in buffered_other:
            await session.send(message)

    async def _heartbeat_loop(self) -> None:
        while True:
            await asyncio.sleep(20)
            async with self._guard:
                items = [(match_id, list(sessions)) for match_id, sessions in self._matches.items()]
            for match_id, sessions in items:
                for session in sessions:
                    await session.send({"type": "ping"})
                    if session.closed:
                        await self.remove(match_id, session)

    async def listen(self, session: ClientSession) -> None:
        try:
            while not session.closed:
                message = await session.websocket.receive_json()
                if isinstance(message, dict) and message.get("type") == "pong":
                    continue
        except (WebSocketDisconnect, RuntimeError, ValueError):
            session.closed = True


hub = MatchHub()
