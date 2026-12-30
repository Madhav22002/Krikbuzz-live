import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.db import SessionLocal
from app.keepalive import keep_render_awake
from app.redis_bus import bus
from app.routers import admin, auth, health, matches, push, ws
from app.seed import seed_data
from app.simulator import simulator
from app.ws_hub import hub


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db = SessionLocal()
    try:
        seed_data(db)
    finally:
        db.close()
    hub.bind_loop()
    await bus.start()
    simulator.start()
    keep_task = asyncio.create_task(keep_render_awake())
    try:
        yield
    finally:
        keep_task.cancel()
        try:
            await keep_task
        except asyncio.CancelledError:
            pass
        await simulator.stop()
        await bus.stop()
        await hub.shutdown()


settings = get_settings()
app = FastAPI(title="Krikbuzz Live", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=settings.cors_origin_regex or None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def validation_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": exc.errors()})


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(matches.router)
app.include_router(admin.router)
app.include_router(push.router)
app.include_router(ws.router)
