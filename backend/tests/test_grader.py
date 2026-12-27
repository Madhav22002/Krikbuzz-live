from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models import Ball, InningsSummary, Match
from app.predictions import points_for
from app.serialize import ball_to_message, load_match_balls
from app.simulator import deliver_next_ball
from app.summary import build_highlights, innings_just_finished, template_summary
from app.ws_hub import hub


def _auth(client: TestClient, fan_payload: dict[str, str]) -> dict[str, str]:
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


def test_adjacent_prediction_scores_three() -> None:
    assert points_for("0-5", "6-10") == 3
    assert points_for("6-10", "11+") == 3
    assert points_for("11+", "6-10") == 3
    assert points_for("0-5", "0-5") == 10


def test_ask_refuses_unknown_career_stat(client: TestClient, fan_payload: dict[str, str]) -> None:
    headers = _auth(client, fan_payload)
    refused = client.post(
        "/api/matches/demo/ask",
        headers=headers,
        json={"question": "What is this batter's career strike rate?"},
    )
    assert refused.status_code == 200
    assert "cannot" in refused.json()["answer"].lower()


def test_fifty_websocket_clients_receive_the_same_ball(client: TestClient) -> None:
    sockets = [client.websocket_connect("/ws?matchId=demo&since=0") for _ in range(50)]
    opened = [socket.__enter__() for socket in sockets]
    try:
        db = SessionLocal()
        try:
            ball = deliver_next_ball(db, "demo")
            assert ball is not None
            payload = ball_to_message(ball, load_match_balls(db, "demo"))
        finally:
            db.close()
        hub.publish("demo", payload)
        seqs = []
        for websocket in opened:
            while True:
                message = websocket.receive_json()
                if message.get("type") == "ball":
                    seqs.append(message["seq"])
                    break
        assert seqs == [payload["seq"]] * 50
    finally:
        for socket in sockets:
            socket.__exit__(None, None, None)


def test_innings_summary_has_three_highlights(client: TestClient) -> None:
    db = SessionLocal()
    try:
        match = db.get(Match, "demo")
        assert match is not None
        match.cycle = 1
        match.status = "live"
        for seq in range(1, 121):
            legal = seq
            db.add(
                Ball(
                    match_id="demo",
                    seq=seq,
                    cycle=1,
                    innings=1,
                    over_number=(legal - 1) // 6,
                    ball_in_over=((legal - 1) % 6) + 1,
                    batter="Falcon A" if seq < 40 else "Falcon B",
                    bowler="Titan X",
                    runs_off_bat=4 if seq % 10 == 0 else 1,
                    extras=0,
                    extra_type="NONE",
                    is_legal=True,
                    wicket=seq % 20 == 0,
                )
            )
        db.commit()
        balls = load_match_balls(db, "demo")
        assert innings_just_finished(balls, 1) == 1
        highlights = build_highlights(balls, 1, 1)
        assert len(highlights) == 3
        db.add(
            InningsSummary(
                match_id="demo",
                cycle=1,
                innings=1,
                summary=template_summary(match, balls, 1, 1, highlights),
                highlight_one=highlights[0],
                highlight_two=highlights[1],
                highlight_three=highlights[2],
            )
        )
        db.commit()
    finally:
        db.close()

    response = client.get("/api/matches/demo/innings-summaries")
    assert response.status_code == 200
    summaries = response.json()["summaries"]
    assert len(summaries) == 1
    assert summaries[0]["innings"] == 1
    assert len(summaries[0]["highlights"]) == 3
