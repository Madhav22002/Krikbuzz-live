from app.models import Ball
from app.teams import squad_for


def batting_side(team_a: str, team_b: str, innings: int) -> tuple[str, str]:
    if innings == 2:
        return team_b, team_a
    return team_a, team_b


def crease_state(
    balls: list[Ball],
    cycle: int,
    innings: int,
    batting_team: str,
) -> tuple[str, str]:
    batters = list(squad_for(batting_team).batters)
    striker = batters[0]
    non_striker = batters[1] if len(batters) > 1 else batters[0]
    next_batter = 2
    legal = 0
    innings_balls = sorted(
        (ball for ball in balls if ball.cycle == cycle and ball.innings == innings),
        key=lambda ball: ball.seq,
    )
    for ball in innings_balls:
        if ball.wicket:
            if next_batter < len(batters):
                striker = batters[next_batter]
                next_batter += 1
            else:
                striker = batters[-1]
        elif ball.runs_off_bat % 2 == 1:
            striker, non_striker = non_striker, striker
        if ball.is_legal:
            legal += 1
            if legal % 6 == 0:
                striker, non_striker = non_striker, striker
    return striker, non_striker


def current_crease(
    balls: list[Ball],
    cycle: int,
    innings: int,
    team_a: str,
    team_b: str,
) -> tuple[str, str, str]:
    batting_team, bowling_team = batting_side(team_a, team_b, innings)
    striker, non_striker = crease_state(balls, cycle, innings, batting_team)
    innings_balls = [ball for ball in balls if ball.cycle == cycle and ball.innings == innings]
    legal = sum(1 for ball in innings_balls if ball.is_legal)
    over_number = min(legal // 6, 19)
    bowlers = squad_for(bowling_team).bowlers
    bowler = bowlers[over_number % len(bowlers)]
    return striker, non_striker, bowler
