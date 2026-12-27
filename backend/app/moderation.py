import re

from app.llm import complete, parse_json_object

BLOCKLIST = [
    "idiot",
    "stupid",
    "hate",
    "kill",
    "rape",
    "slut",
    "fuck",
    "shit",
    "bitch",
    "chutiya",
    "madarchod",
    "behenchod",
    "bhenchod",
    "gandu",
    "harami",
    "kutta",
    "kamina",
    "randi",
    "saala",
    "bsdk",
    "mc",
    "bc",
    "chutia",
]


def local_block(text: str) -> bool:
    lowered = text.lower()
    return any(re.search(rf"\b{re.escape(word)}\b", lowered) for word in BLOCKLIST)


async def is_abusive(text: str) -> bool:
    prompt = (
        "You moderate cricket fan chat. Reply JSON only: "
        '{"abuse": true} or {"abuse": false}. '
        "Mark abuse for insults, hate, threats, or sexual content in English, Hindi, or Hinglish.\n"
        f"Message: {text}"
    )
    raw = await complete(prompt)
    if raw:
        parsed = parse_json_object(raw)
        if parsed is not None and "abuse" in parsed:
            return bool(parsed["abuse"])
    return local_block(text)
