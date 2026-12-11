"""The tutor engine: orchestrates language detection, deterministic solving,
supplied-scenario grounding, CAIMEX generation, commands and validation.

Knowledge priority (challenge requirement):
  1. supplied practice data / answer key  -> grounded known scenarios
  2. supplied syllabus notes              -> grounding for unfamiliar questions
  3. CAIMEX model knowledge               -> clearly in-syllabus questions
  4. outside scope                        -> polite refusal in learner's language
"""
from __future__ import annotations

import math
import re
import time

from . import caimex
from . import config
from . import knowledge
from . import language as langs
from . import solver as solvers
from . import terminology
from . import validator
from .session import Problem, Session, Turn

GEN_MAX_ATTEMPTS = config.MAX_RETRIES


# --------------------------------------------------------------------------
# CAIMEX prompt builders (wording anchored on authentic supplied style)
# --------------------------------------------------------------------------

_STYLE_EXAMPLES = {
    "en": [
        "The answer is 26 cm. Reply 'explain again' if you need help.",
        "The answer is 4/7. Reply 'explain again' if you need help.",
        "The answer is soil erosion, the washing away of top soil. Reply 'explain again' if you need help.",
        "Lake Kariba provides hydroelectric power, fishing and tourism on the Zambezi.",
    ],
    "sn": [
        "Mhinduro ndi 13/36. Nyora 'tsanangura zvakare' kana uchida rubatsiro.",
        "Mhinduro ndi Limpopo, rwizi runoparadzanisa Zimbabwe neSouth Africa.",
        "Mhinduro ndi 6 nokuti 15% ye40 = 6.",
        "Mhinduro ndi photosynthesis: miti inoshandisa chiedza, carbon dioxide nemvura kugadzira chikafu, ichiburitsa oxygen.",
        "Mvura painopisa, inoshanduka kuita mhute inokwira mudenga.",
        "Mwaka unoshanduka nokuti Pasi rakarerekera paaxis yaro; nzvimbo dzinowana chiedza nekupisa kwakasiyana.",
    ],
    "nd": [
        "Impendulo ngu 25 cm. Bhala 'chaza futhi' nxa udinga uncedo.",
        "Impendulo ngu potassium, i-element elophawu lwe-K.",
        "Isimboli se-potassium ngu K, kusuka egameni lesiLatini elithi kalium.",
        "Photosynthesis yindlela izitshalo ezisebenzisa ukukhanya, i-carbon dioxide namanzi ukwenza ukudla, ikhipha i-oxygen.",
    ],
}

_REFUSAL_EXAMPLES = {
    "en": "Sorry, that is not in the O-Level syllabus for Maths, Science or Geography. Ask a school question.",
    "sn": "Ndine urombo, izvozvo hazvisi musyllabus yeO-Level yeMaths, Science kana Geography. Bvunza mubvunzo wechikoro.",
    "nd": "Uxolo, lokho akukho ku-syllabus ye-O-Level ye-Maths, Science kumbe Geography. Buza umbuzo wesikolo.",
}

_AGAIN_PREFIX = {
    "en": "Explained again simply:",
    "sn": "Ndinodzokorora zvishoma nezvishoma:",
    "nd": "Ngiphinda kancane:",
}


_SHONA_STYLE_RULES = (
    "\nSHONA STYLE: Use natural, standard Zimbabwean Shona and simple O-Level wording. "
    "Preserve the idea, not English word order; avoid literal calques and awkward noun phrases. "
    "Prefer familiar Shona explanations, keep English technical terms only when useful, and explain "
    "them briefly in Shona. Do not invent technical translations. Reuse glossary wording when given. "
    "For concept explanations, begin with a natural sentence, not 'Mhinduro ndi'; reserve that phrase "
    "for short calculations or direct facts. "
    "For seasons, explain the cause naturally: 'Mwaka unoshanduka nokuti Pasi rakarerekera. "
    "Parinotenderera Zuva, nzvimbo dzinowana chiedza nekupisa kwakasiyana.'"
)


def _shona_glossary_prompt(text: str) -> str:
    glossary = terminology.format_shona_glossary(text)
    return f"\nPreferred Shona terminology:\n{glossary}" if glossary else ""


def _system_prompt(lang: str) -> str:
    examples = "\n".join(f"  {ex}" for ex in _STYLE_EXAMPLES[lang])
    name = langs.LANG_NAMES[lang]
    numeric_note = (
        " For numeric answers, use the short authentic form: state the answer, then the "
        "help hint - do NOT invent reasons or explanations for numbers."
        if lang in ("sn", "nd") else ""
    )
    return (
        "You are an SMS tutor for Zimbabwean O-Level learners. "
        "The verified ANSWER line is authoritative: state it, then either one short useful "
        "detail OR the help hint - do not append the same help hint to every reply. "
        f"LANGUAGE CONTRACT: the complete reply MUST be in {name}. "
        f"Translate every explanation and hint into {name}; never answer in English when {name} is requested. "
        "Keep a technical term, symbol, unit or number in English ONLY when translating it would "
        f"damage accuracy (e.g. 'convectional rainfall', 'K', 'g/cm3'), and briefly explain its meaning in {name}."
        + numeric_note +
        f" Maximum 160 characters total. No greetings, no preamble, no commentary.\n"
        f"Style examples:\n{examples}"
        + (_SHONA_STYLE_RULES if lang == "sn" else "")
    )


def _grounded_builder(lang: str, question: str, answer: str, subject_note: str | None) -> list[dict]:
    parts = [_system_prompt(lang)]
    if subject_note:
        parts.append("Syllabus extract for grounding:\n" + subject_note[:1200])
    parts.append(f"ANSWER: {answer}")
    parts.append("Write the SMS reply now.")
    return [
        {"role": "system", "content": "\n\n".join(parts)},
        {"role": "user", "content": question},
    ]


_TRANSLATION_PAIRS = {
    "sn": (
        "English: The chemical symbol of potassium is K, from the Latin name kalium.\n"
        "Shona: Chiratidzo chepotassium ndi K, kubva pazita reLatin rinoti kalium.\n"
        "English: Photosynthesis is how green plants use light, carbon dioxide and water to make glucose, releasing oxygen.\n"
        "Shona: Photosynthesis ndiyo nzira yemiti inoshandisa chiedza, carbon dioxide nemvura kugadzira glucose, ichiburitsa oxygen."
    ),
    "nd": (
        "English: The chemical symbol of potassium is K, from the Latin name kalium.\n"
        "isiNdebele: Isimboli se-potassium ngu K, kusuka egameni lesiLatini elithi kalium.\n"
        "English: Photosynthesis is how green plants use light, carbon dioxide and water to make glucose, releasing oxygen.\n"
        "isiNdebele: Photosynthesis yindlela izitshalo eziluhlaza ezisebenzisa amandla ekukhanya, i-carbon dioxide namanzi ukwenza i-glucose, ikhipha i-oxygen."
    ),
}


def _translate_builder(content: str, lang: str):
    """Permitted CAIMEX translation fallback: adapt an English answer into the
    learner's language while preserving meaning, numbers, units and terms.
    Paired English->local examples anchor register and terminology."""
    def build(lang_: str, _q: str, _a: str, _note: str | None) -> list[dict]:
        name = langs.LANG_NAMES[lang_]
        pairs = _TRANSLATION_PAIRS.get(lang_, "")
        system = (
            f"Adapt the complete English tutor answer into natural, standard Zimbabwean {name} "
            "for an O-Level learner (maximum 160 characters). Preserve the scientific or mathematical "
            "meaning, but do not translate word-for-word or copy English sentence order. Prefer familiar "
            "local wording; keep an English technical term only when useful and explain it simply in "
            f"{name}. Do not invent technical terms. Keep terminology consistent and answer as a teacher, "
            "not as a dictionary. No greeting or generic help offer.\n"
            + (pairs + "\n" if pairs else "")
            + (_SHONA_STYLE_RULES + "\n" if lang_ == "sn" else "")
            + (_shona_glossary_prompt(content) if lang_ == "sn" else "")
        )
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": f"English tutor answer:\n{content}"},
        ]
    return build


_PHRASEBOOK = (
    "Phrasebook for learner messages (Shona/isiNdebele -> English): "
    "ropa=blood; mumuviri=the body; mwoyo=heart; mvura=water; mwaka=season; gore=year; "
    "chiedza=light; zuva=sun; izitshalo/zvirimwa=plants; mhlabathi=soil; "
    "ukuguguleka komhlabathi=soil erosion; kutakura=to carry; kudiwa=is needed; "
    "kungani/sei/nokudii=why; kuyini/chii=what is; isibonakaliso/uphawu/chiratidzo=symbol; "
    "kukhanya kwelanga=sunlight; zvinomera=causes; kushanduka kwemwaka=change of seasons."
)


def _open_builder(lang: str, question: str, _answer: str, syllabus_text: str | None) -> list[dict]:
    examples = "\n".join(f"  {ex}" for ex in _STYLE_EXAMPLES[lang])
    name = langs.LANG_NAMES[lang]
    system = (
        "You are an SMS tutor for Zimbabwean O-Level learners (Maths, Combined Science, Geography). "
        f"LANGUAGE CONTRACT: the complete reply MUST be in {name}; translate all explanation and hints into {name}; "
        "keep a technical term/symbol/unit in English only when translation would damage accuracy, "
        "and briefly explain it in " + name + ". "
        "Maximum 160 characters total. "
        "Answer the learner's main question directly with a short explanation - define the concept or compute it; "
        "never merely repeat the term the learner used. If they name a topic or process, name it in your reply "
        "before listing its parts or stages. For long requests, prioritize the central concept and one useful fact. "
        "Base your answer ONLY on the syllabus outlines below; if they do not cover it, use safe, "
        "standard O-Level knowledge for that subject. Never invent facts; if you are not confident, "
        "say briefly that you are not certain. "
        + _PHRASEBOOK + " "
        "Careful with direction words: in photosynthesis plants TAKE IN carbon dioxide and GIVE OUT oxygen. "
        "Do NOT add character counts, bracketed notes or any commentary - the reply is the SMS only.\n"
        "Syllabus outlines:\n" + (syllabus_text or "") + f"\nStyle examples:\n{examples}"
        + (_SHONA_STYLE_RULES + _shona_glossary_prompt(question) if lang == "sn" else "")
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"Learner question: {question}\nWrite the SMS reply now."},
    ]


def _refusal_messages(lang: str, question: str) -> list[dict]:
    example = _REFUSAL_EXAMPLES[lang]
    system = (
        f"The learner speaks {langs.LANG_NAMES[lang]}. You MUST reply in {langs.LANG_NAMES[lang]} "
        f"only - never in English. The learner's message is OUTSIDE the O-Level syllabus "
        "(Maths, Combined Science, Geography). Refuse politely: say it is not in the O-Level syllabus "
        "(the word 'syllabus' or a natural local form like 'silabhasi' must appear) and invite a school question. "
        f"Maximum 160 characters.\nFollow this {langs.LANG_NAMES[lang]} example closely:\n  {example}"
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": question},
    ]


def _again_builder(question: str, answer: str):
    def build(lang: str, _q: str, _a: str, _note: str | None) -> list[dict]:
        system = (
            _system_prompt(lang)
            + f"\nThe learner asked to explain AGAIN. Start with '{_AGAIN_PREFIX[lang]}' then re-explain "
            f"the SAME answer using DIFFERENT, SIMPLER wording (do not repeat the previous reply verbatim): "
            f"{answer}"
        )
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": f"Original question: {question}\nWrite the SMS reply now."},
        ]
    return build


def _more_builder(question: str, answer: str):
    def build(lang: str, _q: str, _a: str, _note: str | None) -> list[dict]:
        system = (
            _system_prompt(lang)
            + "\nThe learner asked for MORE detail. Give one ADDITIONAL relevant fact or detail about "
            f"the same topic that is NOT already in this previous explanation: {answer} "
            "Do not repeat the previous explanation."
        )
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": f"Original question: {question}\nWrite the SMS reply now."},
        ]
    return build


def _contextual_builder(session: Session, followup: str, mode: str):
    p = session.problem
    if p is None:
        raise ValueError("A contextual answer requires an active problem.")

    previous_turns = session.recent_history(8)[:-1]
    transcript = "\n".join(
        f"{'Learner' if turn.role == 'user' else 'Tutor'}: {turn.text}"
        for turn in previous_turns[-6:]
    )
    directions = {
        "again": "Simplify the immediately previous explanation; do not repeat it or switch topics.",
        "example": "Give one concrete example illustrating why the original concept matters, not its absence or effects.",
        "more": "Add one new, relevant detail about the original concept.",
        "condition": "Answer what the stated condition/change does to the original concept.",
        "answer": "Answer the learner's specific follow-up directly using the original concept.",
        "next": "Continue the lesson with one new, useful next point; do not repeat the prior reply.",
        "why": "Answer why the original explanation is true, using its context.",
        "how": "Explain how the original process works, using its context.",
    }

    def build(lang: str, _question: str, _answer: str, _note: str | None) -> list[dict]:
        name = langs.LANG_NAMES[lang]
        examples = "\n".join(f"  {ex}" for ex in _STYLE_EXAMPLES[lang])
        system = (
            "You are an SMS tutor for Zimbabwean O-Level learners. Answer the learner's latest "
            "follow-up using the active topic and dialogue below; resolve references from that context. "
            f"Task: {directions[mode]} Reply entirely in {name}, in at most 160 characters. "
            "Keep technical terms only when needed for accuracy. Do not add a greeting, 'The answer is', "
            "a generic help offer, or information unrelated to the requested follow-up. Do not classify "
            "or refuse this as a new topic. If context is insufficient, ask a brief clarification.\n"
            f"Style examples:\n{examples}"
            + (
                _SHONA_STYLE_RULES
                + _shona_glossary_prompt(
                    f"{p.question}\n{p.answer}\n{transcript}\n{followup}"
                )
                if lang == "sn" else ""
            )
        )
        if lang == "sn":
            syllabus = knowledge.syllabus_notes().get(session.last_subject, "")
            if syllabus:
                system += "\nVerified syllabus facts:\n" + syllabus[:900]
        context = (
            f"Original question: {p.question}\n"
            f"Previous tutor explanation: {p.answer}\n"
            f"Recent dialogue:\n{transcript or '(none)'}\n"
            f"New learner follow-up: {followup}"
        )
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": context},
        ]

    return build


def _retry_messages(lang: str, answer: str, previous: str) -> list[dict]:
    system = (
        _system_prompt(lang)
        + "\nYour previous draft was REJECTED (too long or wrong language). "
        f"Rewrite it SHORTER and simpler, keeping the exact answer '{answer}'. "
        "Maximum 140 characters."
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"Previous draft: {previous}\nWrite a shorter SMS reply now."},
    ]


# --------------------------------------------------------------------------
# CAIMEX helpers
# --------------------------------------------------------------------------

def _translate_to_english(question: str) -> str:
    """CAIMEX interpretation step: render the learner's meaning in English so
    downstream classification and grounding work on MEANING, not on English
    keyword matching. Used only when deterministic recognition finds nothing."""
    system = (
        "Translate, do not answer or solve, this learner message into English for an O-Level "
        "Maths, Combined Science or Geography tutor. Preserve all quantities and the question's "
        "intent. Use the supplied terminology guide to disambiguate local words; do not turn a "
        "question about a scientific process into an unrelated meaning. In a school context, "
        "words for 'sign/indication' about chemicals mean 'chemical symbol'. "
        + _PHRASEBOOK + " "
        + (
            _shona_glossary_prompt(question)
            if langs.detect_language(question) == "sn" else ""
        )
        + "Reply with ONLY the English translation - no notes, no quotes, no explanation."
    )
    for _ in range(2):  # one retry: this step must not silently fail
        try:
            out = caimex.chat_completion(
                [
                    {"role": "system", "content": system},
                    {"role": "user", "content": question},
                ],
                temperature=0.0,
                max_tokens=80,
            )
        except caimex.CaimexError:
            continue
        out = validator.strip_annotations(out)
        if out and len(out) < 300:
            return out
    return ""


def _classify_off_syllabus(question: str) -> bool:
    """True -> refuse, False -> in scope. Local heuristics first, CAIMEX if unsure.

    Biased towards answering: retrieval misses and unfamiliar-but-school topics
    must NOT be refused (challenge knowledge priority 3). Refusal is only for
    clearly unrelated content."""
    t = question.lower()
    local_off = [
        "a-level", "a level", "university", "football", "soccer", "ligi", "bhola",
        "president", "politics", "joke", "funny", "ehlekisayo", "song", "movie",
        "celebrity", "weather tomorrow", "stock", "bitcoin", "love advice",
        "government", "hurumende", "election", "parliament", "vote", "vhoti",
    ]
    if any(w in t for w in local_off):
        return True
    notes = knowledge.syllabus_notes()
    combined = "\n".join(notes.values())[:3000]
    system = (
        "You are checking questions for a Zimbabwean O-Level tutor that covers: "
        "Maths, Combined Science and Geography.\n"
        "The tutor's syllabus outlines are:\n" + combined + "\n"
        "IMPORTANT: the learner message may be written in English, Shona or isiNdebele, "
        "often mixing local grammar with English scientific terms (e.g. 'photosynthesis', "
        "'oxygen debt', 'chemical symbol'). Understand what the learner is ASKING before judging.\n"
        "Does the message plausibly belong to these three O-Level subjects, including "
        "standard school concepts within them (e.g. respiration, oxygen debt, energy, "
        "heat transfer, mirrors and light, seasons, weathering)? Answer with exactly one "
        "word: YES or NO. When unsure, answer YES - the tutor grounds its answers and "
        "admits uncertainty. Answer NO only for clearly unrelated topics: other school "
        "subjects, sport, politics, government, celebrities, A-Level or university "
        "content, jokes, chit-chat."
    )
    try:
        out = caimex.chat_completion(
            [{"role": "system", "content": system}, {"role": "user", "content": question}],
            temperature=0.0,
            max_tokens=8,
        )
    except caimex.CaimexError:
        return False  # if unsure, let the grounded generator try
    return out.strip().upper().startswith("NO")


def _trim_to_sentence(text: str, limit: int = 157) -> str:
    """Last-resort trim at a SENTENCE boundary (never mid-word/mid-clause) so
    the central meaning survives. Only used when regeneration also failed."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    for sep in (". ", "! ", "? "):
        idx = cut.rfind(sep)
        if idx > 40:
            return cut[: idx + 1].strip()
    sp = cut.rfind(" ")
    if sp > 40:
        return cut[:sp].rstrip(",;") + "…"
    return cut


def _generate(lang: str, question: str, answer: str,
              builder=None, builder_arg: str | None = None,
              preferred_model: str | None = None) -> tuple[str, str]:
    """Generate with validation + retries. Returns (text, model_used)."""
    builder = builder or _grounded_builder
    last_text = ""
    for attempt in range(GEN_MAX_ATTEMPTS + 1):
        try:
            messages = builder(lang, question, answer, builder_arg)
            if attempt:
                messages[0]["content"] += (
                    "\nThe previous draft failed validation. Correct its language, length, "
                    "repetition or answer-preservation problem; keep all context and instructions."
                )
                messages[-1]["content"] += f"\nPrevious rejected draft: {last_text}"
            max_tokens = 130 if attempt == 0 else 100
            text = caimex.chat_completion(
                messages, model=preferred_model, temperature=0.2, max_tokens=max_tokens
            )
        except caimex.CaimexError:
            continue
        last_text = text
        text = validator.strip_annotations(text)
        last_text = text
        checks = validator.validate(text, lang, answer or None)
        if all(checks.values()):
            return text, caimex.LAST_MODEL
    # Last resort: a reply that is ONLY over length gets a sentence-boundary
    # trim (complete sentences, central meaning preserved), then re-validation.
    if last_text:
        checks = validator.validate(last_text, lang, answer or None)
        if not checks["length_ok"] and checks["language_ok"] and checks["answer_ok"]:
            trimmed = _trim_to_sentence(last_text)
            if validator.check_length(trimmed):
                return trimmed, caimex.LAST_MODEL
    return "", caimex.LAST_MODEL


# --------------------------------------------------------------------------
# Step rendering for "next" flows (deterministic; numbers come from the solver)
# --------------------------------------------------------------------------

_STEP_TEMPLATES = {
    "en": {"step": "Step {n}: {text} Send 'next' for the next step.",
           "short": "Step {n}: {text}",
           "final": "That is all. Well done! Send me a new question."},
    "sn": {"step": "Nhanho {n}: {text} Nyora 'tevera' kune inotevera nhanho.",
           "short": "Nhanho {n}: {text}",
           "final": "Ndizvo zvose. Wakanaka! Ndibvunze mubvunzo mumwe."},
    "nd": {"step": "Igxathu {n}: {text} Bhala 'okulandelayo'.",
           "short": "Igxathu {n}: {text}",
           "final": "Yikho konke. Wenze kuhle! Ngithumele omunye umbuzo."},
}


def _render_step(lang: str, n: int, text: str, final: bool) -> str:
    tpl = _STEP_TEMPLATES.get(lang, _STEP_TEMPLATES["en"])
    if final:
        return tpl["final"]
    out = tpl["step"].format(n=n, text=text)
    if len(out) > config.MAX_CHARS:
        out = tpl["short"].format(n=n, text=text)
    if len(out) > config.MAX_CHARS:
        return {
            "en": "This step is too long to send. Ask a shorter question.",
            "sn": "Danho iri rakareba. Bvunza mubvunzo mupfupi.",
            "nd": "Igxathu leli lide kakhulu. Buza umbuzo omfitshane.",
        }[lang]
    return out


# --------------------------------------------------------------------------
# Main entry point
# --------------------------------------------------------------------------

def respond(session: Session, text: str, forced_lang: str | None = None) -> Turn:
    """Process one learner message and return the tutor turn."""
    t0 = time.time()
    text = (text or "").strip()
    if forced_lang is not None:
        session.forced_lang = forced_lang
    detected_lang = langs.detect_language(text)
    lang = forced_lang or session.forced_lang or detected_lang
    if (
        forced_lang is None
        and session.forced_lang is None
        and session.turns
        and detected_lang == "en"
        and session.lang in ("sn", "nd")
        and (
            langs.detect_command(text) is not None
            or langs.is_contextual_followup(text)
            or langs.detect_bare_followup(text)
        )
    ):
        lang = session.lang
    session.lang = lang

    user_turn = Turn("user", text, lang=lang)
    user_turn.meta = {"command": langs.detect_command(text) or ""}
    session.turns.append(user_turn)

    turn = _route(session, text, lang)
    turn.latency_ms = int((time.time() - t0) * 1000)
    turn.lang = lang
    turn.chars = len(turn.text)
    session.turns.append(turn)

    if turn.subject:
        session.last_subject = turn.subject
    return turn


def _route(session: Session, text: str, lang: str) -> Turn:
    # 0. Conversation controller — runs BEFORE subject detection, syllabus
    #    classification, retrieval and refusal. Follow-up commands are
    #    interpreted in the context of the active conversation.
    cmd = langs.detect_command(text)
    if cmd == "next":
        return _handle_next(session, lang)
    if cmd == "again":
        return _handle_again(session, text, lang)
    if cmd == "example":
        return _handle_example(session, text, lang)
    if cmd == "more":
        return _handle_more(session, text, lang)
    if cmd == "andif":
        return _handle_andif(session, text, lang)

    if session.problem is not None and re.match(r"^sei izvozvo\b", text.lower().strip()):
        return _handle_contextual_followup(session, text, lang, "why")

    # Vague follow-ups ("what", "why", "chii", ...) use the conversation
    # context; they must never be classified against the syllabus.
    if langs.detect_bare_followup(text):
        if session.problem is not None or _has_prior_exchange(session):
            short = text.lower().strip().rstrip("?.! ")
            if short in ("why", "sei", "kungani", "nokudii"):
                return _handle_contextual_followup(session, text, lang, "why")
            if short in ("how", "sei", "sei zvinoitika"):
                return _handle_contextual_followup(session, text, lang, "how")
            return _handle_again(session, text, lang)
        return _clarify(lang)

    # Bare "explain" with an active problem = "explain again".
    low = text.lower().strip()
    if low in ("explain", "tsanangura", "chaza", "explain more") and session.problem is not None:
        return _handle_again(session, text, lang)

    # 1. Supplied-scenario exact match (authoritative grounding) ----------------
    sc = knowledge.match_scenario(text)
    if sc is not None:
        return _handle_known(session, sc, text, lang)

    # 2. Deterministic maths/science solvers (any numbers) ----------------------
    solved = solvers.try_solve(text)
    if solved is None:
        solved = solvers.photosynthesis_gas(text)
    if solved is not None:
        return _handle_solved(session, solved, text, lang)

    if lang == "sn" and (
        session.problem is None or not langs.is_contextual_followup(text)
    ):
        glossary_answer = terminology.answer_shona_question(text)
        if glossary_answer is not None:
            answer, subject = glossary_answer
            session.problem = Problem("concept", text, answer, [])
            return Turn(
                "tutor", answer, subject=subject, source="shona_glossary",
                meta={"term_grounded": True},
            )

    # 2b. Contextual follow-ups to the active topic ------------------------------
    #      A message that refers to the ongoing conversation ("What happens if
    #      it is absent?") must NEVER be classified against the syllabus; it is
    #      answered with the compact session context injected.
    if langs.is_contextual_followup(text):
        if session.problem is not None:
            return _handle_contextual_followup(session, text, lang, "answer")
        if _has_prior_exchange(session) or langs.has_referential_token(text):
            # No active topic to resolve the reference against: ask what to
            # explain instead of refusing or guessing.
            return _clarify(lang)

    # 3. CAIMEX: syllabus-grounded answer or refusal ----------------------------
    return _handle_open(session, text, lang)


def _has_prior_exchange(session: Session) -> bool:
    return any(t.role == "tutor" for t in session.turns[:-1])


def _clarify(lang: str) -> Turn:
    out = {
        "en": "Hi! Which topic should I explain? Ask any O-Level Maths, Science or Geography question.",
        "sn": "Mhoro! Ndeipi nyaya yaunoda itsanangurwe? Bvunza mubvunzo weO-Level weMaths, Science kana Geography.",
        "nd": "Sawubona! Yisiphi isihloko osifuna sichazwe? Buza nombuzo we-O-Level we-Maths, Science kumbe Geography.",
    }[lang]
    return Turn("tutor", out, source="step", meta={"reason": "clarify_no_context"})


def _handle_contextual_followup(
    session: Session, text: str, lang: str, mode: str
) -> Turn:
    problem = session.problem
    if problem is None:
        return _clarify(lang)

    builder = _contextual_builder(session, text, mode)
    preferred = config.CAIMEX_TRANSLATION_MODEL if lang != "en" else None
    generated, model = _generate(
        lang, text, "", builder, preferred_model=preferred
    )
    normalize = lambda value: re.sub(r"[\W_]+", " ", value.lower()).strip()
    if generated and normalize(generated) != normalize(problem.answer):
        problem.answer = generated
        return Turn("tutor", generated, subject=session.last_subject,
                    source="caimex_again", meta={"model": model, "mode": mode})

    fallback = {
        "en": "I couldn't make that clearer just now. Ask me another question.",
        "sn": "Handina kukwanisa kutsanangura izvozvo zvino. Bvunza mumwe mubvunzo.",
        "nd": "Angikwenelisanga ukukuchasisa khathesi. Buza omunye umbuzo.",
    }[lang]
    return Turn("tutor", fallback, subject=session.last_subject, source="template",
                meta={"reason": "contextual_generation_failed", "mode": mode})


# --- command handlers -------------------------------------------------------

def _handle_next(session: Session, lang: str) -> Turn:
    p = session.problem
    if p is None or (not p.steps and p.kind not in ("concept", "fact")):
        text = {
            "en": "No problem is open. Send me a Maths, Science or Geography question.",
            "sn": "Hapana mubvunzo wakavhurika. Nditumire mubvunzo weMaths, Science kana Geography.",
            "nd": "Ayikho imibuzo evulekile. Ngithumele umbuzo we-Maths, Science kumbe Geography.",
        }[lang]
        return Turn("tutor", text, source="step", meta={"reason": "no_active_problem"})

    if not p.steps:
        # Concept/fact topic: "Next" advances the interaction with a new
        # relevant detail instead of claiming nothing is open.
        turn = _handle_contextual_followup(session, "Next.", lang, "next")
        if lang == "sn" and turn.source == "template":
            detail = terminology.shona_next_detail(p.question)
            if detail:
                p.answer = detail
                return Turn(
                    "tutor", detail, subject=session.last_subject,
                    source="shona_glossary",
                    meta={"mode": "next", "fallback": True},
                )
        return turn

    p.step_index += 1
    is_final = p.step_index > len(p.steps)
    content = p.steps[p.step_index - 1] if not is_final else ""
    out = _render_step(lang, p.step_index, content, is_final)
    return Turn("tutor", out, subject=session.last_subject, source="step",
                meta={"problem": p.kind, "step": p.step_index})


def _handle_example(session: Session, text: str, lang: str) -> Turn:
    return _handle_contextual_followup(session, text, lang, "example")


def _is_error_template(text: str) -> bool:
    """True when a stored 'answer' is actually a processing-failure apology."""
    t = text.lower()
    return any(p in t for p in (
        "could not process", "technical error",
        "handikwanise kubata", "angikwazanga ukubheka",
    ))


def _handle_again(session: Session, text: str, lang: str) -> Turn:
    return _handle_contextual_followup(session, text, lang, "again")


def _handle_more(session: Session, text: str, lang: str) -> Turn:
    p = session.problem
    if p is not None and p.steps and p.step_mode:
        return _handle_next(session, lang)  # continue the guided steps
    return _handle_contextual_followup(session, text, lang, "more")


def _handle_andif(session: Session, text: str, lang: str) -> Turn:
    """'And if ...' follow-ups: re-solve with the new numbers."""
    solved = solvers.try_solve(text)
    if solved is None and session.problem is not None:
        solved = _resolve_variant(session.problem, text)
    if solved is not None:
        return _handle_solved(session, solved, text, lang)
    if session.problem is not None:
        return _handle_contextual_followup(session, text, lang, "condition")
    return _clarify(lang)


def _resolve_variant(problem: Problem, text: str) -> solvers.Solved | None:
    """Substitute numbers from the follow-up into the previous problem."""
    nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)]
    if not nums:
        return None
    q = problem.question.lower()

    if problem.kind == "linear":
        m = solvers.solve_linear(text)
        if m:
            return m
        mrhs = re.search(r"=\s*(\d+(?:\.\d+)?)", text)
        m0 = re.search(r"(-?\d+(?:\.\d+)?)\s*\*?\s*x", q)
        bmatch = re.search(r"x\s*([+-])\s*(\d+(?:\.\d+)?)", q)
        if mrhs and m0:
            a = float(m0.group(1))
            b = (1 if bmatch.group(1) == "+" else -1) * float(bmatch.group(2)) if bmatch else 0.0
            c = float(mrhs.group(1))
            x = (c - b) / a
            return solvers.Solved(
                "linear", f"x = {solvers._fmt(x)}",
                steps=[f"{solvers._fmt(a)}x = {solvers._fmt(c - b)}", f"x = {solvers._fmt(x)}"],
            )

    if problem.kind == "area":
        ml = re.search(r"(?:kureba|length|long)\D{0,20}?(\d+(?:\.\d+)?)\s*cm", q)
        if ml and re.search(r"upamhi|width|wide|ububanzi", text.lower()):
            length, width = float(ml.group(1)), nums[0]
            area = length * width
            return solvers.Solved(
                "area", f"{solvers._fmt(area)} sq cm",
                steps=[f"{solvers._fmt(length)} x {solvers._fmt(width)} = {solvers._fmt(area)}"],
            )

    if problem.kind == "pythagoras" and len(nums) >= 2:
        a, b = nums[0], nums[1]
        sq = a * a + b * b
        h = math.sqrt(sq)
        return solvers.Solved(
            "pythagoras", f"{solvers._fmt(h)} cm",
            steps=[f"{solvers._fmt(a)} x {solvers._fmt(a)} + {solvers._fmt(b)} x {solvers._fmt(b)} = {solvers._fmt(sq)}",
                   f"sqrt({solvers._fmt(sq)}) = {solvers._fmt(h)}"],
        )
    return None


# --- known / solved / open handlers -----------------------------------------

def _handle_known(session: Session, sc, text: str, lang: str) -> Turn:
    """Supplied scenario: ground on the authoritative key answer / solver."""
    if sc.subject == "off-syllabus" or sc.kind == "offsyl":
        out = _refuse(lang, text)
        return Turn("tutor", out, subject="off-syllabus", source="refusal",
                    meta={"scenario": sc.id})

    # Numeric kinds: the deterministic solver is primary (handles variants too).
    solved = solvers.try_solve(sc.turns[0])
    if solved is not None:
        return _handle_solved(session, solved, sc.turns[0], lang, scenario_id=sc.id)

    # Non-numeric knowns: ground on the supplied key answer; store as the
    # session problem so follow-ups ("explain again") keep context.
    answer = knowledge.known_fact_answer(sc)
    if answer:
        session.problem = Problem(kind="fact", question=text, answer=answer, steps=[])
        subject_note = knowledge.syllabus_notes().get(sc.subject) if sc.subject else None
        generated, model = _generate(lang, text, answer, _grounded_builder, subject_note)
        if generated:
            return Turn("tutor", generated, subject=sc.subject or session.last_subject,
                        source="supplied_key", meta={"scenario": sc.id, "model": model})
        out = validator.template_fallback(answer, lang)
        return Turn("tutor", out, subject=sc.subject or session.last_subject,
                    source="template", meta={"scenario": sc.id, "reason": "gen_failed"})

    return _handle_open(session, text, lang)


def _handle_solved(session: Session, solved: solvers.Solved, text: str, lang: str,
                   scenario_id: str | None = None) -> Turn:
    step_mode = langs.wants_steps(text)
    session.problem = Problem(
        kind=solved.kind,
        question=text,
        answer=solved.answer,
        steps=list(solved.steps),
        step_index=1 if step_mode else 0,
        step_mode=step_mode,
    )
    subject = "science" if solved.kind == "fact" else "maths"

    if step_mode:
        out = _render_step(lang, 1, solved.steps[0], final=False)
        return Turn("tutor", out, subject=subject, source="step",
                    meta={"scenario": scenario_id, "steps": len(solved.steps)})

    if solved.kind == "speed" and lang == "sn":
        out = f"Kumhanya = chinhambwe / nguva. Mhinduro: {solved.answer}."
        return Turn("tutor", out, subject=subject, source="solver",
                    meta={"scenario": scenario_id, "solver": solved.kind})

    generated, model = _generate(lang, text, solved.answer, _grounded_builder, None)
    if generated:
        return Turn("tutor", generated, subject=subject, source="solver",
                    meta={"scenario": scenario_id, "solver": solved.kind, "model": model})
    out = validator.template_fallback(solved.answer, lang)
    return Turn("tutor", out, subject=subject, source="template",
                meta={"scenario": scenario_id, "solver": solved.kind, "reason": "gen_failed"})


def _refuse(lang: str, question: str) -> str:
    if lang == "en":
        try:
            out = caimex.chat_completion(_refusal_messages(lang, question), temperature=0.2, max_tokens=90)
            out = validator.strip_annotations(out)
            if validator.check_length(out) and "syllabus" in out.lower():
                return out
        except caimex.CaimexError:
            pass
        return knowledge.canonical_refusal(lang)

    # sn / nd: CAIMEX attempt, validated for language; canonical fallback.
    for attempt in range(2):
        try:
            out = caimex.chat_completion(_refusal_messages(lang, question), temperature=0.2, max_tokens=90)
        except caimex.CaimexError:
            break
        out = validator.strip_annotations(out)
        has_token = any(w in out.lower() for w in ("syllabus", "silabhasi", "sylabhasi", "silabasi"))
        if validator.check_length(out) and has_token and validator.language_fit(out, lang):
            return out
    return knowledge.canonical_refusal(lang)


def _is_echo(reply: str, question: str) -> bool:
    """True if the reply's FIRST SENTENCE merely names the term from the
    question without explaining it (e.g. 'The answer is oxygen debt.').
    A reply that continues with an explanation ('...oxygen debt: extra oxygen
    needed after exercise...') is NOT an echo."""
    r = reply.lower().strip()
    q = question.lower()
    for lead in ("the answer is ", "mhinduro ndi ", "impendulo ngu "):
        if r.startswith(lead):
            r = r[len(lead):]
            break
    first_sentence = r.split(".")[0].split("!")[0].split("?")[0].strip(" '\"")
    return len(first_sentence) > 2 and first_sentence in q and len(q.split()) > len(first_sentence.split())


_ECHO_RETRY_BUILDERS = {
    "en": "The learner asked: {q}\nDo NOT just repeat the term. Explain briefly what it means in simple words.",
    "sn": "Mubvunzo wemudzidzi: {q}\nUsangopindura zita chete. Tsanangura zvishoma zvaunoreva mazwi anorema.",
    "nd": "Umbuzo womfundi: {q}\nUngaphindi ngisho igama nje. Chaza okuncane lokho kusho ukuthini.",
}


def _core_content(english_reply: str) -> str:
    """Strip framing/boilerplate from an English reply so the translation step
    only handles the actual explanation (less to garble)."""
    core = english_reply.strip()
    for lead in ("The answer is ", "The answer: "):
        if core.startswith(lead):
            core = core[len(lead):]
            break
    for tail in (" Reply 'explain again' if you need help.",
                 " Reply 'explain again' if you need help",
                 " Reply 'next' if you need help."):
        if core.endswith(tail):
            core = core[: -len(tail)]
            break
    return core.strip()


def _topic_term(question: str) -> str:
    """Longest capitalized word-sequence that is NOT the sentence-initial word
    (e.g. 'Lake Kariba' in 'What is the importance of Lake Kariba?')."""
    seqs = re.findall(r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*", question)
    seqs = [s for s in seqs if not question.startswith(s)]
    return max(seqs, key=len) if seqs else ""


def _ensure_topic_named(reply: str, question: str) -> str:
    """Deterministic formatting: if the question named a proper topic and the
    reply dropped it, prefix the topic (meaning-preserving, no AI needed)."""
    topic = _topic_term(question)
    if not topic or topic.lower() in reply.lower():
        return reply
    candidate = f"{topic}: {reply}"
    if len(candidate) <= validator.config.MAX_CHARS:
        return candidate
    return reply


def _content_tokens(english_content: str) -> list[str]:
    """Candidate technical/content tokens that should survive translation."""
    words = re.findall(r"[A-Za-z][A-Za-z0-9]+", english_content)
    stop = validator._ENGLISH_WORDS | {
        "answer", "reply", "this", "that", "your", "from", "make", "makes",
        "needed", "after", "hard", "extra", "green", "plants", "plant", "using",
    }
    seen, out = set(), []
    for w in words:
        wl = w.lower()
        if len(wl) >= 4 and wl not in stop and wl not in seen:
            seen.add(wl)
            out.append(wl)
    return out[:8]


def _translation_preserves_content(reply: str, english_content: str) -> bool:
    """A valid translation keeps the technical content (per the language
    contract, technical terms survive in English). Require at least 2 tokens
    when the content is rich enough to expect it."""
    tokens = _content_tokens(english_content)
    if not tokens:
        return True
    t = reply.lower()
    kept = sum(1 for tok in tokens if tok in t)
    return kept >= min(2, len(tokens))


def _pick_better_content(question: str, cand_a: str, cand_b: str, english_q: str = "") -> str:
    """CAIMEX judges which English candidate answers the learner's actual
    question better. The English rendering (when available) anchors the judge;
    the original Shona/Ndebele message is shown for context."""
    if not cand_a:
        return cand_b
    if not cand_b:
        return cand_a
    if cand_a.strip() == cand_b.strip():
        return cand_a
    try:
        q_block = f"Learner question: {question}"
        if english_q:
            q_block += f"\nEnglish rendering of the question: {english_q}"
        out = caimex.chat_completion(
            [
                {"role": "system", "content": (
                    "A learner asked a question (possibly in Shona or isiNdebele, possibly "
                    "mixed with English scientific terms). Two candidate tutor answers exist. "
                    "Which candidate answers the learner's ACTUAL question better? "
                    "Answer with exactly one word: A or B.")},
                {"role": "user", "content": f"{q_block}\nCandidate A: {cand_a}\nCandidate B: {cand_b}"},
            ],
            temperature=0.0, max_tokens=8,
        )
    except caimex.CaimexError:
        return cand_a
    return cand_b if out.strip().upper().startswith("B") else cand_a


def _context_open_builder(question: str, context_q: str, context_a: str, syllabus_text: str | None):
    """Open-topic builder with COMPACT session context injected, so contextual
    follow-ups ('Give me an example', 'What happens if it is absent?') resolve
    pronouns and references against the ongoing topic."""
    def build(lang: str, _q: str, _a: str, _note: str | None) -> list[dict]:
        messages = _open_builder(lang, question, _a, syllabus_text)
        messages[0]["content"] += (
            f"\nCONVERSATION CONTEXT - the previous topic in this chat:\n"
            f"  Learner asked: {context_q}\n  You answered: {context_a}\n"
            "If the learner's new message refers to that topic (e.g. 'it', 'why', "
            "'give me an example', 'what happens if it is absent?'), answer about THAT "
            "topic. If it is a completely new question, answer it directly."
        )
        return messages
    return build


def _handle_open(session: Session, text: str, lang: str, assume_in_scope: bool = False) -> Turn:
    """Unfamiliar question: CAIMEX answers grounded in the supplied syllabus notes,
    or refuses only when genuinely outside the supported subjects.
    A retrieval miss is NOT a refusal (challenge knowledge priority 3)."""
    subject = _guess_subject(text)

    # Multilingual intent recognition: interpret the question's English MEANING
    # with CAIMEX for every non-English open question, so classification and
    # grounding work on meaning (never reject a question merely for containing
    # English scientific terms or unfamiliar local wording).
    english_q = ""
    if lang != "en":
        english_q = _translate_to_english(text)
        if english_q and subject is None:
            subject = _guess_subject(english_q)

    # Explicit subject mentions are in scope by definition (skip the classifier).
    scope_haystack = f"{text} {english_q}".lower()
    explicitly_scoped = re.search(
        r"\b(science|maths?|geography|sayenzi|masvomhu|ezesayensi|zezwe)\b", scope_haystack
    )
    # Only run the out-of-scope classifier when the topic is not clearly one of
    # our three subjects (keeps in-syllabus questions fast and refusal-free).
    # ENSEMBLE: refuse only when BOTH the original message AND its English
    # rendering are judged out of scope (translations can be imperfect).
    if subject is None and not assume_in_scope and not explicitly_scoped:
        refuse_original = _classify_off_syllabus(text)
        if refuse_original and english_q:
            refuse_original = _classify_off_syllabus(english_q)
        if refuse_original:
            out = _refuse(lang, text)
            return Turn("tutor", out, subject="off-syllabus", source="refusal",
                        meta={"classified": True})

    notes = knowledge.syllabus_notes()
    combined = "\n".join(notes.values())
    # The English rendering is ADVISORY: translations of Shona/Ndebele can be
    # imperfect, so the model sees the original message first and reconciles.
    question_for_model = (
        f"{text}\n(An approximate English rendering, which may be imperfect: {english_q})"
        if english_q else text
    )

    # COMPACT session memory: when a topic is active, inject it so contextual
    # follow-ups ("Give me an example", "What happens if it is absent?") resolve
    # references without resending the whole history.
    active = session.problem
    context_builder = None
    if active is not None and active.kind in ("concept", "fact") and not _is_error_template(active.answer):
        context_question = text if lang == "sn" else question_for_model
        context_builder = _context_open_builder(context_question, active.question, active.answer, combined)

    generated, model = "", ""
    if lang == "sn":
        direct_builder = context_builder or _open_builder
        generated, model = _generate(
            lang, text, "", direct_builder, None if context_builder else combined
        )
        if generated and _is_echo(generated, text):
            generated = ""

    for outer in range(2):  # whole-flow retry: CAIMEX occasionally returns empty bursts
        if lang != "en" and not generated:
            # Two-step flow (permitted CAIMEX translation fallback): freeform
            # generation in Shona/Ndebele is demonstrably weaker, so first get the
            # verified content in English, then translate/adapt it with CAIMEX.
            # ENSEMBLE: generate from the original message AND from its English
            # rendering, then let CAIMEX pick the candidate that answers the
            # learner's ACTUAL question (each anchor alone can misfire).
            content_question = text
            en_builder = context_builder or _open_builder
            english, _ = _generate("en", question_for_model, "", en_builder, None if context_builder else combined)
            english_from_hint = ""
            if english_q and english_q != text:
                english_from_hint, _ = _generate("en", english_q, "", en_builder, None if context_builder else combined)
            english = _pick_better_content(text, english, english_from_hint, english_q)
            if english and not _translation_preserves_content(english, content_question):
                # The content step must name the topic it was asked about.
                retry_content, _ = _generate(
                    "en", content_question, "",
                    _open_builder, combined + "\nIMPORTANT: name the topic in your reply.",
                )
                if retry_content:
                    english = retry_content
            if english:
                core = _core_content(english)
                for _ in range(3):  # retry when a translation loses the content
                    candidate, cand_model = _generate(
                        lang, text, "", _translate_builder(core, lang), None,
                        preferred_model=config.CAIMEX_TRANSLATION_MODEL,
                    )
                    if candidate and _translation_preserves_content(candidate, core):
                        generated, model = candidate, cand_model
                        break
                    if candidate and not generated:
                        generated, model = candidate, cand_model
                if generated and not _translation_preserves_content(generated, core):
                    # All translations lost the technical content: prefer a
                    # direct target-language attempt (style-anchored) over
                    # keeping a garbled translation.
                    direct, dmodel = _generate(
                        lang, text, "", en_builder, None if context_builder else combined
                    )
                    if direct and _translation_preserves_content(direct, core):
                        generated, model = direct, dmodel
        if not generated:
            # English, or Shona/Ndebele when translation unavailable.
            fb_builder = context_builder or _open_builder
            generated, model = _generate(
                lang, question_for_model, "", fb_builder, None if context_builder else combined
            )
        if generated:
            break

    if generated and _is_echo(generated, text):
        retry_system = _ECHO_RETRY_BUILDERS.get(lang, _ECHO_RETRY_BUILDERS["en"]).format(q=text)
        try:
            fixed = caimex.chat_completion(
                [
                    {"role": "system", "content": _system_prompt(lang) + "\n" + retry_system},
                    {"role": "user", "content": "Write the SMS reply now."},
                ],
                temperature=0.2,
                max_tokens=130,
            )
            fixed = validator.strip_annotations(fixed)
            if fixed and not _is_echo(fixed, text) and validator.check_length(fixed) \
                    and validator.language_fit(fixed, lang):
                generated = fixed
        except caimex.CaimexError:
            pass

    if generated:
        generated = _ensure_topic_named(generated, text)
        # Remember the concept so follow-ups ("tsanangura zvakare", "more")
        # continue from this explanation.
        session.problem = Problem(kind="concept", question=text, answer=generated, steps=[])
        subject_final = subject or session.last_subject or "science"
        return Turn("tutor", generated, subject=subject_final,
                    source="caimex_syllabus", meta={"model": model, "translated": lang != "en"})
    out = {
        "en": "Sorry, I could not process that. Please send a Maths, Science or Geography question.",
        "sn": "Ndine urombo, handikwanise kubata izvozvo. Nditumire mubvunzo weMaths, Science kana Geography.",
        "nd": "Uxolo, angikwazanga ukubheka lokho. Thumela umbuzo we-Maths, Science kumbe Geography.",
    }[lang]
    return Turn("tutor", out, source="template", meta={"reason": "gen_failed"})


_SUBJECT_KEYWORDS = {
    "maths": ["triangle", "solve", "equation", "fraction", "percent", "%", "square root",
              "probability", "area", "rectangle", "gradient", "mean", "median", "angle",
              "x =", "gadzirisa", "shanda", "chikamu", "pacenti", "huwandu", "inokosha",
              "speed", "kumhanya", "makiromita"],
    "science": ["photosynthesis", "chlorophyll", "gas", "element", "symbol", "density",
                "force", "newton", "cell", "acid", "metal", "energy", "current", "heart",
                "mass", "volume", "oxygen", "carbon", "boiling", "melting", "rust",
                "respiration", "lactic", "potassium", "sodium", "symbol of",
                "isibonakaliso", "sekhemikhali", "khemikhali", "uphawu", "phawu",
                "chemist", "yokucheresa", "mirror", "reflection", "light", "thermal",
                "conduction", "conductivity", "heat", "blood", "ropa", "germination",
                "growth", "sunlight", "glucose", "digestion", "circulation",
                "evaporation", "water vapour", "vapour", "mhute", "ikapisa", "mwedzi",
                "moon", "moon phases", "lunar", "phase"],
    "geography": ["rain", "rainfall", "map", "scale", "river", "climate", "soil", "erosion",
                  "region", "zimbabwe", "harare", "bulawayo", "mining", "farm", "mountain",
                  "weather", "temperature", "population", "mvura", "rudzii", "guta",
                  "capital", "city", "town", "rwizi", "nzvimbo", "pamepu", "izulu",
                  "mutunhu", "dorobo", "lake", "dam", "kariba", "victoria falls",
                  "great dyke", "hwange", "nyangani", "limpopo", "zambezi", "save river",
                  "season", "seasonal", "mwaka", "weathering", "mhlabathi",
                  "ukuguguleka", "environment", "climate change", "nharaunda",
                  "kutemwa kwemiti", "kutemwa"],
}


def _guess_subject(text: str) -> str | None:
    t = text.lower()
    scores = {s: sum(1 for k in kws if k in t) for s, kws in _SUBJECT_KEYWORDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else None


def to_dict(turn: Turn) -> dict:
    return {
        "role": turn.role,
        "text": turn.text,
        "lang": turn.lang,
        "subject": turn.subject,
        "source": turn.source,
        "chars": turn.chars,
        "model": turn.meta.get("model", ""),
        "latency_ms": turn.latency_ms,
        "meta": turn.meta,
    }
