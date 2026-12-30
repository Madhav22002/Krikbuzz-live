from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.llm import complete
from app.models import Ball, InningsSummary, Match
from app.scoring import innings_complete, innings_score
from app.serialize import load_match_balls


def _innings_balls(balls: list[Ball], cycle: int, innings: int) -> list[Ball]:
    return [ball for ball in balls if ball.cycle == cycle and ball.innings == innings]


def innings_just_finished(balls: list[Ball], cycle: int) -> int | None:
    if not balls:
        return None
    last = balls[-1]
    if last.cycle != cycle:
        return None
    first = innings_score(balls, cycle, 1)
    if last.innings == 1 and innings_complete(first):
        return 1
    if last.innings == 2:
        second = innings_score(balls, cycle, 2)
        if innings_complete(second) or second.runs > first.runs:
            return 2
    return None


def build_highlights(balls: list[Ball], cycle: int, innings: int) -> list[str]:
    innings_balls = _innings_balls(balls, cycle, innings)
    batting: dict[str, int] = defaultdict(int)
    bowling: dict[str, dict[str, int]] = defaultdict(lambda: {"wickets": 0, "runs": 0})
    over_runs: dict[int, int] = defaultdict(int)
    for ball in innings_balls:
        if ball.batter:
            batting[ball.batter] += ball.runs_off_bat
        if ball.bowler:
            bowling[ball.bowler]["runs"] += ball.runs_off_bat + ball.extras
            if ball.wicket:
                bowling[ball.bowler]["wickets"] += 1
        over_runs[ball.over_number] += ball.runs_off_bat + ball.extras

    highlights: list[str] = []
    if batting:
        name = max(batting, key=batting.get)
        highlights.append(f"{name} top-scored with {batting[name]} runs.")
    if bowling:
        name = max(bowling, key=lambda item: (bowling[item]["wickets"], -bowling[item]["runs"]))
        row = bowling[name]
        wicket_word = "wicket" if row["wickets"] == 1 else "wickets"
        highlights.append(f"{name} took {row['wickets']} {wicket_word} for {row['runs']} runs.")
    if over_runs:
        over_number = max(over_runs, key=over_runs.get)
        highlights.append(f"Over {over_number + 1} was the most expensive, conceding {over_runs[over_number]} runs.")
    while len(highlights) < 3:
        highlights.append("The innings ended with too little stored data for another highlight.")
    return highlights[:3]


def template_summary(match: Match, balls: list[Ball], cycle: int, innings: int, highlights: list[str]) -> str:
    score = innings_score(balls, cycle, innings)
    batting_team = match.team_a if innings == 1 else match.team_b
    return (
        f"{batting_team} finished innings {innings} on {score.runs}/{score.wickets} "
        f"after {score.overs} overs. {' '.join(highlights)}"
    )


@dataclass
class InningsSummaryDraft:
    match_id: str
    cycle: int
    innings: int
    summary: str
    highlights: list[str]
    prompt: str


def prepare_innings_summary(db: Session, match: Match) -> InningsSummaryDraft | None:
    balls = load_match_balls(db, match.id)
    innings = innings_just_finished(balls, match.cycle)
    if innings is None:
        return None
    existing = db.scalar(
        select(InningsSummary).where(
            InningsSummary.match_id == match.id,
            InningsSummary.cycle == match.cycle,
            InningsSummary.innings == innings,
        )
    )
    if existing is not None:
        return None

    highlights = build_highlights(balls, match.cycle, innings)
    summary = template_summary(match, balls, match.cycle, innings, highlights)
    prompt = (
        "Write a two-sentence cricket innings summary using only these facts. "
        "Do not invent numbers or players.\n"
        f"{summary}"
    )
    return InningsSummaryDraft(
        match_id=match.id,
        cycle=match.cycle,
        innings=innings,
        summary=summary,
        highlights=highlights,
        prompt=prompt,
    )


def store_innings_summary(db: Session, draft: InningsSummaryDraft, summary: str) -> InningsSummary | None:
    existing = db.scalar(
        select(InningsSummary).where(
            InningsSummary.match_id == draft.match_id,
            InningsSummary.cycle == draft.cycle,
            InningsSummary.innings == draft.innings,
        )
    )
    if existing is not None:
        return None
    row = InningsSummary(
        match_id=draft.match_id,
        cycle=draft.cycle,
        innings=draft.innings,
        summary=summary,
        highlight_one=draft.highlights[0],
        highlight_two=draft.highlights[1],
        highlight_three=draft.highlights[2],
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


async def maybe_store_innings_summary(db: Session, match: Match) -> InningsSummary | None:
    draft = prepare_innings_summary(db, match)
    if draft is None:
        return None
    generated = await complete(draft.prompt)
    summary = generated.splitlines()[0][:500] if generated else draft.summary
    return store_innings_summary(db, draft, summary)


def summary_payload(row: InningsSummary) -> dict:
    return {
        "type": "innings_summary",
        "cycle": row.cycle,
        "innings": row.innings,
        "summary": row.summary,
        "highlights": [row.highlight_one, row.highlight_two, row.highlight_three],
    }
