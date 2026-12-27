from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Ball, PushSubscription
from app.push import send_wicket_push
from app.serialize import ball_to_message, load_match_balls


def _auth(client: TestClient, fan_payload: dict[str, str]) -> dict[str, str]:
    token = client.post("/api/auth/signup", json=fan_payload).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_push_public_key_and_subscription_round_trip(
    client: TestClient, fan_payload: dict[str, str]
) -> None:
    headers = _auth(client, fan_payload)
    key = client.get("/api/push/public-key", headers=headers)
    assert key.status_code == 200
    public_key = key.json()["public_key"]
    assert len(public_key) > 20

    payload = {
        "endpoint": "https://push.example.com/wicket-sub",
        "keys": {"p256dh": "BFakePublicKeyValue", "auth": "authsecret"},
    }
    saved = client.post("/api/push/subscribe", headers=headers, json=payload)
    assert saved.status_code == 200
    assert saved.json()["status"] == "subscribed"

    db = SessionLocal()
    try:
        stored = db.scalars(select(PushSubscription)).one()
        assert stored.endpoint == payload["endpoint"]
    finally:
        db.close()

    removed = client.post("/api/push/unsubscribe", headers=headers, json={"endpoint": payload["endpoint"]})
    assert removed.status_code == 200
    db = SessionLocal()
    try:
        assert db.scalars(select(PushSubscription)).all() == []
    finally:
        db.close()


def test_wicket_push_sends_to_saved_subscriptions(
    client: TestClient, fan_payload: dict[str, str]
) -> None:
    headers = _auth(client, fan_payload)
    client.post(
        "/api/push/subscribe",
        headers=headers,
        json={
            "endpoint": "https://push.example.com/wicket-sub",
            "keys": {"p256dh": "BFakePublicKeyValue", "auth": "authsecret"},
        },
    )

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
                runs_off_bat=0,
                extras=0,
                extra_type="NONE",
                is_legal=True,
                wicket=True,
                wicket_type="bowled",
            )
        )
        db.commit()
        balls = load_match_balls(db, "demo")
        message = ball_to_message(balls[0], balls)
    finally:
        db.close()

    with patch("app.push.webpush") as mocked:
        send_wicket_push("demo", message)
        mocked.assert_called_once()
        sent = mocked.call_args.kwargs
        assert sent["subscription_info"]["endpoint"] == "https://push.example.com/wicket-sub"
        assert "Wicket!" in sent["data"]
        assert sent["ttl"] == 120
