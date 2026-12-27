from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.serialize import ball_to_message, load_match_balls
from app.simulator import deliver_next_ball
from app.ws_hub import hub


def _deliver() -> dict:
    db = SessionLocal()
    try:
        ball = deliver_next_ball(db, "demo")
        assert ball is not None
        balls = load_match_balls(db, "demo")
        return ball_to_message(ball, balls)
    finally:
        db.close()


def _next_ball(ws) -> dict:
    while True:
        message = ws.receive_json()
        if message.get("type") == "ball":
            return message


def test_websocket_replays_missed_balls_in_order(client: TestClient) -> None:
    first = _deliver()
    second = _deliver()
    third = _deliver()
    with client.websocket_connect("/ws?matchId=demo&since=1") as websocket:
        replayed = [_next_ball(websocket), _next_ball(websocket)]
    assert [ball["seq"] for ball in replayed] == [second["seq"], third["seq"]]
    assert first["seq"] == 1


def test_two_clients_receive_same_live_ball(client: TestClient) -> None:
    with client.websocket_connect("/ws?matchId=demo&since=0") as first:
        with client.websocket_connect("/ws?matchId=demo&since=0") as second:
            payload = _deliver()
            hub.publish("demo", payload)
            got_first = _next_ball(first)
            got_second = _next_ball(second)
    assert got_first["seq"] == payload["seq"]
    assert got_second["seq"] == payload["seq"]
    assert got_first["type"] == "ball"


def test_reconnect_gets_missed_then_live_without_duplicates(client: TestClient) -> None:
    _deliver()
    missed = _deliver()
    with client.websocket_connect("/ws?matchId=demo&since=1") as websocket:
        replayed = _next_ball(websocket)
        live = _deliver()
        hub.publish("demo", live)
        received_live = _next_ball(websocket)
    assert replayed["seq"] == missed["seq"]
    assert received_live["seq"] == live["seq"]
    assert received_live["seq"] > replayed["seq"]
    assert received_live["type"] == "ball"
    assert "runs" in received_live
    assert "overs" in received_live
