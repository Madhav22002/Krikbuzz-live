import asyncio

from sqlalchemy import func, select

from app.commentary import generate_commentary
from app.db import SessionLocal
from app.models import Ball, Match, Prediction, User
from app.predictions import score_completed_overs
from app.push import notify_wicket
from app.llm import complete
from app.scoring import current_score
from app.serialize import ball_to_message, load_match_balls
from app.summary import prepare_innings_summary, store_innings_summary, summary_payload
from app.ws_hub import hub


async def on_ball_committed(match_id: str, seq: int) -> None:
    db = SessionLocal()
    try:
        balls = load_match_balls(db, match_id)
        ball = next((item for item in balls if item.seq == seq), None)
        if ball is None:
            return
        message = ball_to_message(ball, balls)
        score_completed_overs(db, match_id)
    finally:
        db.close()

    await hub.broadcast(match_id, message)
    if message.get("wicket"):
        asyncio.create_task(notify_wicket(match_id, message))
    asyncio.create_task(_publish_commentary(match_id, seq))
    asyncio.create_task(_publish_innings_summary(match_id))
    await _publish_leaderboard(match_id)


async def _publish_commentary(match_id: str, seq: int) -> None:
    db = SessionLocal()
    ball = None
    try:
        ball = db.scalar(select(Ball).where(Ball.match_id == match_id, Ball.seq == seq))
        if ball is None:
            return
        db.expunge(ball)
    finally:
        db.close()
    if ball is None:
        return
    text = await generate_commentary(ball)
    db = SessionLocal()
    try:
        stored = db.scalar(select(Ball).where(Ball.match_id == match_id, Ball.seq == seq))
        if stored is None:
            return
        stored.commentary = text
        db.commit()
    finally:
        db.close()
    if text:
        await hub.broadcast(match_id, {"type": "commentary", "seq": seq, "text": text})


async def _publish_innings_summary(match_id: str) -> None:
    db = SessionLocal()
    draft = None
    try:
        match = db.get(Match, match_id)
        if match is None:
            return
        draft = prepare_innings_summary(db, match)
    finally:
        db.close()
    if draft is None:
        return
    generated = await complete(draft.prompt)
    summary = generated.splitlines()[0][:500] if generated else draft.summary
    db = SessionLocal()
    payload = None
    try:
        row = store_innings_summary(db, draft, summary)
        if row is not None:
            payload = summary_payload(row)
    finally:
        db.close()
    if payload:
        await hub.broadcast(match_id, payload)


async def _publish_leaderboard(match_id: str) -> None:
    db = SessionLocal()
    try:
        rows = db.execute(
            select(User.id, User.name, func.coalesce(func.sum(Prediction.points), 0))
            .join(Prediction, Prediction.user_id == User.id)
            .where(Prediction.match_id == match_id)
            .group_by(User.id, User.name)
            .order_by(func.coalesce(func.sum(Prediction.points), 0).desc(), User.name)
        ).all()
        leaderboard = [
            {"user_id": str(user_id), "name": name, "points": int(points or 0)}
            for user_id, name, points in rows
        ]
    finally:
        db.close()
    await hub.broadcast(match_id, {"type": "leaderboard", "leaderboard": leaderboard})


async def on_match_updated(match_id: str) -> None:
    from app.simulator import simulator

    db = SessionLocal()
    try:
        match = db.get(Match, match_id)
        if match is None:
            return
        balls = load_match_balls(db, match_id)
        score = current_score(balls, match.cycle)
        message = {
            "type": "match",
            "id": match.id,
            "name": match.name,
            "format": match.format,
            "status": match.status,
            "cycle": match.cycle,
            "team_a": match.team_a,
            "team_b": match.team_b,
            "innings": score.innings,
            "runs": score.runs,
            "wickets": score.wickets,
            "overs": score.overs,
            "run_rate": score.run_rate,
            "result": match.result,
            "winner": match.winner,
            "stage": match.stage,
            "feed_paused": simulator.paused,
        }
        result_text = match.result
        status = match.status
    finally:
        db.close()
    await hub.broadcast(match_id, message)
    if status == "completed" and result_text:
        await hub.broadcast(match_id, {"type": "result", "text": result_text, "winner": message["winner"]})
