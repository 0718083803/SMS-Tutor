"""Thin OpenAI-compatible client for CAIMEX. The secret is never passed here.

All AI functionality in this project goes through this module:
- chat completions (answers, refusals, re-explanations, translations)
- speech-to-text (/audio/transcriptions)
- text-to-speech (/audio/speech)
"""
from __future__ import annotations

import httpx

from . import config


class CaimexError(Exception):
    """Safe, user-facing CAIMEX failure (no internal diagnostics leak)."""


# Model that produced the last successful completion (for provenance labels).
LAST_MODEL = ""



def _headers() -> dict[str, str]:
    if not config.CAIMEX_API_KEY:
        raise CaimexError("CAIMEX is not configured.")
    return {
        "Authorization": f"Bearer {config.CAIMEX_API_KEY}",
        "Content-Type": "application/json",
    }


def chat_completion(
    messages: list[dict[str, str]],
    model: str | None = None,
    temperature: float = 0.2,
    max_tokens: int = 160,
) -> str:
    """Chat completion with automatic fallback across the configured model chain."""
    models = [model] if model else [config.CAIMEX_MODEL, *config.CAIMEX_FALLBACK_MODELS]
    last_error: Exception | None = None

    for candidate in models:
        payload = {
            "model": candidate,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        try:
            with httpx.Client(timeout=config.CAIMEX_TIMEOUT_SECONDS) as client:
                response = client.post(
                    f"{config.CAIMEX_BASE_URL}/chat/completions",
                    headers=_headers(),
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            last_error = CaimexError("CAIMEX timed out.")
            continue
        except httpx.RequestError as exc:
            last_error = CaimexError("CAIMEX is unreachable.")
            continue

        if response.status_code in (401, 403):
            raise CaimexError("CAIMEX rejected the credentials.")
        if response.status_code == 429:
            last_error = CaimexError("CAIMEX rate limit reached.")
            continue
        if response.status_code >= 400:
            last_error = CaimexError(f"CAIMEX returned HTTP {response.status_code}.")
            continue

        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            last_error = CaimexError("CAIMEX returned an invalid response.")
            continue

        if not isinstance(content, str) or not content.strip():
            last_error = CaimexError("CAIMEX returned an empty response.")
            continue
        global LAST_MODEL
        LAST_MODEL = candidate
        return content.strip()

    raise last_error or CaimexError("CAIMEX request failed.")


def transcribe_audio(audio_bytes: bytes, filename: str, mime: str) -> str:
    """Speech-to-text via CAIMEX (used for spoken judge prompts)."""
    if not config.CAIMEX_API_KEY:
        raise CaimexError("CAIMEX is not configured.")
    try:
        with httpx.Client(timeout=config.CAIMEX_TIMEOUT_SECONDS * 2) as client:
            response = client.post(
                f"{config.CAIMEX_BASE_URL}/audio/transcriptions",
                headers={"Authorization": f"Bearer {config.CAIMEX_API_KEY}"},
                files={"file": (filename, audio_bytes, mime or "audio/webm")},
                data={"model": config.SPEECH_MODEL},
            )
    except httpx.HTTPError as exc:
        raise CaimexError("Speech service is unreachable.") from exc

    if response.status_code != 200:
        raise CaimexError(f"Speech service returned HTTP {response.status_code}.")
    try:
        text = response.json()["text"]
    except (ValueError, KeyError) as exc:
        raise CaimexError("Speech service returned an invalid response.") from exc
    return (text or "").strip()


def synthesize_speech(text: str, voice: str = "alloy") -> bytes:
    """Text-to-speech via CAIMEX (read-aloud of replies)."""
    if not config.CAIMEX_API_KEY:
        raise CaimexError("CAIMEX is not configured.")
    try:
        with httpx.Client(timeout=config.CAIMEX_TIMEOUT_SECONDS * 2) as client:
            response = client.post(
                f"{config.CAIMEX_BASE_URL}/audio/speech",
                headers=_headers(),
                json={
                    "model": config.TTS_MODEL,
                    "voice": voice,
                    "input": text,
                    "response_format": "mp3",
                },
            )
    except httpx.HTTPError as exc:
        raise CaimexError("Speech service is unreachable.") from exc
    if response.status_code != 200:
        raise CaimexError(f"Speech service returned HTTP {response.status_code}.")
    return response.content
