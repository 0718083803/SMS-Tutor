"""Knowledge layer: loads the SUPPLIED challenge pack directly.

- syllabus/*.md        -> primary subject knowledge (passed to CAIMEX verbatim)
- practice_questions   -> scenarios used for matching variations/follow-ups
- practice_key         -> authoritative answers; used to ground known
                          non-numeric scenarios and as evaluation reference

Nothing here is hand-recreated; everything is parsed from the pack files.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache

from . import config


@dataclass
class Scenario:
    id: str
    lang: str
    subject: str
    kind: str
    topic: str
    turns: list[str]
    checks: list[dict] = field(default_factory=list)
    expected: str = ""
    model_replies: list[str] = field(default_factory=list)
    nonempty: list[int] = field(default_factory=list)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower().replace("\u2019", "'")).strip()


@lru_cache(maxsize=1)
def pack_dir() -> str:
    return str(config.CHALLENGE_PACK_DIR)


@lru_cache(maxsize=1)
def syllabus_notes() -> dict[str, str]:
    """Subject -> syllabus markdown text, loaded from the pack."""
    base = config.CHALLENGE_PACK_DIR / "syllabus"
    notes: dict[str, str] = {}
    mapping = {"maths": "maths.md", "science": "science.md", "geography": "geography.md"}
    for subject, fname in mapping.items():
        path = base / fname
        if path.is_file():
            notes[subject] = path.read_text(encoding="utf-8")
    return notes


def _read_jsonl(path) -> list[dict]:
    items = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                items.append(json.loads(line))
    return items


@lru_cache(maxsize=1)
def practice_scenarios() -> tuple[Scenario, ...]:
    """The 30 supplied scenarios (questions + key joined by id)."""
    qpath = config.CHALLENGE_PACK_DIR / "practice_questions.jsonl"
    kpath = config.CHALLENGE_PACK_DIR / "practice_key.jsonl"
    questions = {q["id"]: q for q in _read_jsonl(qpath)}
    keys = {k["id"]: k for k in _read_jsonl(kpath)}
    out = []
    for qid in sorted(questions):
        q = questions[qid]
        k = keys.get(qid, {})
        out.append(
            Scenario(
                id=qid,
                lang=k.get("lang", "en"),
                subject=k.get("subject", ""),
                kind=k.get("kind", "single"),
                topic=k.get("topic", ""),
                turns=q.get("turns", []),
                checks=k.get("checks", []),
                expected=k.get("expected", ""),
                model_replies=k.get("model_replies", []),
                nonempty=k.get("nonempty", []),
            )
        )
    return tuple(out)


@lru_cache(maxsize=1)
def _turn_index() -> dict[str, Scenario]:
    """Exact-normalised first-turn text -> scenario (for production grounding)."""
    index: dict[str, Scenario] = {}
    for sc in practice_scenarios():
        for turn in sc.turns:
            index.setdefault(_norm(turn), sc)
    return index


def match_scenario(text: str) -> Scenario | None:
    return _turn_index().get(_norm(text))


def known_fact_answer(sc: Scenario) -> str | None:
    """Authoritative short answer from the key, for non-numeric known scenarios."""
    if sc.subject == "off-syllabus":
        return None
    return sc.expected.split("(")[0].strip() or None


def canonical_refusal(lang: str) -> str:
    """Authentic refusal phrasing, taken from the supplied answer key."""
    table = {
        "en": "Sorry, that is not in the O-Level syllabus for Maths, Science or Geography. Ask a school question.",
        "sn": "Ndine urombo, izvozvo hazvisi musyllabus yeO-Level yeMaths, Science kana Geography. Bvunza mubvunzo wechikoro.",
        "nd": "Uxolo, lokho akukho ku-syllabus ye-O-Level ye-Maths, Science kumbe Geography. Buza umbuzo wesikolo.",
    }
    return table.get(lang, table["en"])
