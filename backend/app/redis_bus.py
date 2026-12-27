import asyncio
import json
import logging
import uuid
from typing import Any

from app.config import get_settings

logger = logging.getLogger(__name__)

CHANNEL = "krikbuzz:events"
NODE_ID = uuid.uuid4().hex


class RedisBus:
    def __init__(self) -> None:
        self._pub: Any = None
        self._sub: Any = None
        self._task: asyncio.Task | None = None
        self.enabled = False

    async def start(self) -> None:
        try:
            import redis.asyncio as redis

            client = redis.from_url(get_settings().redis_url, decode_responses=True)
            await client.ping()
            pubsub = client.pubsub()
            await pubsub.subscribe(CHANNEL)
            self._pub = client
            self._sub = pubsub
            self.enabled = True
            self._task = asyncio.create_task(self._listen())
        except Exception:
            logger.warning("Redis pub/sub is unavailable; WebSocket fan-out stays in-process")
            self.enabled = False

    async def stop(self) -> None:
        self.enabled = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self._sub is not None:
            try:
                await self._sub.unsubscribe(CHANNEL)
                await self._sub.aclose()
            except Exception:
                pass
            self._sub = None
        if self._pub is not None:
            try:
                await self._pub.aclose()
            except Exception:
                pass
            self._pub = None

    async def publish(self, match_id: str, message: dict) -> None:
        if not self.enabled or self._pub is None:
            return
        payload = json.dumps({"origin": NODE_ID, "match_id": match_id, "message": message})
        try:
            await self._pub.publish(CHANNEL, payload)
        except Exception:
            logger.exception("Could not publish WebSocket event to Redis")

    async def _listen(self) -> None:
        from app.ws_hub import hub

        while self.enabled and self._sub is not None:
            try:
                incoming = await self._sub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Redis subscriber failed; retrying")
                await asyncio.sleep(1)
                continue
            if not incoming or incoming.get("type") != "message":
                continue
            try:
                payload = json.loads(incoming.get("data") or "")
            except (TypeError, json.JSONDecodeError):
                continue
            if payload.get("origin") == NODE_ID:
                continue
            match_id = payload.get("match_id")
            message = payload.get("message")
            if isinstance(match_id, str) and isinstance(message, dict):
                await hub.broadcast_local(match_id, message)


bus = RedisBus()
