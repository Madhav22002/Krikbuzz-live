import json
from typing import Any

import httpx

from app.config import get_settings

GEMINI_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
    "gemini-3.8-flash",
    "gemini-flash-latest",
)


async def complete(prompt: str) -> str | None:
    settings = get_settings()
    try:
        if settings.llm_provider == "gemini" and settings.gemini_api_key:
            return await gemini_complete(prompt)
        if settings.groq_api_key:
            return await _groq(prompt, settings.groq_api_key)
        if settings.gemini_api_key:
            return await gemini_complete(prompt)
    except Exception:
        return None
    return None


async def gemini_complete(prompt: str, system: str | None = None) -> str | None:
    return await _gemini_with_fallback(prompt, system)


async def gemini_complete_audio(
    prompt: str,
    audio_base64: str,
    mime_type: str,
    system: str | None = None,
) -> str | None:
    audio_part = {"inline_data": {"mime_type": mime_type, "data": audio_base64}}
    return await _gemini_with_fallback(prompt, system, extra_parts=[audio_part])


async def _gemini_with_fallback(
    prompt: str,
    system: str | None = None,
    extra_parts: list[dict[str, Any]] | None = None,
) -> str | None:
    settings = get_settings()
    if not settings.gemini_api_key:
        return None
    models = [settings.gemini_model] if settings.gemini_model else []
    models.extend(model for model in GEMINI_MODELS if model not in models)
    for model in models:
        try:
            text = await _gemini(prompt, settings.gemini_api_key, model, system, extra_parts)
            if text:
                return text
        except Exception:
            continue
    return None


async def _groq(prompt: str, api_key: str) -> str | None:
    async with httpx.AsyncClient(timeout=8) as client:
        response = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": "llama-3.1-8b-instant",
                "temperature": 0,
                "messages": [{"role": "user", "content": prompt}],
            },
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"].strip()


async def _gemini(
    prompt: str,
    api_key: str,
    model: str,
    system: str | None,
    extra_parts: list[dict[str, Any]] | None = None,
) -> str | None:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    parts: list[dict[str, Any]] = [{"text": prompt}]
    if extra_parts:
        parts.extend(extra_parts)
    payload: dict[str, Any] = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"thinkingConfig": {"thinkingLevel": "low"}},
    }
    if system:
        payload["system_instruction"] = {"parts": [{"text": system}]}
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            url,
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            json=payload,
        )
        if response.status_code == 404:
            raise RuntimeError(f"Gemini model {model} was not found")
        response.raise_for_status()
        return _gemini_text(response.json())


def _gemini_text(data: dict[str, Any]) -> str | None:
    candidates = data.get("candidates") or []
    if not candidates:
        return None
    parts = ((candidates[0] or {}).get("content") or {}).get("parts") or []
    texts = [str(part.get("text", "")) for part in parts if part.get("text")]
    text = "".join(texts).strip()
    return text or None


def parse_json_object(text: str) -> dict | None:
    try:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1:
            return None
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
