import json

from sqlalchemy.orm import Session

from app.models import AppSetting, Match

STATE_KEY = "ipl_knockout"
LIVE_MATCH_ID = "demo"

QUARTER_FINALS = (
    ("qf-1", "Mumbai Indians", "Chennai Super Kings"),
    ("qf-2", "Royal Challengers Bengaluru", "Kolkata Knight Riders"),
    ("qf-3", "Sunrisers Hyderabad", "Rajasthan Royals"),
    ("qf-4", "Delhi Capitals", "Punjab Kings"),
)

STAGE_LABELS = {
    "quarter-final": "Quarter-final",
    "semi-final": "Semi-final",
    "final": "Final",
}


def new_state(season: int = 1) -> dict:
    matches = [
        {
            "id": match_id,
            "stage": "quarter-final",
            "team_a": team_a,
            "team_b": team_b,
            "status": "scheduled",
            "winner": None,
            "result": None,
        }
        for match_id, team_a, team_b in QUARTER_FINALS
    ]
    matches.extend(
        [
            {
                "id": "sf-1",
                "stage": "semi-final",
                "team_a": "TBD",
                "team_b": "TBD",
                "status": "scheduled",
                "winner": None,
                "result": None,
            },
            {
                "id": "sf-2",
                "stage": "semi-final",
                "team_a": "TBD",
                "team_b": "TBD",
                "status": "scheduled",
                "winner": None,
                "result": None,
            },
            {
                "id": "final",
                "stage": "final",
                "team_a": "TBD",
                "team_b": "TBD",
                "status": "scheduled",
                "winner": None,
                "result": None,
            },
        ]
    )
    return {
        "season": season,
        "round": "quarter-final",
        "champion": None,
        "eliminated": [],
        "current_id": "qf-1",
        "matches": matches,
    }


def load_state(db: Session) -> dict | None:
    row = db.get(AppSetting, STATE_KEY)
    if row is None:
        return None
    return json.loads(row.value)


def save_state(db: Session, state: dict) -> None:
    row = db.get(AppSetting, STATE_KEY)
    payload = json.dumps(state)
    if row is None:
        db.add(AppSetting(key=STATE_KEY, value=payload))
        db.flush()
    else:
        row.value = payload


def _match_by_id(state: dict, match_id: str) -> dict:
    return next(item for item in state["matches"] if item["id"] == match_id)


def current_bracket_match(state: dict) -> dict | None:
    current_id = state.get("current_id")
    if not current_id:
        return None
    return _match_by_id(state, current_id)


def _ready_matches(state: dict) -> list[dict]:
    return [
        item
        for item in state["matches"]
        if item["status"] != "completed" and item["team_a"] != "TBD" and item["team_b"] != "TBD"
    ]


def _fill_later_rounds(state: dict) -> None:
    winners = {item["id"]: item["winner"] for item in state["matches"]}
    sf1 = _match_by_id(state, "sf-1")
    sf2 = _match_by_id(state, "sf-2")
    final = _match_by_id(state, "final")
    if winners.get("qf-1") and winners.get("qf-2"):
        sf1["team_a"] = winners["qf-1"]
        sf1["team_b"] = winners["qf-2"]
    if winners.get("qf-3") and winners.get("qf-4"):
        sf2["team_a"] = winners["qf-3"]
        sf2["team_b"] = winners["qf-4"]
    if winners.get("sf-1") and winners.get("sf-2"):
        final["team_a"] = winners["sf-1"]
        final["team_b"] = winners["sf-2"]
    if state["champion"]:
        state["round"] = "champion"
    elif final["team_a"] != "TBD":
        state["round"] = "final"
    elif sf1["team_a"] != "TBD" or sf2["team_a"] != "TBD":
        state["round"] = "semi-final"
    else:
        state["round"] = "quarter-final"


def sync_bracket_rows(db: Session, state: dict) -> None:
    for item in state["matches"]:
        row = db.get(Match, item["id"])
        name = f"{STAGE_LABELS[item['stage']]}: {item['team_a']} vs {item['team_b']}"
        if row is None:
            db.add(
                Match(
                    id=item["id"],
                    name=name,
                    format="T20",
                    status=item["status"],
                    cycle=state["season"],
                    team_a=item["team_a"],
                    team_b=item["team_b"],
                    result=item["result"],
                    winner=item["winner"],
                    stage=item["stage"],
                )
            )
        else:
            row.name = name
            row.format = "T20"
            row.status = item["status"]
            row.cycle = state["season"]
            row.team_a = item["team_a"]
            row.team_b = item["team_b"]
            row.result = item["result"]
            row.winner = item["winner"]
            row.stage = item["stage"]


def apply_current_match(db: Session, demo: Match, state: dict, *, bump_cycle: bool) -> None:
    current = current_bracket_match(state)
    if current is None:
        return
    if bump_cycle:
        demo.cycle = (demo.cycle or 1) + 1
    demo.team_a = current["team_a"]
    demo.team_b = current["team_b"]
    demo.stage = current["stage"]
    demo.format = "T20"
    demo.name = f"{STAGE_LABELS[current['stage']]}: {current['team_a']} vs {current['team_b']}"
    current["status"] = "live" if demo.status == "live" else current["status"]


def ensure_tournament(db: Session) -> dict:
    state = load_state(db)
    created = False
    if state is None:
        state = new_state()
        created = True
        save_state(db, state)

    demo = db.get(Match, LIVE_MATCH_ID)
    if demo is None:
        demo = Match(
            id=LIVE_MATCH_ID,
            name="Quarter-final: Mumbai Indians vs Chennai Super Kings",
            format="T20",
            status="scheduled",
            cycle=1,
            team_a="Mumbai Indians",
            team_b="Chennai Super Kings",
            stage="quarter-final",
        )
        db.add(demo)
        db.flush()

    if created:
        apply_current_match(db, demo, state, bump_cycle=demo.status == "live")
        if demo.status == "live":
            demo.status = "scheduled"
            demo.result = None
            demo.winner = None
    elif demo.stage is None:
        apply_current_match(db, demo, state, bump_cycle=demo.status == "live")
        if demo.status == "live":
            demo.status = "scheduled"
            demo.result = None
            demo.winner = None

    current = current_bracket_match(state)
    if current is not None and demo.status == "live" and current["status"] != "completed":
        current["status"] = "live"

    for old_id in ("ipl-rcb-kkr", "ipl-srh-rr", "ipl-dc-pbks", "ipl-gt-lsg"):
        old = db.get(Match, old_id)
        if old is not None:
            db.delete(old)

    sync_bracket_rows(db, state)
    save_state(db, state)
    return state


def record_demo_result(db: Session, demo: Match) -> None:
    state = load_state(db) or ensure_tournament(db)
    current = current_bracket_match(state)
    if current is None:
        return

    current["result"] = demo.result
    current["winner"] = demo.winner
    if demo.winner is None:
        current["status"] = "scheduled"
        demo.result = f"{demo.result}. Replay required."
        sync_bracket_rows(db, state)
        save_state(db, state)
        return

    current["status"] = "completed"
    loser = current["team_b"] if demo.winner == current["team_a"] else current["team_a"]
    if loser not in state["eliminated"]:
        state["eliminated"].append(loser)
    if current["stage"] == "final":
        state["champion"] = demo.winner
        demo.result = f"{demo.result}. {demo.winner} are IPL champions."
    else:
        demo.result = f"{demo.result}. {loser} are eliminated."
    current["result"] = demo.result
    _fill_later_rounds(state)
    sync_bracket_rows(db, state)
    save_state(db, state)


def advance_tournament(db: Session, demo: Match) -> bool:
    state = load_state(db)
    if state is None:
        state = ensure_tournament(db)

    if demo.winner is None:
        apply_current_match(db, demo, state, bump_cycle=True)
        demo.status = "live"
        demo.result = None
        demo.winner = None
        current = current_bracket_match(state)
        if current is not None:
            current["status"] = "live"
        sync_bracket_rows(db, state)
        save_state(db, state)
        db.commit()
        return True

    if state.get("champion"):
        state = new_state(season=int(state.get("season", 1)) + 1)
        apply_current_match(db, demo, state, bump_cycle=True)
        demo.status = "live"
        demo.result = None
        demo.winner = None
        current = current_bracket_match(state)
        if current is not None:
            current["status"] = "live"
        sync_bracket_rows(db, state)
        save_state(db, state)
        db.commit()
        return True

    upcoming = _ready_matches(state)
    if not upcoming:
        return False
    nxt = upcoming[0]
    state["current_id"] = nxt["id"]
    nxt["status"] = "live"
    apply_current_match(db, demo, state, bump_cycle=True)
    demo.status = "live"
    demo.result = None
    demo.winner = None
    sync_bracket_rows(db, state)
    save_state(db, state)
    db.commit()
    return True
