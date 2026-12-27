import time
import uuid
from collections import defaultdict, deque

from app.config import get_settings

_memory: dict[str, deque[float]] = defaultdict(deque)
_redis = None


def _redis_client():
    global _redis
    if _redis is False:
        return None
    if _redis is not None:
        return _redis
    try:
        import redis

        client = redis.Redis.from_url(get_settings().redis_url, decode_responses=True)
        client.ping()
        _redis = client
        return _redis
    except Exception:
        _redis = False
        return None


def allow_chat(user_id: str, limit: int = 5, window_seconds: int = 10) -> bool:
    now = time.time()
    client = _redis_client()
    key = f"chat:{user_id}"
    if client is not None:
        client.zremrangebyscore(key, 0, now - window_seconds)
        if int(client.zcard(key)) >= limit:
            return False
        client.zadd(key, {str(uuid.uuid4()): now})
        client.expire(key, window_seconds)
        return True

    bucket = _memory[key]
    while bucket and now - bucket[0] > window_seconds:
        bucket.popleft()
    if len(bucket) >= limit:
        return False
    bucket.append(now)
    return True
