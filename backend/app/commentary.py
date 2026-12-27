from app.llm import complete
from app.models import Ball


def template_line(ball: Ball) -> str:
    if ball.wicket:
        return f"{ball.bowler} strikes, {ball.batter} is out."
    if ball.extra_type == "WIDE":
        return f"Wide from {ball.bowler}, one extra."
    if ball.extra_type == "NO_BALL":
        return f"No ball from {ball.bowler}."
    if ball.runs_off_bat == 0:
        return f"{ball.batter} defends {ball.bowler}."
    if ball.runs_off_bat == 4:
        return f"Four! {ball.batter} finds the boundary off {ball.bowler}."
    if ball.runs_off_bat == 6:
        return f"Six! {ball.batter} clears the rope off {ball.bowler}."
    return f"{ball.batter} takes {ball.runs_off_bat} off {ball.bowler}."


async def generate_commentary(ball: Ball) -> str:
    prompt = (
        "Write one short cricket commentary line using only this ball data. "
        "Do not invent stats or other balls.\n"
        f"batter={ball.batter}, bowler={ball.bowler}, runs_off_bat={ball.runs_off_bat}, "
        f"extras={ball.extras}, extra_type={ball.extra_type}, wicket={ball.wicket}, "
        f"innings={ball.innings}, over={ball.over_number}, ball={ball.ball_in_over}"
    )
    text = await complete(prompt)
    if not text:
        return template_line(ball)
    return text.splitlines()[0][:240]
