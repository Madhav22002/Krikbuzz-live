from fastapi.testclient import TestClient


def _login(client: TestClient, email: str, password: str) -> str:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return response.json()["token"]


def test_admin_routes_reject_fans(client: TestClient, fan_payload: dict[str, str]) -> None:
    fan = client.post("/api/auth/signup", json=fan_payload)
    token = fan.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    assert client.get("/api/admin/status", headers=headers).status_code == 403
    assert client.post("/api/admin/simulator/pause", headers=headers).status_code == 403
    assert client.post("/api/admin/simulator/resume", headers=headers).status_code == 403
    assert client.post("/api/admin/simulator/ball", headers=headers).status_code == 403
    assert client.post("/api/admin/simulator/over", headers=headers).status_code == 403
    assert client.get("/api/admin/users", headers=headers).status_code == 403
    assert client.get("/api/admin/matches/demo/predictions", headers=headers).status_code == 403
    assert client.get("/api/admin/status").status_code == 401


def test_admin_can_control_feed_and_moderate_chat(client: TestClient, fan_payload: dict[str, str]) -> None:
    admin = _login(client, "admin@krikbuzz.com", "admin-change-me")
    headers = {"Authorization": f"Bearer {admin}"}

    paused = client.post("/api/admin/simulator/pause", headers=headers)
    assert paused.status_code == 200
    assert paused.json()["simulator_paused"] is True

    resumed = client.post("/api/admin/simulator/resume", headers=headers)
    assert resumed.status_code == 200
    assert resumed.json()["simulator_paused"] is False

    bowled = client.post("/api/admin/simulator/ball", headers=headers)
    assert bowled.status_code == 200
    assert bowled.json()["seq"] >= 1

    over = client.post("/api/admin/simulator/over", headers=headers)
    assert over.status_code == 200
    over_balls = over.json()["balls"]
    assert over_balls
    assert over_balls[-1]["seq"] >= bowled.json()["seq"]

    users = client.get("/api/admin/users", headers=headers)
    assert users.status_code == 200
    emails = {row["email"] for row in users.json()["users"]}
    assert "admin@krikbuzz.com" in emails
    assert "fan@krikbuzz.com" in emails

    fan = client.post("/api/auth/signup", json=fan_payload)
    fan_token = fan.json()["token"]
    chat = client.post(
        "/api/matches/demo/chat",
        headers={"Authorization": f"Bearer {fan_token}"},
        json={"text": "please remove this"},
    )
    assert chat.status_code == 200
    message_id = chat.json()["id"]

    deleted = client.delete(f"/api/admin/matches/demo/chat/{message_id}", headers=headers)
    assert deleted.status_code == 200
    remaining = client.get("/api/matches/demo/chat", headers={"Authorization": f"Bearer {fan_token}"})
    assert remaining.status_code == 200
    assert all(row["id"] != message_id for row in remaining.json())

    fan_delete = client.delete(
        f"/api/admin/matches/demo/chat/{message_id}",
        headers={"Authorization": f"Bearer {fan_token}"},
    )
    assert fan_delete.status_code == 403


def test_admin_can_see_all_predictions(client: TestClient, fan_payload: dict[str, str]) -> None:
    fan = client.post("/api/auth/signup", json=fan_payload)
    fan_token = fan.json()["token"]
    pick = client.post(
        "/api/matches/demo/predictions",
        headers={"Authorization": f"Bearer {fan_token}"},
        json={"innings": 1, "over": 0, "bucket": "0-5"},
    )
    assert pick.status_code == 200

    admin = _login(client, "admin@krikbuzz.com", "admin-change-me")
    rows = client.get(
        "/api/admin/matches/demo/predictions",
        headers={"Authorization": f"Bearer {admin}"},
    )
    assert rows.status_code == 200
    names = {row["name"] for row in rows.json()["predictions"]}
    assert fan_payload["name"] in names


def test_admin_can_timeout_and_ban_fans(client: TestClient, fan_payload: dict[str, str]) -> None:
    fan = client.post("/api/auth/signup", json=fan_payload)
    fan_body = fan.json()
    fan_token = fan_body["token"]
    fan_id = fan_body["user"]["id"]
    fan_headers = {"Authorization": f"Bearer {fan_token}"}

    admin = _login(client, "admin@krikbuzz.com", "admin-change-me")
    admin_headers = {"Authorization": f"Bearer {admin}"}

    forbidden = client.post(f"/api/admin/users/{fan_id}/ban", headers=fan_headers)
    assert forbidden.status_code == 403

    timed_out = client.post(
        f"/api/admin/users/{fan_id}/timeout",
        headers=admin_headers,
        json={"minutes": 15},
    )
    assert timed_out.status_code == 200
    assert timed_out.json()["timeout_until"] is not None
    blocked = client.get("/api/auth/me", headers=fan_headers)
    assert blocked.status_code == 403
    assert blocked.json()["detail"] == "Account timed out"
    login_blocked = client.post(
        "/api/auth/login",
        json={"email": fan_payload["email"], "password": fan_payload["password"]},
    )
    assert login_blocked.status_code == 403

    restored = client.post(f"/api/admin/users/{fan_id}/restore", headers=admin_headers)
    assert restored.status_code == 200
    assert restored.json()["banned"] is False
    assert client.get("/api/auth/me", headers=fan_headers).status_code == 200

    banned = client.post(f"/api/admin/users/{fan_id}/ban", headers=admin_headers)
    assert banned.status_code == 200
    assert banned.json()["banned"] is True
    assert client.post(
        "/api/matches/demo/chat",
        headers=fan_headers,
        json={"text": "still here"},
    ).status_code == 403

    admin_id = client.get("/api/auth/me", headers=admin_headers).json()["id"]
    admin_ban = client.post(f"/api/admin/users/{admin_id}/ban", headers=admin_headers)
    assert admin_ban.status_code == 400
