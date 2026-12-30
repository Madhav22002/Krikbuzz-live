from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.db import SessionLocal
from app.models import Match
from app.serialize import balls_for_current_cycle, balls_to_messages, load_scorecard_balls
from app.ws_hub import ClientSession, hub

router = APIRouter()


@router.websocket("/ws")
async def match_feed(
    websocket: WebSocket,
    matchId: str = Query(...),
    since: int = Query(default=0),
) -> None:
    await websocket.accept()
    db = SessionLocal()
    try:
        match = db.get(Match, matchId)
    finally:
        db.close()
    if match is None:
        await websocket.send_json({"type": "error", "detail": "Match not found"})
        await websocket.close()
        return

    session = ClientSession(websocket)
    session.last_seq = since
    await hub.add(matchId, session)
    db = SessionLocal()
    try:
        match = db.get(Match, matchId)
        balls = balls_for_current_cycle(match, load_scorecard_balls(db, match)) if match is not None else []
        missed = balls_to_messages(balls, since)
    finally:
        db.close()
    try:
        await hub.replay_and_go_live(session, missed)
        await hub.listen(session)
    except WebSocketDisconnect:
        pass
    finally:
        await hub.remove(matchId, session)
