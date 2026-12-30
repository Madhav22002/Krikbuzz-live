import asyncio
import logging
import os

import httpx

logger = logging.getLogger(__name__)
KEEPALIVE_SECONDS = 8 * 60


async def keep_render_awake() -> None:
    base = (os.environ.get("RENDER_EXTERNAL_URL") or "").rstrip("/")
    if not base:
        return
    url = f"{base}/api/health"
    while True:
        await asyncio.sleep(KEEPALIVE_SECONDS)
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                await client.get(url)
        except Exception:
            logger.info("Render keep-alive request did not complete")
