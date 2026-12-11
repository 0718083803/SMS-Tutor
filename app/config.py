"""Configuration loaded from environment variables (secrets never in source code)."""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR

# Default location of the supplied SMS-Tutor challenge pack.
DEFAULT_PACK_DIR = (
    Path.home()
    / "Downloads"
    / "CAIMEX Stage 2 - High School"
    / "High School"
    / "SMS-Tutor"
    / "Stage2-HighSchool-SMS-Tutor"
)


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader so the project needs no extra dependency."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv(BASE_DIR / ".env")

CAIMEX_API_KEY = os.getenv("CAIMEX_API_KEY", "").strip()
CAIMEX_BASE_URL = os.getenv("CAIMEX_BASE_URL", "https://api.caimex.ai/v1").rstrip("/")
CAIMEX_MODEL = os.getenv("CAIMEX_MODEL", "qwen3.5-122b").strip()
CAIMEX_TRANSLATION_MODEL = os.getenv("CAIMEX_TRANSLATION_MODEL", "qwen3.5-122b").strip()
CAIMEX_TIMEOUT_SECONDS = float(os.getenv("CAIMEX_TIMEOUT_SECONDS", "30"))

# Fallback chain: if the primary model fails, try these in order.
CAIMEX_FALLBACK_MODELS = [
    m.strip()
    for m in os.getenv(
        "CAIMEX_FALLBACK_MODELS", "deepseek-v4-flash,glm-5.3-flash,caimex/auto"
    ).split(",")
    if m.strip()
]

# Supplied challenge pack (practice questions, answer key, syllabus notes).
CHALLENGE_PACK_DIR = Path(
    os.getenv("CHALLENGE_PACK_DIR", str(DEFAULT_PACK_DIR))
)

MAX_CHARS = 160            # hard SMS limit from the challenge
MAX_RETRIES = 2            # validator retry attempts before safe fallback
MAX_HISTORY_TURNS = 12     # context window kept per session
SPEECH_MODEL = os.getenv("CAIMEX_SPEECH_MODEL", "whisper-1")
TTS_MODEL = os.getenv("CAIMEX_TTS_MODEL", "tts-1")
