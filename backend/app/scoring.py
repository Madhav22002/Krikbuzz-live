from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol


class BallLike(Protocol):
    runs_off_bat: int
    extras: int
    is_legal: bool
    wicket: bool
    cycle: int
    innings: int
    seq: int


@dataclass(frozen=True)
class Score:
    runs: int
    wickets: int
    legal_balls: int
    overs: str
    run_rate: float
    innings: int
    cycle: int


def format_overs(legal_balls: int) -> str:
    return f"{legal_balls // 6}.{legal_balls % 6}"


def calc_run_rate(runs: int, legal_balls: int) -> float:
    if legal_balls <= 0:
        return 0.0
    return round(runs / (legal_balls / 6), 2)


def score_balls(balls: Iterable[BallLike], *, cycle: int, innings: int) -> Score:
    runs = 0
    wickets = 0
    legal_balls = 0
    for ball in balls:
        runs += ball.runs_off_bat + ball.extras
        if ball.wicket:
            wickets += 1
        if ball.is_legal:
            legal_balls += 1
    return Score(
        runs=runs,
        wickets=wickets,
        legal_balls=legal_balls,
        overs=format_overs(legal_balls),
        run_rate=calc_run_rate(runs, legal_balls),
        innings=innings,
        cycle=cycle,
    )


def current_score(balls: list[BallLike], match_cycle: int) -> Score:
    if not balls:
        return score_balls([], cycle=match_cycle, innings=1)

    last = max(balls, key=lambda ball: ball.seq)
    innings_balls = [
        ball for ball in balls if ball.cycle == last.cycle and ball.innings == last.innings
    ]
    return score_balls(innings_balls, cycle=last.cycle, innings=last.innings)


def score_after_ball(balls: list[BallLike], ball: BallLike) -> Score:
    innings_balls = [
        item
        for item in balls
        if item.cycle == ball.cycle and item.innings == ball.innings and item.seq <= ball.seq
    ]
    return score_balls(innings_balls, cycle=ball.cycle, innings=ball.innings)


def innings_complete(score: Score) -> bool:
    return score.legal_balls >= 120 or score.wickets >= 10


def innings_score(balls: list[BallLike], cycle: int, innings: int) -> Score:
    innings_balls = [ball for ball in balls if ball.cycle == cycle and ball.innings == innings]
    return score_balls(innings_balls, cycle=cycle, innings=innings)


def match_complete(balls: list[BallLike], cycle: int) -> bool:
    first = innings_score(balls, cycle, 1)
    if not innings_complete(first):
        return False
    second_balls = [ball for ball in balls if ball.cycle == cycle and ball.innings == 2]
    if not second_balls:
        return False
    second = innings_score(balls, cycle, 2)
    if second.runs > first.runs:
        return True
    return innings_complete(second)


def match_result(team_a: str, team_b: str, balls: list[BallLike], cycle: int) -> tuple[str | None, str]:
    first = innings_score(balls, cycle, 1)
    second = innings_score(balls, cycle, 2)
    if second.runs > first.runs:
        wickets_left = max(0, 10 - second.wickets)
        unit = "wicket" if wickets_left == 1 else "wickets"
        return team_b, f"{team_b} won by {wickets_left} {unit}"
    if first.runs > second.runs:
        margin = first.runs - second.runs
        unit = "run" if margin == 1 else "runs"
        return team_a, f"{team_a} won by {margin} {unit}"
    return None, "Match tied"
