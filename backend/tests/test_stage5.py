from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models import Ball
from app.predictions import score_completed_overs


def _auth(client: TestClient, fan_payload: dict[str, str]) -> dict[str, str]:
    token = client.post("/api/auth/signup", json=fan_payload).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _insert_over(runs: list[int]) -> None:
    db = SessionLocal()
    try:
        for index, run in enumerate(runs, start=1):
            db.add(
                Ball(
                    match_id="demo",
                    seq=index,
                    cycle=1,
                    innings=1,
                    over_number=0,
                    ball_in_over=index,
                    batter="Falcon A",
                    bowler="Titan X",
                    runs_off_bat=run,
                    extras=0,
                    extra_type="NONE",
                    is_legal=True,
                    wicket=False,
                )
            )
        db.commit()
        score_completed_overs(db, "demo")
    finally:
        db.close()


def test_prediction_open_before_over_and_locked_after_start(
    client: TestClient, fan_payload: dict[str, str]
) -> None:
    headers = _auth(client, fan_payload)
    opened = client.post(
        "/api/matches/demo/predictions",
        headers=headers,
        json={"innings": 1, "over": 0, "bucket": "6-10"},
    )
    assert opened.status_code == 200

    db = SessionLocal()
    try:
        db.add(
            Ball(
                match_id="demo",
                seq=1,
                cycle=1,
                innings=1,
                over_number=0,
                ball_in_over=1,
                batter="Falcon A",
                bowler="Titan X",
                runs_off_bat=1,
                extras=0,
                extra_type="NONE",
                is_legal=True,
                wicket=False,
            )
        )
        db.commit()
    finally:
        db.close()

    locked = client.post(
        "/api/matches/demo/predictions",
        headers=headers,
        json={"innings": 1, "over": 0, "bucket": "0-5"},
    )
    assert locked.status_code == 409


def test_prediction_history_lists_own_picks_and_result(
    client: TestClient, fan_payload: dict[str, str]
) -> None:
    headers = _auth(client, fan_payload)
    opened = client.post(
        "/api/matches/demo/predictions",
        headers=headers,
        json={"innings": 1, "over": 0, "bucket": "6-10"},
    )
    assert opened.status_code == 200

    pending = client.get("/api/matches/demo/predictions", headers=headers)
    assert pending.status_code == 200
    assert pending.json()["predictions"] == [
        {"cycle": 1, "innings": 1, "over": 0, "bucket": "6-10", "points": None}
    ]

    other = client.post(
        "/api/auth/signup",
        json={
            "email": "other-fan@example.com",
            "password": "password123",
            "name": "Other Fan",
        },
    )
    other_headers = {"Authorization": f"Bearer {other.json()['token']}"}
    hidden = client.get("/api/matches/demo/predictions", headers=other_headers)
    assert hidden.status_code == 200
    assert hidden.json()["predictions"] == []

    _insert_over([1, 1, 1, 1, 1, 2])
    scored = client.get("/api/matches/demo/predictions", headers=headers)
    assert scored.status_code == 200
    assert scored.json()["predictions"][0]["points"] == 10


def test_incorrect_prediction_deducts_points(client: TestClient, fan_payload: dict[str, str]) -> None:
    headers = _auth(client, fan_payload)
    opened = client.post(
        "/api/matches/demo/predictions",
        headers=headers,
        json={"innings": 1, "over": 0, "bucket": "11+"},
    )
    assert opened.status_code == 200
    _insert_over([0, 0, 1, 0, 0, 1])
    scored = client.get("/api/matches/demo/predictions", headers=headers)
    assert scored.status_code == 200
    assert scored.json()["predictions"][0]["points"] == -5
    board = client.get("/api/matches/demo/leaderboard", headers=headers)
    assert board.json()["leaderboard"][0]["points"] == -5


def test_prediction_scored_after_over(client: TestClient, fan_payload: dict[str, str]) -> None:
    headers = _auth(client, fan_payload)
    opened = client.post(
        "/api/matches/demo/predictions",
        headers=headers,
        json={"innings": 1, "over": 0, "bucket": "6-10"},
    )
    assert opened.status_code == 200
    _insert_over([1, 1, 1, 1, 1, 2])
    board = client.get("/api/matches/demo/leaderboard")
    assert board.status_code == 200
    rows = board.json()["leaderboard"]
    assert rows[0]["points"] == 10


def test_chat_moderation_blocks_hinglish_abuse(client: TestClient, fan_payload: dict[str, str]) -> None:
    headers = _auth(client, fan_payload)
    blocked = client.post("/api/matches/demo/chat", headers=headers, json={"text": "tu chutiya hai"})
    assert blocked.status_code == 422


def test_chat_rate_limit(client: TestClient, fan_payload: dict[str, str]) -> None:
    headers = _auth(client, fan_payload)
    for index in range(5):
        ok = client.post("/api/matches/demo/chat", headers=headers, json={"text": f"hello {index}"})
        assert ok.status_code == 200
    limited = client.post("/api/matches/demo/chat", headers=headers, json={"text": "one more"})
    assert limited.status_code == 429


def test_ask_uses_stored_score_and_refuses_unknown(
    client: TestClient, fan_payload: dict[str, str]
) -> None:
    headers = _auth(client, fan_payload)
    _insert_over([4, 0, 0, 0, 0, 0])
    score = client.post(
        "/api/matches/demo/ask",
        headers=headers,
        json={"question": "What is the current score?"},
    )
    assert score.status_code == 200
    assert "4/0" in score.json()["answer"]

    refused = client.post(
        "/api/matches/demo/ask",
        headers=headers,
        json={"question": "Who will win the world cup in 2031?"},
    )
    assert refused.status_code == 200
    assert "cannot" in refused.json()["answer"].lower()
