from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.models import User
from app.security import verify_password


def test_health_is_public(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_signup_creates_fan_even_if_role_posted(client: TestClient, fan_payload: dict[str, str]) -> None:
    response = client.post("/api/auth/signup", json={**fan_payload, "role": "ADMIN"})
    assert response.status_code == 201
    body = response.json()
    assert "token" in body
    assert body["user"]["email"] == fan_payload["email"]
    assert body["user"]["name"] == fan_payload["name"]
    assert body["user"]["role"] == "FAN"

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == fan_payload["email"]))
        assert user is not None
        assert user.role == "FAN"
        assert user.password_hash != fan_payload["password"]
        assert verify_password(fan_payload["password"], user.password_hash)
    finally:
        db.close()


def test_signup_duplicate_email_conflict(client: TestClient, fan_payload: dict[str, str]) -> None:
    first = client.post("/api/auth/signup", json=fan_payload)
    assert first.status_code == 201
    second = client.post("/api/auth/signup", json=fan_payload)
    assert second.status_code == 409


def test_login_returns_token_and_user(client: TestClient, fan_payload: dict[str, str]) -> None:
    client.post("/api/auth/signup", json=fan_payload)
    response = client.post(
        "/api/auth/login",
        json={"email": fan_payload["email"], "password": fan_payload["password"]},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["token"]
    assert body["user"]["email"] == fan_payload["email"]
    assert body["user"]["role"] == "FAN"


def test_me_returns_current_user(client: TestClient, fan_payload: dict[str, str]) -> None:
    signup = client.post("/api/auth/signup", json=fan_payload)
    token = signup.json()["token"]
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    body = response.json()
    assert body["email"] == fan_payload["email"]
    assert body["role"] == "FAN"

    missing = client.get("/api/auth/me")
    assert missing.status_code == 401
    invalid = client.get("/api/auth/me", headers={"Authorization": "Bearer invalid.token.value"})
    assert invalid.status_code == 401
    assert invalid.json()["detail"] == "Invalid token"


def test_login_wrong_password_is_401(client: TestClient, fan_payload: dict[str, str]) -> None:
    client.post("/api/auth/signup", json=fan_payload)
    response = client.post(
        "/api/auth/login",
        json={"email": fan_payload["email"], "password": "wrong-password"},
    )
    assert response.status_code == 401


def test_seeded_admin_can_login(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login",
        json={"email": "admin@krikbuzz.com", "password": "admin-change-me"},
    )
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "ADMIN"


def test_seeded_fan_can_login(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login",
        json={"email": "fan@krikbuzz.com", "password": "fan-change-me"},
    )
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "FAN"


def test_matches_are_public(client: TestClient, fan_payload: dict[str, str]) -> None:
    unauthenticated = client.get("/api/matches")
    assert unauthenticated.status_code == 200
    matches = unauthenticated.json()
    assert any(match["id"] == "demo" for match in matches)
    demo = next(match for match in matches if match["id"] == "demo")
    assert demo["team_a"] == "Mumbai Indians"
    assert demo["team_b"] == "Chennai Super Kings"
    assert demo["stage"] == "quarter-final"
    assert any(match["id"] == "qf-2" and match["team_a"] == "Royal Challengers Bengaluru" for match in matches)
    assert any(match["id"] == "final" and match["team_a"] == "TBD" for match in matches)

    signup = client.post("/api/auth/signup", json=fan_payload)
    token = signup.json()["token"]
    response = client.get("/api/matches", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    matches = response.json()
    assert any(match["id"] == "demo" for match in matches)


def test_fan_routes_require_auth(client: TestClient) -> None:
    prediction = client.post(
        "/api/matches/demo/predictions",
        json={"innings": 1, "over": 0, "bucket": "0-5"},
    )
    chat = client.post("/api/matches/demo/chat", json={"text": "hello"})
    ask = client.post("/api/matches/demo/ask", json={"question": "What is the score?"})
    assert prediction.status_code == 401
    assert chat.status_code == 401
    assert ask.status_code == 401


def test_simulate_roles(client: TestClient, fan_payload: dict[str, str]) -> None:
    unauthenticated = client.post("/api/matches/demo/simulate")
    assert unauthenticated.status_code == 401

    fan = client.post("/api/auth/signup", json=fan_payload)
    fan_token = fan.json()["token"]
    forbidden = client.post(
        "/api/matches/demo/simulate",
        headers={"Authorization": f"Bearer {fan_token}"},
    )
    assert forbidden.status_code == 403

    admin = client.post(
        "/api/auth/login",
        json={"email": "admin@krikbuzz.com", "password": "admin-change-me"},
    )
    admin_token = admin.json()["token"]
    allowed = client.post(
        "/api/matches/demo/simulate",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert allowed.status_code == 200
    assert allowed.json()["status"] == "running"
