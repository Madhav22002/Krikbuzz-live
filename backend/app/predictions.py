from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Ball, Match, Prediction
from app.serialize import load_match_balls

BUCKETS = ("0-5", "6-10", "11+")
ADJACENT = {
    "0-5": {"6-10"},
    "6-10": {"0-5", "11+"},
    "11+": {"6-10"},
}


def bucket_for_runs(runs: int) -> str:
    if runs <= 5:
        return "0-5"
    if runs <= 10:
        return "6-10"
    return "11+"


def points_for(predicted: str, actual: str) -> int:
    if predicted == actual:
        return 10
    if actual in ADJACENT.get(predicted, set()):
        return 3
    return -5


def open_prediction_slot(db: Session, match: Match) -> tuple[int, int, int]:
    from app.simulator import next_match_position

    balls = load_match_balls(db, match.id)
    if match.status == "completed":
        return match.cycle, 2, 19
    cycle, innings, _seq, over_number, _ball = next_match_position(balls, match.cycle)
    if over_has_started(db, match.id, cycle, innings, over_number):
        if over_number < 19:
            return cycle, innings, over_number + 1
        if innings == 1:
            return cycle, 2, 0
        return cycle + 1, 1, 0
    return cycle, innings, over_number


def over_has_started(db: Session, match_id: str, cycle: int, innings: int, over_number: int) -> bool:
    ball = db.scalar(
        select(Ball.id).where(
            Ball.match_id == match_id,
            Ball.cycle == cycle,
            Ball.innings == innings,
            Ball.over_number == over_number,
        )
    )
    return ball is not None


def _cycle_for_prediction(balls: list[Ball], prediction: Prediction) -> int | None:
    if any(
        ball.cycle == prediction.cycle
        and ball.innings == prediction.innings
        and ball.over_number == prediction.over_number
        for ball in balls
    ):
        return prediction.cycle
    return None


def over_complete(balls: list[Ball], cycle: int, innings: int, over_number: int) -> bool:
    over_balls = [
        ball
        for ball in balls
        if ball.cycle == cycle and ball.innings == innings and ball.over_number == over_number
    ]
    if not over_balls:
        return False
    if sum(1 for ball in over_balls if ball.is_legal) >= 6:
        return True
    innings_balls = [ball for ball in balls if ball.cycle == cycle and ball.innings == innings]
    wickets = sum(1 for ball in innings_balls if ball.wicket)
    legal_innings = sum(1 for ball in innings_balls if ball.is_legal)
    last_over_seq = max(ball.seq for ball in over_balls)
    last_innings_seq = max(ball.seq for ball in innings_balls)
    return last_over_seq == last_innings_seq and (wickets >= 10 or legal_innings >= 120)


def score_completed_overs(db: Session, match_id: str) -> None:
    balls = list(db.scalars(select(Ball).where(Ball.match_id == match_id).order_by(Ball.seq)).all())
    predictions = list(db.scalars(select(Prediction).where(Prediction.match_id == match_id)).all())
    for prediction in predictions:
        cycle = _cycle_for_prediction(balls, prediction)
        if cycle is None or not over_complete(balls, cycle, prediction.innings, prediction.over_number):
            continue
        runs = sum(
            ball.runs_off_bat + ball.extras
            for ball in balls
            if ball.cycle == cycle
            and ball.innings == prediction.innings
            and ball.over_number == prediction.over_number
        )
        prediction.points = points_for(prediction.bucket, bucket_for_runs(runs))
    db.commit()
