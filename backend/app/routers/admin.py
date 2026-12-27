import uuid

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require_admin
from app.events import on_ball_committed, on_match_updated
from app.models import ChatMessage, Match, Prediction, User
from app.predictions import score_completed_overs
from app.schemas import (
    AdminChatDeleteResponse,
    AdminPredictionRow,
    AdminPredictionsResponse,
    AdminStatusOut,
    AdminTimeoutRequest,
    AdminUserOut,
    AdminUsersResponse,
    BallOut,
    BallsResponse,
    SimulateResponse,
)
from app.serialize import ball_to_out, load_match_balls
from app.simulator import LIVE_MATCH_ID, deliver_next_ball, deliver_rest_of_over, simulator, start_next_match
from app.ws_hub import hub

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _require_match(db: Session, match_id: str) -> Match:
    match = db.get(Match, match_id)
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
    return match


def _user_out(row: User) -> AdminUserOut:
    return AdminUserOut(
        id=row.id,
        email=row.email,
        name=row.name,
        role=row.role,
        banned=row.banned,
        timeout_until=row.timeout_until,
    )


def _require_fan(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user.role != "FAN":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only fans can be banned or timed out")
    return user


def _status_payload(db: Session) -> AdminStatusOut:
    match = _require_match(db, LIVE_MATCH_ID)
    return AdminStatusOut(
        simulator_running=simulator.running,
        simulator_paused=simulator.paused,
        match_id=match.id,
        match_status=match.status,
    )


@router.get("/status", response_model=AdminStatusOut)
def admin_status(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> AdminStatusOut:
    return _status_payload(db)


@router.post("/simulator/pause", response_model=AdminStatusOut)
async def pause_simulator(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> AdminStatusOut:
    simulator.pause()
    await hub.broadcast(LIVE_MATCH_ID, {"type": "feed", "paused": True})
    return _status_payload(db)


@router.post("/simulator/resume", response_model=AdminStatusOut)
async def resume_simulator(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> AdminStatusOut:
    simulator.resume()
    await hub.broadcast(LIVE_MATCH_ID, {"type": "feed", "paused": False})
    return _status_payload(db)


@router.post("/simulator/ball", response_model=BallOut)
async def bowl_next_ball(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> BallOut:
    match = _require_match(db, LIVE_MATCH_ID)
    if match.status == "completed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Match already completed")
    ball = deliver_next_ball(db, LIVE_MATCH_ID)
    if ball is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No ball to deliver")
    seq = ball.seq
    balls = load_match_balls(db, LIVE_MATCH_ID)
    payload = ball_to_out(ball, balls)
    current = db.get(Match, LIVE_MATCH_ID)
    finished = current is not None and current.status == "completed"
    await on_ball_committed(LIVE_MATCH_ID, seq)
    if finished:
        await on_match_updated(LIVE_MATCH_ID)
    return payload


@router.post("/simulator/over", response_model=BallsResponse)
async def bowl_rest_of_over(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> BallsResponse:
    match = _require_match(db, LIVE_MATCH_ID)
    if match.status == "completed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Match already completed")
    delivered = deliver_rest_of_over(db, LIVE_MATCH_ID)
    if not delivered:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No ball to deliver")
    balls = load_match_balls(db, LIVE_MATCH_ID)
    current = db.get(Match, LIVE_MATCH_ID)
    finished = current is not None and current.status == "completed"
    for ball in delivered:
        await on_ball_committed(LIVE_MATCH_ID, ball.seq)
    if finished:
        await on_match_updated(LIVE_MATCH_ID)
    return BallsResponse(balls=[ball_to_out(ball, balls) for ball in delivered])


@router.post("/matches/{match_id}/advance", response_model=SimulateResponse)
async def advance_match(
    match_id: str,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> SimulateResponse:
    match = _require_match(db, match_id)
    if match.status != "completed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Match is still live")
    started = start_next_match(db, match_id)
    if not started:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Could not start the next match")
    await on_match_updated(match_id)
    return SimulateResponse(status="started", match_id=match_id)


@router.get("/users", response_model=AdminUsersResponse)
def list_users(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> AdminUsersResponse:
    rows = db.scalars(select(User).order_by(User.role, User.name, User.email)).all()
    return AdminUsersResponse(
        users=[_user_out(row) for row in rows]
    )


@router.post("/users/{user_id}/ban", response_model=AdminUserOut)
def ban_user(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> AdminUserOut:
    user = _require_fan(db, user_id)
    user.banned = True
    user.timeout_until = None
    db.commit()
    db.refresh(user)
    return _user_out(user)


@router.post("/users/{user_id}/timeout", response_model=AdminUserOut)
def timeout_user(
    user_id: uuid.UUID,
    body: AdminTimeoutRequest,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> AdminUserOut:
    user = _require_fan(db, user_id)
    if user.banned:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Fan is already banned")
    user.timeout_until = datetime.now(timezone.utc) + timedelta(minutes=body.minutes)
    db.commit()
    db.refresh(user)
    return _user_out(user)


@router.post("/users/{user_id}/restore", response_model=AdminUserOut)
def restore_user(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> AdminUserOut:
    user = _require_fan(db, user_id)
    user.banned = False
    user.timeout_until = None
    db.commit()
    db.refresh(user)
    return _user_out(user)


@router.get("/matches/{match_id}/predictions", response_model=AdminPredictionsResponse)
def list_all_predictions(
    match_id: str,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> AdminPredictionsResponse:
    _require_match(db, match_id)
    score_completed_overs(db, match_id)
    rows = db.execute(
        select(Prediction, User.name)
        .join(User, User.id == Prediction.user_id)
        .where(Prediction.match_id == match_id)
        .order_by(Prediction.cycle, Prediction.innings, Prediction.over_number, User.name)
    ).all()
    return AdminPredictionsResponse(
        predictions=[
            AdminPredictionRow(
                user_id=str(prediction.user_id),
                name=name,
                cycle=prediction.cycle,
                innings=prediction.innings,
                over=prediction.over_number,
                bucket=prediction.bucket,
                points=prediction.points,
            )
            for prediction, name in rows
        ]
    )


@router.delete("/matches/{match_id}/chat/{message_id}", response_model=AdminChatDeleteResponse)
async def delete_chat_message(
    match_id: str,
    message_id: uuid.UUID,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> AdminChatDeleteResponse:
    _require_match(db, match_id)
    message = db.get(ChatMessage, message_id)
    if message is None or message.match_id != match_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found")
    db.delete(message)
    db.commit()
    await hub.broadcast(match_id, {"type": "chat_delete", "id": str(message_id)})
    return AdminChatDeleteResponse(status="deleted", id=str(message_id))
