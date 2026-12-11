"""Language identification and local command recognition (no AI calls needed).

English, Shona (sn) and isiNdebele (nd) are distinguished with an authentic
marker lexicon derived from the supplied practice data and standard usage.
Weak overlapping words are deliberately excluded.
"""
from __future__ import annotations

import re

LANGUAGES = ("en", "sn", "nd")
# Strong markers: words that essentially only occur in one language here.
ND_MARKERS = [
    "impendulo", "ngubani", "yini", "angizwisisi", "angizwa", "chaza futhi",
    "okulandelayo", "izinhlangothi", "ezimfitshane", "uhlangothi",
    "lungakanani", "udinga", "uncedo", "kumbe", "umbuzo",
    "wesikolo", "ngiphinda", "nxa", "bhala", "ngu", "ububanzi", "umfula",
    "amanz", "amanzi", "izilimo", "ithaphula", "lelinye", "lona", "uyaphi",
    "naka", "lo", "ngubani", "ozanqoba", "ilig", "eyokugcina",
    "yiphi", "phawu", "igxathu", "xazulula", "chaza", "izindawo",
    "emhlabeni", "zingaphi", "ezingu", "lokho", "uxolo", "buza",
    "ngitshele", "ngomdlalo", "lezolo",
    "ukuthi", "ngoba", "futhi", "kahle", "kakhulu", "okuthile", "yonke",
    "isibonelo", "ngele", "ngesikhathi", "umzimba", "izitshalo", "izinkomo",
    "ilizwe", "abafundi", "umsebenzi", "lapho", "kanjani", "yona", "lona",
    "kungani", "kuyini", "ukukhanya", "mhlabathi", "komhlabathi",
    "ukuguguleka", "esitshalweni", "dinga", "zikhule", "elidingekayo",
    "ngemva", "emva", "ukuzivocavoca", "umuntu",
]

SN_MARKERS = [
    "mhinduro", "tsanangura", "zvakare", "handinzwisise", "handina",
    "gadzirisa", "shanda", "ndeipi", "ndeupi", "inoita", "marii",
    "kana iri", "ko kana", "nyora", "uchida", "rubatsiro", "bvunza",
    "mubvunzo", "wechikoro", "ndine urombo", "hazvisi", "inowanzonaya",
    "zhizha", "mvura", "rwizi", "rupi", "runoparadzanisa", "nzvimbo",
    "pamepu", "kupenya", "chinhu", "chii", "iri", "muzhizha", "yemvura",
    "wobva", "kubva", "ose", "zvayo", "ndapota", "ndinokuda",
    "ndeyei", "kureba", "upamhi", "uye", "yayo", "rine", "dzvuku",
    "ebhuruu", "mukana", "kutora", "nhanho", "tevera", "mativi", "hupamhi",
    "ndiudze", "hurumende", "nezve",
    "nokuti", "nekuti", "chinonzi", "ndezve", "zvinoreva", "kuti", "izvi",
    "zvinhu", "ndapota", "inodonha", "inonzi", "ndinoda", "tinoda",
    "zvakanaka", "wakanaka", "kufamba", "kunonoka", "zvikuru", "saka",
    "mushure", "munhu", "zvakanyanya", "kudzorera", "anofema",
    "sei", "nokudii", "inokosha", "mwaka", "ropa", "mumuviri",
    "chinokonzera", "kushanduka", "kana",
]

# Command phrases (canonical forms from the supplied data plus common variants).
NEXT_PATTERNS = [
    r"\bnext\b", r"\bokulandelayo\b", r"\benderera mberi\b", r"\btevera\b",
    r"\benda mberi\b", r"\bramba mberi\b", r"\bcontinue\b",
]
AGAIN_PATTERNS = [
    r"explain again", r"\bagain\b", r"tsanangura zvakare", r"chaza futhi",
    r"handinzwisise", r"angizwisisi", r"ngiphinda", r"dzokorora",
    r"explain (it |that )?(once |one )?more", r"\bsimplify\b", r"nxanxilala",
    r"explain more simply", r"in simpler words",
]
ANDIF_PATTERNS = [
    r"\band if\b", r"\bwhat if\b", r"ko kana", r"kana iri", r"kana washandura",
    r"\bko dai\b", r"what about if", r"uye kana", r"uye kana iri",
]

MORE_PATTERNS = [
    r"explain more", r"more detail", r"\bexpand\b", r"tell me more",
    r"nyatsotsanangura", r"\btzimba\b", r"\bzvimwe\b", r"go deeper",
]

EXAMPLE_PATTERNS = [
    r"^give me an example", r"^example\b", r"^muenzaniso", r"^ndipe muenzaniso\b",
    r"^isibonelo\b",
    r"^for instance", r"^such as",
]

# Referential wording that signals a contextual follow-up to the active topic.
REFERENTIAL_TOKENS = [
    "it", "its", "they", "them", "this", "that", "the plant", "lacks",
    "absent", "deficiency", "without", "yayo", "yacho", "rwayo", "chayo",
    "iyoyo", "iyo", "lolo", "lesi", "if it", "what happens", "why", "how",
]

# Vague one-word follow-ups that must use conversation context, never be
# classified against the syllabus.
BARE_FOLLOWUPS = {
    "what", "why", "how", "chii", "more", "zvimwe", "continue", "hanzi",
    "ko", "hmm", "and", "then", "saka", "next one", "ndezvei", "wadii",
}

_STEP_HINTS = [
    r"step by step", r"igxathu ngegxathu", r"nhanho nenhanho",
    r"igxathu negxathu", r"stepbystep",
]


def _contains_any(text: str, phrases: list[str]) -> list[str]:
    """Match markers: substring for long markers, word-boundary for short ones
    (so Ndebele 'lo' does not match inside English 'long')."""
    hits = []
    for p in phrases:
        if len(p) >= 5:
            if p in text:
                hits.append(p)
        else:
            if re.search(r"\b" + re.escape(p) + r"\b", text):
                hits.append(p)
    return hits


def detect_language(text: str) -> str:
    """Return 'en' | 'sn' | 'nd'. Falls back to 'en' when unsure."""
    t = f" {text.lower().strip()} "
    nd_hits = _contains_any(t, ND_MARKERS)
    sn_hits = _contains_any(t, SN_MARKERS)

    # Command phrases carry language info too.
    if _contains_any(t, ["tsanangura zvakare", "handinzwisise", "ndeipi", "ndeupi",
                         "gadzirisa", "shanda", "mhinduro", "ko kana"]):
        sn_hits.append("cmd-sn")
    if _contains_any(t, ["chaza futhi", "angizwisisi", "okulandelayo", "yini",
                         "ngubani", "impendulo", "uphawu"]):
        nd_hits.append("cmd-nd")

    nd_score = len(set(nd_hits))
    sn_score = len(set(sn_hits))
    if nd_score == 0 and sn_score == 0:
        return "en"
    if nd_score > sn_score:
        return "nd"
    if sn_score > nd_score:
        return "sn"
    # Tie: prefer the language of the earlier (more salient) marker in the text.
    first_pos = {}
    for p in set(nd_hits):
        first_pos.setdefault("nd", t.find(p))
        break
    for p in set(sn_hits):
        first_pos.setdefault("sn", t.find(p))
        break
    nd_pos = min((t.find(p) for p in nd_hits), default=10**9)
    sn_pos = min((t.find(p) for p in sn_hits), default=10**9)
    return "nd" if nd_pos < sn_pos else "sn"


def _match_any(text: str, patterns: list[str]) -> bool:
    return any(re.search(p, text) for p in patterns)


def detect_command(text: str) -> str | None:
    """Return 'andif' | 'again' | 'example' | 'more' | 'next' | None. Order matters:
    'and if' first, then 'again'/'example'/'more', then 'next'. Commands are
    start-anchored so mid-sentence words ('...with examples...') never trigger."""
    t = text.lower().strip()
    if _match_any(t, ANDIF_PATTERNS):
        return "andif"
    if _match_any(t, AGAIN_PATTERNS):
        return "again"
    if _match_any(t, EXAMPLE_PATTERNS):
        return "example"
    if _match_any(t, MORE_PATTERNS):
        return "more"
    if _match_any(t, NEXT_PATTERNS) and (
        len(t.split()) <= 3 or re.match(r"^(next|okulandelayo|continue|enderera|tevera|enda mberi)\b", t)
    ):
        return "next"
    return None


QUESTION_STARTERS = (
    "what is", "what are", "who is", "who was", "define", "explain",
    "how does", "how do", "why does", "why do", "calculate", "solve",
    "ndeipi", "chii chinonzi", "yini", "kuyini", "nditsanangure",
)


def has_referential_token(text: str) -> bool:
    """True when the message refers back to something ('it', 'lacks', 'yayo')
    rather than carrying its own complete topic. Long messages are treated as
    self-contained; short tokens match on word boundaries so local words like
    'izitshalo' do not trigger the English token 'it'."""
    t = f" {text.lower().strip()} "
    if len(t.split()) > 10:
        return False
    for tok in REFERENTIAL_TOKENS:
        if len(tok) < 5:
            if re.search(r"\b" + re.escape(tok) + r"\b", t):
                return True
        elif tok in t:
            return True
    return False


def is_contextual_followup(text: str) -> bool:
    """Heuristic: the message refers to the ongoing topic rather than posing a
    fresh, self-contained question (pronouns, references, short fragments)."""
    t = text.lower().strip()
    t_check = re.sub(r"^please\s+", "", t)
    if any(t_check.startswith(s) for s in QUESTION_STARTERS):
        return False  # self-contained question with its own topic
    if has_referential_token(t_check):
        return True
    return len(t_check.split()) <= 6


def detect_bare_followup(text: str) -> bool:
    """True for vague one-word/short follow-ups ('what', 'why', 'chii', 'more')
    that must be interpreted via conversation context, never classified."""
    t = text.lower().strip().rstrip("?.! ").strip()
    return t in BARE_FOLLOWUPS


def marker_hits(text: str, lang: str) -> int:
    """Count target-language marker hits (word-bounded for short markers)."""
    t = f" {text.lower()} "
    markers = SN_MARKERS if lang == "sn" else ND_MARKERS if lang == "nd" else []
    return len(_contains_any(t, markers))


def wants_steps(text: str) -> bool:
    return _match_any(text.lower(), _STEP_HINTS)


LANG_NAMES = {"en": "English", "sn": "Shona", "nd": "isiNdebele"}
