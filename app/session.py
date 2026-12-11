"""In-memory session store with optional JSON persistence for the record."""
from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import config


@dataclass
class Turn:
    role: str                 # "user" | "tutor"
    text: str
    lang: str = ""
    subject: str = ""
    source: str = ""          # solver | supplied_key | caimex_syllabus | refusal | template | step
    chars: int = 0
    model: str = ""
    latency_ms: int = 0
    meta: dict = field(default_factory=dict)


@dataclass
class Problem:
    kind: str                  # solver kind, e.g. "pythagoras"
    question: str
    answer: str
    steps: list[str]
    step_index: int = 0        # next step to reveal
    step_mode: bool = False


@dataclass
class Session:
    id: str
    created_at: float = field(default_factory=time.time)
    lang: str = "en"           # reply language (auto-detected per turn if "auto")
    forced_lang: str | None = None
    turns: list[Turn] = field(default_factory=list)
    problem: Problem | None = None
    last_subject: str = ""

    def recent_history(self, n: int = config.MAX_HISTORY_TURNS) -> list[Turn]:
        return self.turns[-n:]


class SessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._lock = threading.Lock()

    def create(self) -> Session:
        sid = uuid.uuid4().hex[:12]
        with self._lock:
            self._sessions[sid] = Session(id=sid)
        return self._sessions[sid]

    def get(self, sid: str) -> Session | None:
        with self._lock:
            return self._sessions.get(sid)

    def reset(self, sid: str) -> Session:
        """Drop a session and create a fresh one with the same id."""
        with self._lock:
            self._sessions[sid] = Session(id=sid)
            return self._sessions[sid]

    def persist(self, session: Session, results_dir: Path | None = None) -> None:
        if results_dir is None:
            return
        try:
            results_dir.mkdir(parents=True, exist_ok=True)
            payload = {
                "id": session.id,
                "created_at": session.created_at,
                "turns": [
                    {
                        "role": t.role,
                        "text": t.text,
                        "lang": t.lang,
                        "subject": t.subject,
                        "source": t.source,
                        "chars": t.chars,
                        "model": t.model,
                        "latency_ms": t.latency_ms,
                        "meta": t.meta,
                    }
                    for t in session.turns
                ],
            }
            path = results_dir / f"session_{session.id}.json"
            path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass


STORE = SessionStore()
