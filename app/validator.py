"""Response validator: enforces the 160-character limit, language fit and
answer presence. On failure the engine retries CAIMEX with a shorter/stricter
instruction, then falls back to a safe template that always complies.

It NEVER blindly truncates an explanation.
"""
from __future__ import annotations

import re

from . import language as langs
from . import config

# Authentic tutor phrasing (from the supplied answer key style) used for
# deterministic fallbacks. The exact answer is always inserted.
_FALLBACK_TEMPLATES = {
    "en": "The answer is {answer}. Reply 'explain again' if you need help.",
    "sn": "Mhinduro ndi {answer}. Nyora 'tsanangura zvakare' kana uchida rubatsiro.",
    "nd": "Impendulo ngu {answer}. Bhala 'chaza futhi' nxa udinga uncedo.",
}

_ANNOTATION_RE = re.compile(
    r"\s*\(\s*\d+\s*(?:chars?|characters?|karacteri?)\s*\)\s*", re.IGNORECASE
)

# Common English function words: strong evidence a reply is English.
_ENGLISH_WORDS = {
    "the", "is", "are", "was", "were", "what", "how", "why", "when", "where",
    "which", "who", "you", "your", "it", "its", "this", "that", "these",
    "those", "and", "or", "of", "to", "for", "with", "by", "from", "in", "on",
    "at", "if", "then", "than", "so", "because", "answer", "reply", "send",
    "need", "help", "question", "problem", "step", "next", "again", "more",
    "simple", "simpler", "explain", "means", "mean", "called", "about",
    "into", "use", "using", "used", "can", "will", "would", "should",
}


def strip_annotations(text: str) -> str:
    """Remove model artifacts like '(49 chars)' and stray labels."""
    text = _ANNOTATION_RE.sub(" ", text)
    text = re.sub(r"^\s*(?:ANSWER|Reply)\s*:\s*", "", text, flags=re.IGNORECASE)
    return text.strip()


def template_fallback(answer: str, lang: str) -> str:
    return _FALLBACK_TEMPLATES.get(lang, _FALLBACK_TEMPLATES["en"]).format(answer=answer)


def check_length(text: str) -> bool:
    return len(text) <= config.MAX_CHARS


def check_text_quality(text: str) -> bool:
    if "\ufffd" in text:
        return False
    normalized = re.sub(r"[^\w\s]", " ", text.lower())
    return not re.search(r"\b(\w+(?:\s+\w+){0,2})\s+\1\b", normalized)


def language_fit(text: str, lang: str) -> bool:
    """Validate the ACTUAL language of the reply (challenge contract).

    A valid sn/nd reply must contain at least one target-language marker AND
    must not be an English sentence (>= 3 distinct English function words).
    This catches both fully-English replies and English answers with a
    Shona/Ndebele frame bolted on.
    """
    t = f" {text.lower()} "
    if lang == "en":
        # Accept unless dominated by sn/nd markers.
        hits = [p for p in langs.SN_MARKERS + langs.ND_MARKERS if len(p) >= 5 and p in t]
        return len(hits) <= 1

    words = set(re.findall(r"[a-z']+", t))
    english_hits = len(words & _ENGLISH_WORDS)
    if english_hits >= 3:
        return False

    # Must show real target-language structure, not just borrowed terms.
    if langs.marker_hits(text, lang) < 1:
        return False

    # Strong cross-language markers (substring, length>=5 to be safe).
    other = langs.ND_MARKERS if lang == "sn" else langs.SN_MARKERS
    cross = [p for p in other if len(p) >= 5 and p in t]
    if len(cross) >= 2:
        return False
    return True


def contains_answer(text: str, answer: str) -> bool:
    """Case-insensitive containment of the core answer tokens."""
    if not answer:
        return True
    a = answer.lower()
    t = text.lower()
    if a in t:
        return True
    # allow units/spacing variations: compare on the numeric/symbol core
    core = a.replace("cm", "").replace("km", "").replace("sq", "").replace(" ", "").strip()
    tc = t.replace("cm", "").replace("km", "").replace("sq", "").replace(" ", "")
    return bool(core) and core in tc


def validate(text: str, lang: str, answer: str | None = None) -> dict:
    return {
        "length_ok": check_length(text),
        "language_ok": language_fit(text, lang),
        "answer_ok": contains_answer(text, answer) if answer else True,
        "quality_ok": check_text_quality(text),
    }
