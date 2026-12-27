from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Ball, Match
from app.schemas import BallOut
from app.scoring import score_after_ball
from app.teams import squad_for

LIVE_MATCH_ID = "demo"


def load_match_balls(db: Session, match_id: str) -> list[Ball]:
    return list(db.scalars(select(Ball).where(Ball.match_id == match_id).order_by(Ball.seq)).all())


def _squad_names(team: str) -> set[str]:
    return set(squad_for(team).batters)


def _cycle_matches_fixture(cycle_balls: list[Ball], team_a: str, team_b: str) -> bool:
    first = {ball.batter for ball in cycle_balls if ball.innings == 1 and ball.batter}
    second = {ball.batter for ball in cycle_balls if ball.innings == 2 and ball.batter}
    if not first or not first <= _squad_names(team_a):
        return False
    if second and not second <= _squad_names(team_b):
        return False
    return True


def resolve_played_cycle(db: Session, match: Match) -> int | None:
    if match.id == LIVE_MATCH_ID:
        return match.cycle
    if match.team_a == "TBD" or match.team_b == "TBD":
        return None
    demo = db.get(Match, LIVE_MATCH_ID)
    if (
        demo is not None
        and match.status == "live"
        and demo.team_a == match.team_a
        and demo.team_b == match.team_b
    ):
        return demo.cycle
    demo_balls = load_match_balls(db, LIVE_MATCH_ID)
    cycles = sorted({ball.cycle for ball in demo_balls}, reverse=True)
    for cycle in cycles:
        cycle_balls = [ball for ball in demo_balls if ball.cycle == cycle]
        if _cycle_matches_fixture(cycle_balls, match.team_a, match.team_b):
            return cycle
    return None


def load_scorecard_balls(db: Session, match: Match) -> list[Ball]:
    if match.id == LIVE_MATCH_ID:
        return load_match_balls(db, match.id)
    own = load_match_balls(db, match.id)
    if own:
        return own
    cycle = resolve_played_cycle(db, match)
    if cycle is None:
        return []
    return [ball for ball in load_match_balls(db, LIVE_MATCH_ID) if ball.cycle == cycle]


def scorecard_cycle(db: Session, match: Match, balls: list[Ball]) -> int:
    if match.id == LIVE_MATCH_ID:
        return match.cycle
    if balls:
        return balls[-1].cycle
    played = resolve_played_cycle(db, match)
    return played if played is not None else match.cycle


def ball_to_out(ball: Ball, all_balls: list[Ball]) -> BallOut:
    score = score_after_ball(all_balls, ball)
    return BallOut(
        seq=ball.seq,
        cycle=ball.cycle,
        innings=ball.innings,
        over=ball.over_number,
        ball_in_over=ball.ball_in_over,
        batter=ball.batter,
        bowler=ball.bowler,
        runs_off_bat=ball.runs_off_bat,
        extras=ball.extras,
        extra_type=ball.extra_type,
        is_legal=ball.is_legal,
        wicket=ball.wicket,
        wicket_type=ball.wicket_type,
        runs=score.runs,
        wickets=score.wickets,
        overs=score.overs,
        run_rate=score.run_rate,
        commentary=ball.commentary,
    )


def ball_to_message(ball: Ball, all_balls: list[Ball]) -> dict:
    return ball_to_out(ball, all_balls).model_dump()
