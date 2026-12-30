from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ask import answer_question, answer_spoken_question
from app.db import get_db
from app.deps import get_current_user, require_admin
from app.models import Ball, ChatMessage, InningsSummary, Match, Prediction, User
from app.moderation import is_abusive
from app.predictions import BUCKETS, open_prediction_slot, score_completed_overs
from app.rate_limit import allow_chat
from app.schemas import (
    AskRequest,
    AskResponse,
    AskVoiceRequest,
    AskVoiceResponse,
    BallsResponse,
    ChatOut,
    ChatRequest,
    InningsSummariesResponse,
    InningsSummaryOut,
    LeaderboardResponse,
    LeaderboardRow,
    MatchOut,
    PredictionHistoryResponse,
    PredictionHistoryRow,
    PredictionOut,
    PredictionRequest,
    SimulateResponse,
)
from app.scoring import current_score
from app.serialize import LIVE_MATCH_ID as SCORECARD_LIVE_ID
from app.serialize import (
    balls_for_current_cycle,
    balls_to_out,
    load_match_balls,
    load_scorecard_balls,
    resolve_played_cycle,
    scorecard_cycle,
)
from app.simulator import LIVE_MATCH_ID, simulator
from app.ws_hub import hub

router = APIRouter(prefix="/api/matches", tags=["matches"])


def _to_match_out(
    db: Session,
    match: Match,
    demo_balls: list[Ball] | None = None,
    demo: Match | None = None,
) -> MatchOut:
    balls = load_scorecard_balls(db, match, demo_balls=demo_balls, demo=demo)
    cycle = scorecard_cycle(db, match, balls, demo_balls=demo_balls, demo=demo)
    score = current_score(balls, cycle)
    return MatchOut(
        id=match.id,
        name=match.name,
        format=match.format,
        status=match.status,
        cycle=cycle,
        team_a=match.team_a,
        team_b=match.team_b,
        innings=score.innings,
        runs=score.runs,
        wickets=score.wickets,
        overs=score.overs,
        run_rate=score.run_rate,
        result=match.result,
        winner=match.winner,
        stage=match.stage,
        feed_paused=match.id == LIVE_MATCH_ID and simulator.paused,
    )


def _require_match(db: Session, match_id: str) -> Match:
    match = db.get(Match, match_id)
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
    return match


@router.get("", response_model=list[MatchOut])
def list_matches(
    db: Session = Depends(get_db),
) -> list[MatchOut]:
    matches = list(db.scalars(select(Match)).all())
    status_order = {"live": 0, "completed": 1, "scheduled": 2}
    matches.sort(key=lambda match: (status_order.get(match.status, 9), match.id != "demo", match.id))
    demo = next((match for match in matches if match.id == LIVE_MATCH_ID), None)
    demo_balls = load_match_balls(db, LIVE_MATCH_ID)
    return [_to_match_out(db, match, demo_balls=demo_balls, demo=demo) for match in matches]


@router.get("/{match_id}/innings-summaries", response_model=InningsSummariesResponse)
def list_innings_summaries(
    match_id: str,
    db: Session = Depends(get_db),
) -> InningsSummariesResponse:
    match = _require_match(db, match_id)
    rows = list(
        db.scalars(
            select(InningsSummary)
            .where(InningsSummary.match_id == match_id)
            .order_by(InningsSummary.cycle, InningsSummary.innings)
        ).all()
    )
    if not rows and match_id != SCORECARD_LIVE_ID:
        played = resolve_played_cycle(db, match)
        if played is not None:
            rows = list(
                db.scalars(
                    select(InningsSummary)
                    .where(InningsSummary.match_id == SCORECARD_LIVE_ID, InningsSummary.cycle == played)
                    .order_by(InningsSummary.innings)
                ).all()
            )
    return InningsSummariesResponse(
        summaries=[
            InningsSummaryOut(
                cycle=row.cycle,
                innings=row.innings,
                summary=row.summary,
                highlights=[row.highlight_one, row.highlight_two, row.highlight_three],
            )
            for row in rows
        ]
    )


@router.get("/{match_id}/balls", response_model=BallsResponse)
def list_balls(
    match_id: str,
    since: int = Query(default=0),
    db: Session = Depends(get_db),
) -> BallsResponse:
    match = _require_match(db, match_id)
    all_balls = balls_for_current_cycle(match, load_scorecard_balls(db, match))
    return BallsResponse(balls=balls_to_out(all_balls, since))


@router.post("/{match_id}/simulate", response_model=SimulateResponse)
def simulate_match(
    match_id: str,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> SimulateResponse:
    match = _require_match(db, match_id)
    simulator.resume()
    return SimulateResponse(status="running", match_id=match.id)


@router.post("/{match_id}/predictions", response_model=PredictionOut)
def create_prediction(
    match_id: str,
    body: PredictionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PredictionOut:
    match = _require_match(db, match_id)
    if match.status == "completed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Prediction locked")
    if body.bucket not in BUCKETS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid bucket")

    cycle, open_innings, open_over = open_prediction_slot(db, match)
    if body.innings != open_innings or body.over != open_over:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Prediction locked")

    existing = db.scalar(
        select(Prediction).where(
            Prediction.match_id == match_id,
            Prediction.user_id == user.id,
            Prediction.cycle == cycle,
            Prediction.innings == body.innings,
            Prediction.over_number == body.over,
        )
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Already predicted this over")

    prediction = Prediction(
        match_id=match_id,
        user_id=user.id,
        cycle=cycle,
        innings=body.innings,
        over_number=body.over,
        bucket=body.bucket,
    )
    db.add(prediction)
    db.commit()
    db.refresh(prediction)
    return PredictionOut(
        innings=prediction.innings,
        over=prediction.over_number,
        bucket=prediction.bucket,
        points=prediction.points,
    )


@router.get("/{match_id}/predictions", response_model=PredictionHistoryResponse)
def list_predictions(
    match_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PredictionHistoryResponse:
    _require_match(db, match_id)
    score_completed_overs(db, match_id)
    rows = db.scalars(
        select(Prediction)
        .where(Prediction.match_id == match_id, Prediction.user_id == user.id)
        .order_by(Prediction.cycle, Prediction.innings, Prediction.over_number, Prediction.created_at)
    ).all()
    return PredictionHistoryResponse(
        predictions=[
            PredictionHistoryRow(
                cycle=row.cycle,
                innings=row.innings,
                over=row.over_number,
                bucket=row.bucket,
                points=row.points,
            )
            for row in rows
        ]
    )


@router.get("/{match_id}/leaderboard", response_model=LeaderboardResponse)
def leaderboard(
    match_id: str,
    db: Session = Depends(get_db),
) -> LeaderboardResponse:
    _require_match(db, match_id)
    rows = db.execute(
        select(User.id, User.name, func.coalesce(func.sum(Prediction.points), 0))
        .join(Prediction, Prediction.user_id == User.id)
        .where(Prediction.match_id == match_id)
        .group_by(User.id, User.name)
        .order_by(func.coalesce(func.sum(Prediction.points), 0).desc(), User.name)
    ).all()
    return LeaderboardResponse(
        leaderboard=[
            LeaderboardRow(user_id=str(user_id), name=name, points=int(points or 0))
            for user_id, name, points in rows
        ]
    )


@router.post("/{match_id}/chat", response_model=ChatOut)
async def post_chat(
    match_id: str,
    body: ChatRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ChatOut:
    _require_match(db, match_id)
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty message")
    if not allow_chat(str(user.id)):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded")
    if await is_abusive(text):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Message blocked")

    message = ChatMessage(match_id=match_id, user_id=user.id, text=text)
    db.add(message)
    db.commit()
    db.refresh(message)
    payload = ChatOut(id=str(message.id), user=user.name, text=message.text)
    await hub.broadcast(match_id, {"type": "chat", **payload.model_dump()})
    return payload


@router.get("/{match_id}/chat", response_model=list[ChatOut])
def list_chat(
    match_id: str,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[ChatOut]:
    _require_match(db, match_id)
    rows = db.scalars(
        select(ChatMessage).where(ChatMessage.match_id == match_id).order_by(ChatMessage.created_at)
    ).all()
    out: list[ChatOut] = []
    for row in rows:
        author = db.get(User, row.user_id)
        out.append(ChatOut(id=str(row.id), user=author.name if author else "Fan", text=row.text))
    return out


@router.post("/{match_id}/ask", response_model=AskResponse)
async def ask_match(
    match_id: str,
    body: AskRequest,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> AskResponse:
    match = _require_match(db, match_id)
    answer = await answer_question(db, match, body.question)
    return AskResponse(answer=answer)


@router.post("/{match_id}/ask/voice", response_model=AskVoiceResponse)
async def ask_match_voice(
    match_id: str,
    body: AskVoiceRequest,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> AskVoiceResponse:
    match = _require_match(db, match_id)
    spoken = await answer_spoken_question(db, match, body.audio_base64, body.mime_type)
    if spoken is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Voice answers are unavailable right now",
        )
    question, answer = spoken
    return AskVoiceResponse(question=question, answer=answer)
