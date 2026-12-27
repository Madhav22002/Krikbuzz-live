from collections import defaultdict

from sqlalchemy.orm import Session

from app.llm import complete, gemini_complete, gemini_complete_audio, parse_json_object
from app.models import Ball, Match
from app.scoring import current_score
from app.serialize import load_scorecard_balls

QUERIES = {
    "current_score": "runs, wickets, overs and run rate for the current innings",
    "top_scorer": "batter with the most runs off the bat in the current cycle",
    "top_wicket_taker": "bowler with the most wickets in the current cycle",
    "last_ball": "the most recent ball",
    "innings_count": "how many balls have been stored",
}

ASK_SYSTEM = (
    "You are the Ask assistant for Krikbuzz Live, a live cricket match centre. "
    "Answer only from the match data provided. "
    "Use the current cycle unless the question asks about an earlier cycle. "
    "If the data does not contain the answer, say you cannot answer that from this match. "
    "Keep the reply short and spoken-friendly: one to three sentences, no markdown."
)


def _cycle_balls(db: Session, match: Match) -> list[Ball]:
    balls = load_scorecard_balls(db, match)
    cycle = balls[-1].cycle if balls else match.cycle
    return [ball for ball in balls if ball.cycle == cycle]


def run_query(db: Session, match: Match, query_id: str) -> dict | None:
    balls = load_scorecard_balls(db, match)
    cycle_balls = _cycle_balls(db, match)
    if query_id == "current_score":
        score = current_score(balls, match.cycle)
        return {
            "runs": score.runs,
            "wickets": score.wickets,
            "overs": score.overs,
            "run_rate": score.run_rate,
            "innings": score.innings,
        }
    if query_id == "top_scorer":
        totals: dict[str, int] = defaultdict(int)
        for ball in cycle_balls:
            if ball.batter:
                totals[ball.batter] += ball.runs_off_bat
        if not totals:
            return None
        name = max(totals, key=totals.get)
        return {"batter": name, "runs": totals[name]}
    if query_id == "top_wicket_taker":
        totals = defaultdict(int)
        for ball in cycle_balls:
            if ball.wicket and ball.bowler:
                totals[ball.bowler] += 1
        if not totals:
            return None
        name = max(totals, key=totals.get)
        return {"bowler": name, "wickets": totals[name]}
    if query_id == "last_ball":
        if not balls:
            return None
        ball = balls[-1]
        return {
            "seq": ball.seq,
            "batter": ball.batter,
            "bowler": ball.bowler,
            "runs_off_bat": ball.runs_off_bat,
            "extras": ball.extras,
            "wicket": ball.wicket,
        }
    if query_id == "innings_count":
        return {"balls": len(balls)}
    return None


UNKNOWN_STATS = (
    "average",
    "strike rate",
    "ranking",
    "world cup",
    "career",
    "weather",
    "who will win",
    "orange cap",
    "purple cap",
    "points table",
    "mvp",
    "player of the match",
)


def unknown_stat_question(question: str) -> bool:
    text = question.lower()
    return any(phrase in text for phrase in UNKNOWN_STATS)


def keyword_query(question: str) -> str | None:
    text = question.lower()
    if any(word in text for word in ["top scorer", "most runs", "highest score", "sabse zyada run"]):
        return "top_scorer"
    if any(word in text for word in ["top wicket", "most wickets", "best bowler"]):
        return "top_wicket_taker"
    if any(word in text for word in ["last ball", "latest ball", "pichli ball"]):
        return "last_ball"
    if any(word in text for word in ["how many balls", "ball count"]):
        return "innings_count"
    if any(word in text for word in ["score", "run rate", "wicket", "overs", "scoreboard"]):
        return "current_score"
    return None


def phrase(query_id: str, result: dict) -> str:
    if query_id == "current_score":
        return (
            f"The score is {result['runs']}/{result['wickets']} "
            f"after {result['overs']} overs, run rate {result['run_rate']}."
        )
    if query_id == "top_scorer":
        return f"{result['batter']} is the top scorer with {result['runs']} runs."
    if query_id == "top_wicket_taker":
        return f"{result['bowler']} has taken the most wickets: {result['wickets']}."
    if query_id == "last_ball":
        return (
            f"Last ball seq {result['seq']}: {result['batter']} faced {result['bowler']}, "
            f"{result['runs_off_bat']} off the bat, extras {result['extras']}, wicket={result['wicket']}."
        )
    if query_id == "innings_count":
        return f"{result['balls']} balls are stored for this match."
    return "I cannot answer that from the stored match data."


def _innings_card(cycle_balls: list[Ball], innings: int) -> tuple[dict[str, dict[str, int]], dict[str, dict[str, int]]]:
    batting: dict[str, dict[str, int]] = defaultdict(lambda: {"runs": 0, "balls": 0, "fours": 0, "sixes": 0})
    bowling: dict[str, dict[str, int]] = defaultdict(lambda: {"runs": 0, "balls": 0, "wickets": 0})
    for ball in cycle_balls:
        if ball.innings != innings:
            continue
        if ball.batter:
            batting[ball.batter]["runs"] += ball.runs_off_bat
            if ball.is_legal:
                batting[ball.batter]["balls"] += 1
            if ball.runs_off_bat == 4:
                batting[ball.batter]["fours"] += 1
            if ball.runs_off_bat == 6:
                batting[ball.batter]["sixes"] += 1
        if ball.bowler:
            bowling[ball.bowler]["runs"] += ball.runs_off_bat + ball.extras
            if ball.is_legal:
                bowling[ball.bowler]["balls"] += 1
            if ball.wicket:
                bowling[ball.bowler]["wickets"] += 1
    return batting, bowling


def _append_card(lines: list[str], title: str, batting: dict[str, dict[str, int]], bowling: dict[str, dict[str, int]]) -> None:
    lines.append(f"{title} batting:")
    if batting:
        for name, row in sorted(batting.items(), key=lambda item: item[1]["runs"], reverse=True):
            lines.append(
                f"- {name}: {row['runs']} runs, {row['balls']} balls, {row['fours']} fours, {row['sixes']} sixes"
            )
    else:
        lines.append("- none yet")
    lines.append(f"{title} bowling:")
    if bowling:
        for name, row in sorted(bowling.items(), key=lambda item: item[1]["wickets"], reverse=True):
            overs = f"{row['balls'] // 6}.{row['balls'] % 6}"
            lines.append(f"- {name}: {overs} overs, {row['runs']} runs, {row['wickets']} wickets")
    else:
        lines.append("- none yet")


def match_snapshot(db: Session, match: Match) -> str:
    balls = load_scorecard_balls(db, match)
    score = current_score(balls, match.cycle)
    cycle = balls[-1].cycle if balls else match.cycle
    cycle_balls = [ball for ball in balls if ball.cycle == cycle]
    innings_balls = [ball for ball in cycle_balls if ball.innings == score.innings]
    last = balls[-1] if balls else None
    this_over = []
    if last:
        this_over = [
            ball
            for ball in innings_balls
            if ball.over_number == last.over_number
        ]
    recent = balls[-12:]
    lines = [
        f"Match: {match.name} ({match.format}), {match.team_a} vs {match.team_b}, status {match.status}.",
        f"Result: {match.result}." if match.result else "Result: match still in progress.",
        f"Cycle {cycle}, innings {score.innings}, score {score.runs}/{score.wickets}, overs {score.overs}, run rate {score.run_rate}.",
    ]
    if last:
        lines.append("Last ball:")
        lines.append(_ball_line(last))
    innings_numbers = sorted({ball.innings for ball in cycle_balls}) or [score.innings]
    for innings in innings_numbers:
        batting, bowling = _innings_card(cycle_balls, innings)
        _append_card(lines, f"Innings {innings}", batting, bowling)
    lines.append("This over:")
    if this_over:
        for ball in this_over:
            lines.append(_ball_line(ball))
    else:
        lines.append("- none yet")
    lines.append("Recent balls:")
    if recent:
        for ball in recent:
            lines.append(_ball_line(ball))
    else:
        lines.append("- none yet")
    return "\n".join(lines)


def _ball_line(ball: Ball) -> str:
    outcome = "wicket" if ball.wicket else f"{ball.runs_off_bat} off the bat, extras {ball.extras} {ball.extra_type}"
    commentary = f" | {ball.commentary}" if ball.commentary else ""
    return (
        f"- seq {ball.seq}, cycle {ball.cycle}, innings {ball.innings}, "
        f"over {ball.over_number + 1}.{ball.ball_in_over}: {ball.batter} vs {ball.bowler}, {outcome}{commentary}"
    )


async def choose_query(question: str) -> str | None:
    catalog = "\n".join(f"- {key}: {value}" for key, value in QUERIES.items())
    prompt = (
        "Pick one query id from the list that can answer the question, or refuse.\n"
        f"{catalog}\n"
        'Reply JSON only: {"query_id":"..."} or {"refuse": true}.\n'
        f"Question: {question}"
    )
    raw = await complete(prompt)
    if raw:
        parsed = parse_json_object(raw)
        if parsed:
            if parsed.get("refuse"):
                return None
            query_id = parsed.get("query_id")
            if query_id in QUERIES:
                return query_id
    return keyword_query(question)


def _gemini_refused(answer: str) -> bool:
    text = answer.lower()
    return any(
        phrase in text
        for phrase in (
            "cannot answer",
            "can't answer",
            "can not answer",
            "not enough stored data",
            "cannot be answered",
        )
    )


def _grounded_answer(db: Session, match: Match, question: str) -> str | None:
    query_id = keyword_query(question)
    if query_id is None:
        return None
    result = run_query(db, match, query_id)
    if result is None:
        return "There is not enough stored data to answer that yet."
    return phrase(query_id, result)


async def answer_question(db: Session, match: Match, question: str) -> str:
    if unknown_stat_question(question):
        return "I cannot answer that from this match. Ask about the stored score, wickets, overs, batters, or bowlers."
    grounded = _grounded_answer(db, match, question)
    if grounded:
        return grounded
    snapshot = match_snapshot(db, match)
    gemini_answer = await gemini_complete(
        f"Match data from the Krikbuzz Live project:\n{snapshot}\n\nQuestion: {question}",
        system=ASK_SYSTEM,
    )
    if gemini_answer and not _gemini_refused(gemini_answer):
        return gemini_answer[:800]
    query_id = await choose_query(question)
    if query_id is None:
        return gemini_answer[:800] if gemini_answer else "I can only answer from stored match data, and this question cannot be answered from it."
    result = run_query(db, match, query_id)
    if result is None:
        return "There is not enough stored data to answer that yet."
    return phrase(query_id, result)


async def answer_spoken_question(
    db: Session,
    match: Match,
    audio_base64: str,
    mime_type: str,
) -> tuple[str, str] | None:
    snapshot = match_snapshot(db, match)
    raw = await gemini_complete_audio(
        (
            "Listen to the spoken question and answer it from the Krikbuzz Live match data.\n"
            "If the audio is silent or you cannot hear a question, do not invent one.\n"
            f"Match data:\n{snapshot}\n"
            'Reply JSON only: {"question":"transcript of the question","answer":"short spoken answer"}. '
            'If nothing was asked, reply {"question":"","answer":"I could not hear a question."}'
        ),
        audio_base64,
        mime_type,
        system=ASK_SYSTEM,
    )
    if not raw:
        return None
    parsed = parse_json_object(raw)
    if parsed and parsed.get("answer"):
        question = str(parsed.get("question") or "Voice question").strip() or "Voice question"
        grounded = _grounded_answer(db, match, question)
        if grounded:
            return question, grounded
        return question, str(parsed["answer"]).strip()[:800]
    return "Voice question", raw[:800]
