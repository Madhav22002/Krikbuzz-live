from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models import Ball, Match
from app.scoring import match_result
from app.simulator import deliver_next_ball, max_seq, next_match_position, start_next_match


def _auth_header(client: TestClient, fan_payload: dict[str, str]) -> dict[str, str]:
    token = client.post("/api/auth/signup", json=fan_payload).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _insert_ball(**kwargs) -> None:
    defaults = {
        "match_id": "demo",
        "seq": 1,
        "cycle": 1,
        "innings": 1,
        "over_number": 0,
        "ball_in_over": 1,
        "batter": "Falcon A",
        "bowler": "Titan X",
        "runs_off_bat": 0,
        "extras": 0,
        "extra_type": "NONE",
        "is_legal": True,
        "wicket": False,
    }
    defaults.update(kwargs)
    db = SessionLocal()
    try:
        db.add(Ball(**defaults))
        db.commit()
    finally:
        db.close()


def test_balls_are_public(client: TestClient) -> None:
    response = client.get("/api/matches/demo/balls?since=0")
    assert response.status_code == 200
    assert "balls" in response.json()


def test_balls_since_returns_only_later_balls(client: TestClient, fan_payload: dict[str, str]) -> None:
    _insert_ball(seq=1, runs_off_bat=4)
    _insert_ball(seq=2, ball_in_over=2, extras=1, extra_type="WIDE", is_legal=False)
    _insert_ball(seq=3, ball_in_over=2, runs_off_bat=1)

    headers = _auth_header(client, fan_payload)
    response = client.get("/api/matches/demo/balls?since=1", headers=headers)
    assert response.status_code == 200
    balls = response.json()["balls"]
    assert [ball["seq"] for ball in balls] == [2, 3]
    assert balls[0]["type"] == "ball"
    assert balls[0]["is_legal"] is False
    assert balls[0]["overs"] == "0.1"
    assert balls[1]["runs"] == 6
    assert balls[1]["overs"] == "0.2"


def test_match_list_includes_current_score(client: TestClient, fan_payload: dict[str, str]) -> None:
    _insert_ball(seq=1, runs_off_bat=4)
    _insert_ball(seq=2, ball_in_over=2, wicket=True)

    headers = _auth_header(client, fan_payload)
    matches = client.get("/api/matches", headers=headers).json()
    demo = next(match for match in matches if match["id"] == "demo")
    assert demo["runs"] == 4
    assert demo["wickets"] == 1
    assert demo["overs"] == "0.2"
    assert demo["innings"] == 1


def test_seq_continues_across_deliveries_and_restart() -> None:
    db = SessionLocal()
    try:
        first = deliver_next_ball(db, "demo")
        second = deliver_next_ball(db, "demo")
        assert first is not None and second is not None
        assert first.seq == 1
        assert second.seq == 2
        persisted = max_seq(db, "demo")
    finally:
        db.close()

    db = SessionLocal()
    try:
        third = deliver_next_ball(db, "demo")
        assert third is not None
        assert third.seq == persisted + 1
        match = db.get(Match, "demo")
        assert match is not None
        assert match.status == "live"
    finally:
        db.close()


def test_completed_match_waits_for_result_before_next_cycle() -> None:
    finished = [
        SimpleNamespace(
            seq=i,
            cycle=1,
            innings=1,
            runs_off_bat=1,
            extras=0,
            is_legal=True,
            wicket=False,
        )
        for i in range(1, 121)
    ]
    finished.extend(
        SimpleNamespace(
            seq=120 + i,
            cycle=1,
            innings=2,
            runs_off_bat=0,
            extras=0,
            is_legal=True,
            wicket=True,
        )
        for i in range(1, 11)
    )
    cycle, innings, next_seq, _over_number, _ball_in_over = next_match_position(finished, 1)
    assert cycle == 1
    assert innings == 2
    assert next_seq == 131
    winner, result = match_result("Mumbai Indians", "Chennai Super Kings", finished, 1)
    assert winner == "Mumbai Indians"
    assert result == "Mumbai Indians won by 120 runs"


def test_next_match_starts_after_result_without_resetting_seq() -> None:
    db = SessionLocal()
    try:
        for seq in range(1, 11):
            db.add(
                Ball(
                    match_id="demo",
                    seq=seq,
                    cycle=1,
                    innings=1,
                    over_number=(seq - 1) // 6,
                    ball_in_over=((seq - 1) % 6) + 1,
                    batter="Rohit Sharma",
                    bowler="Deepak Chahar",
                    runs_off_bat=0,
                    extras=0,
                    extra_type="NONE",
                    is_legal=True,
                    wicket=True,
                )
            )
        for seq in range(11, 21):
            db.add(
                Ball(
                    match_id="demo",
                    seq=seq,
                    cycle=1,
                    innings=2,
                    over_number=(seq - 11) // 6,
                    ball_in_over=((seq - 11) % 6) + 1,
                    batter="Ruturaj Gaikwad",
                    bowler="Jasprit Bumrah",
                    runs_off_bat=0,
                    extras=0,
                    extra_type="NONE",
                    is_legal=True,
                    wicket=True,
                )
            )
        match = db.get(Match, "demo")
        assert match is not None
        match.cycle = 1
        match.team_a = "Mumbai Indians"
        match.team_b = "Chennai Super Kings"
        match.status = "live"
        db.commit()
        assert deliver_next_ball(db, "demo") is None
        db.refresh(match)
        assert match.status == "completed"
        assert match.result == "Match tied. Replay required."
        assert start_next_match(db, "demo") is True
        db.refresh(match)
        assert match.cycle == 2
        assert match.status == "live"
        assert match.team_a == "Mumbai Indians"
        assert match.team_b == "Chennai Super Kings"
        next_ball = deliver_next_ball(db, "demo")
        assert next_ball is not None
        assert next_ball.seq == 21
        assert next_ball.cycle == 2
        assert next_ball.innings == 1
    finally:
        db.close()


def test_knockout_winner_advances_and_loser_is_eliminated() -> None:
    db = SessionLocal()
    try:
        for seq in range(1, 11):
            db.add(
                Ball(
                    match_id="demo",
                    seq=seq,
                    cycle=1,
                    innings=1,
                    over_number=(seq - 1) // 6,
                    ball_in_over=((seq - 1) % 6) + 1,
                    batter="Rohit Sharma",
                    bowler="Deepak Chahar",
                    runs_off_bat=1,
                    extras=0,
                    extra_type="NONE",
                    is_legal=True,
                    wicket=True,
                )
            )
        for seq in range(11, 21):
            db.add(
                Ball(
                    match_id="demo",
                    seq=seq,
                    cycle=1,
                    innings=2,
                    over_number=(seq - 11) // 6,
                    ball_in_over=((seq - 11) % 6) + 1,
                    batter="Ruturaj Gaikwad",
                    bowler="Jasprit Bumrah",
                    runs_off_bat=0,
                    extras=0,
                    extra_type="NONE",
                    is_legal=True,
                    wicket=True,
                )
            )
        match = db.get(Match, "demo")
        assert match is not None
        match.cycle = 1
        match.team_a = "Mumbai Indians"
        match.team_b = "Chennai Super Kings"
        match.status = "live"
        db.commit()
        assert deliver_next_ball(db, "demo") is None
        db.refresh(match)
        assert match.winner == "Mumbai Indians"
        assert "Chennai Super Kings are eliminated" in (match.result or "")
        qf1 = db.get(Match, "qf-1")
        assert qf1 is not None
        assert qf1.status == "completed"
        assert qf1.winner == "Mumbai Indians"
        assert start_next_match(db, "demo") is True
        db.refresh(match)
        assert match.team_a == "Royal Challengers Bengaluru"
        assert match.team_b == "Kolkata Knight Riders"
        assert match.stage == "quarter-final"
    finally:
        db.close()


def test_unknown_match_balls_are_404(client: TestClient, fan_payload: dict[str, str]) -> None:
    headers = _auth_header(client, fan_payload)
    response = client.get("/api/matches/missing/balls?since=0", headers=headers)
    assert response.status_code == 404
