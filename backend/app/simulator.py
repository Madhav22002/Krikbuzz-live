import asyncio
import logging
import random

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.events import on_ball_committed, on_match_updated
from app.models import Ball, Match
from app.crease import crease_state
from app.scoring import current_score, innings_complete, innings_score, match_complete, match_result
from app.teams import squad_for
from app.tournament import advance_tournament, record_demo_result

RUN_WEIGHTS = [(0, 30), (1, 28), (2, 12), (3, 4), (4, 14), (6, 6)]
LIVE_MATCH_ID = "demo"
logger = logging.getLogger(__name__)


class MatchSimulator:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._running = False
        self._paused = False

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def paused(self) -> bool:
        return self._paused

    def start(self) -> None:
        self._paused = False
        settings = get_settings()
        if not settings.simulator_enabled:
            return
        if self.running:
            return
        self._running = True
        self._task = asyncio.create_task(self._run_forever())

    def pause(self) -> None:
        self._paused = True

    def resume(self) -> None:
        self.start()

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _run_forever(self) -> None:
        while self._running:
            try:
                await self._run()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Match simulator crashed; restarting")
                await asyncio.sleep(1)

    async def _run(self) -> None:
        settings = get_settings()
        interval = settings.simulator_interval_seconds
        hold = max(10.0, min(settings.result_hold_seconds, 15.0))
        while self._running:
            if self._paused:
                await asyncio.sleep(0.4)
                continue

            db = SessionLocal()
            try:
                match = db.get(Match, LIVE_MATCH_ID)
                completed = match is not None and match.status == "completed"
            finally:
                db.close()

            if completed:
                held = 0.0
                while self._running and held < hold:
                    if not self._paused:
                        held += 0.4
                    await asyncio.sleep(0.4)
                if not self._running:
                    return
                if self._paused:
                    continue
                db = SessionLocal()
                try:
                    started = start_next_match(db, LIVE_MATCH_ID)
                finally:
                    db.close()
                if started:
                    await on_match_updated(LIVE_MATCH_ID)
                continue

            await asyncio.sleep(interval)
            if self._paused or not self._running:
                continue
            db = SessionLocal()
            try:
                ball = deliver_next_ball(db, LIVE_MATCH_ID)
                seq = ball.seq if ball is not None else None
                finished = False
                if ball is None:
                    match = db.get(Match, LIVE_MATCH_ID)
                    finished = match is not None and match.status == "completed"
            finally:
                db.close()
            if seq is not None:
                await on_ball_committed(LIVE_MATCH_ID, seq)
                db = SessionLocal()
                try:
                    match = db.get(Match, LIVE_MATCH_ID)
                    finished = match is not None and match.status == "completed"
                finally:
                    db.close()
            if finished:
                await on_match_updated(LIVE_MATCH_ID)


simulator = MatchSimulator()


def _weighted_runs() -> int:
    values, weights = zip(*RUN_WEIGHTS)
    return random.choices(values, weights=weights, k=1)[0]


def _random_delivery() -> dict:
    roll = random.random()
    if roll < 0.08:
        return {
            "runs_off_bat": 0,
            "extras": 1,
            "extra_type": "WIDE",
            "is_legal": False,
            "wicket": False,
            "wicket_type": None,
        }
    if roll < 0.14:
        return {
            "runs_off_bat": 0,
            "extras": 1,
            "extra_type": "NO_BALL",
            "is_legal": False,
            "wicket": False,
            "wicket_type": None,
        }
    if roll < 0.22:
        return {
            "runs_off_bat": 0,
            "extras": 0,
            "extra_type": "NONE",
            "is_legal": True,
            "wicket": True,
            "wicket_type": "bowled",
        }
    return {
        "runs_off_bat": _weighted_runs(),
        "extras": 0,
        "extra_type": "NONE",
        "is_legal": True,
        "wicket": False,
        "wicket_type": None,
    }


def _load_balls(db: Session, match_id: str) -> list[Ball]:
    return list(db.scalars(select(Ball).where(Ball.match_id == match_id).order_by(Ball.seq)).all())


def finalize_match(db: Session, match: Match, balls: list[Ball]) -> bool:
    if match.status == "completed":
        return True
    if not match_complete(balls, match.cycle):
        return False
    winner, result = match_result(match.team_a, match.team_b, balls, match.cycle)
    match.status = "completed"
    match.winner = winner
    match.result = result
    record_demo_result(db, match)
    db.commit()
    return True


def start_next_match(db: Session, match_id: str = LIVE_MATCH_ID) -> bool:
    match = db.get(Match, match_id)
    if match is None or match.status != "completed":
        return False
    return advance_tournament(db, match)


def next_match_position(balls: list[Ball], match_cycle: int) -> tuple[int, int, int, int, int]:
    """Return cycle, innings, next seq, over_number, ball_in_over."""
    next_seq = (max((ball.seq for ball in balls), default=0)) + 1
    cycle = match_cycle or 1
    if not balls or balls[-1].cycle < cycle:
        return cycle, 1, next_seq, 0, 1

    last = balls[-1]
    first = innings_score(balls, cycle, 1)
    if last.innings == 1 and innings_complete(first):
        return cycle, 2, next_seq, 0, 1
    if match_complete(balls, cycle):
        second = innings_score(balls, cycle, 2)
        return cycle, 2, next_seq, min(second.legal_balls // 6, 19), 1

    score = current_score(balls, cycle)
    legal = score.legal_balls
    return cycle, last.innings, next_seq, legal // 6, (legal % 6) + 1


def deliver_next_ball(db: Session, match_id: str = LIVE_MATCH_ID) -> Ball | None:
    match = db.get(Match, match_id)
    if match is None:
        return None

    balls = _load_balls(db, match_id)
    if finalize_match(db, match, balls):
        return None

    cycle, innings, seq, over_number, ball_in_over = next_match_position(balls, match.cycle)
    delivery = _random_delivery()
    batting_team = match.team_a if innings == 1 else match.team_b
    bowling_team = match.team_b if innings == 1 else match.team_a
    bowlers = squad_for(bowling_team).bowlers
    batter, _non_striker = crease_state(balls, cycle, innings, batting_team)
    bowler = bowlers[over_number % len(bowlers)]

    ball = Ball(
        match_id=match_id,
        seq=seq,
        cycle=cycle,
        innings=innings,
        over_number=over_number,
        ball_in_over=ball_in_over,
        batter=batter,
        bowler=bowler,
        **delivery,
    )
    db.add(ball)
    match.cycle = cycle
    match.status = "live"
    db.commit()
    db.refresh(ball)
    balls.append(ball)
    finalize_match(db, match, balls)
    return ball


def deliver_rest_of_over(db: Session, match_id: str = LIVE_MATCH_ID) -> list[Ball]:
    match = db.get(Match, match_id)
    if match is None or match.status == "completed":
        return []

    balls = _load_balls(db, match_id)
    cycle, innings, _seq, over_number, _ball_in_over = next_match_position(balls, match.cycle)
    delivered: list[Ball] = []
    for _ in range(24):
        ball = deliver_next_ball(db, match_id)
        if ball is None:
            break
        delivered.append(ball)
        current = db.get(Match, match_id)
        if current is None or current.status == "completed":
            break
        next_cycle, next_innings, _next_seq, next_over, _next_ball = next_match_position(
            _load_balls(db, match_id),
            current.cycle,
        )
        if next_cycle != cycle or next_innings != innings or next_over != over_number:
            break
    return delivered


def max_seq(db: Session, match_id: str) -> int:
    value = db.scalar(select(func.max(Ball.seq)).where(Ball.match_id == match_id))
    return int(value or 0)
