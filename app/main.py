"""Local FastAPI server: chat API, speech endpoints and the static SMS UI."""
from __future__ import annotations

import base64
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import caimex
from . import engine
from . import session as session_mod
from .language import detect_language
from .config import MAX_CHARS

logger = logging.getLogger(__name__)
app = FastAPI(title="SMS Tutor in 160 Characters", version="1.0")

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"

store = session_mod.STORE


class ChatRequest(BaseModel):
    session_id: str | None = None
    text: str = Field(min_length=1, max_length=2000)
    lang: str | None = None  # "en" | "sn" | "nd" | None (auto)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
@app.get("/api/health")
def health() -> dict:
    ok, detail = True, "ready"
    if not caimex.config.CAIMEX_API_KEY:
        ok, detail = False, "CAIMEX_API_KEY missing"
    else:
        try:
            caimex.chat_completion(
                [{"role": "system", "content": "Reply with exactly: OK"},
                 {"role": "user", "content": "ping"}],
                temperature=0.0, max_tokens=8,
            )
            detail = f"CAIMEX OK ({caimex.LAST_MODEL})"
        except caimex.CaimexError as exc:
            ok, detail = False, str(exc)
    return {"ok": ok, "detail": detail}


@app.post("/api/chat")
def chat(req: ChatRequest) -> dict:
    text = req.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Empty message.")

    if req.session_id:
        sess = store.get(req.session_id) or store.reset(req.session_id)
    else:
        sess = store.create()

    if req.lang not in (None, "", "auto"):
        if req.lang not in ("en", "sn", "nd"):
            raise HTTPException(status_code=400, detail="Unknown language.")
        sess.forced_lang = req.lang
    elif req.lang == "auto":
        sess.forced_lang = None

    n_before = len(sess.turns)
    try:
        reply = engine.respond(sess, text, forced_lang=sess.forced_lang)
    except Exception:
        logger.exception("Unexpected tutor failure")
        lang = sess.forced_lang or detect_language(text)
        reply = session_mod.Turn(
            "tutor",
            {
                "en": "A technical error occurred. Please try again.",
                "sn": "Paita dambudziko rehunyanzvi. Edza zvakare.",
                "nd": "Kube lephutha lobuchwepheshe. Zama futhi.",
            }[lang],
            lang=lang,
            source="template",
            meta={"reason": "unexpected_error"},
        )
    # engine.respond() appends the user turn first; recover it for the record.
    user_turn = (
        sess.turns[n_before]
        if len(sess.turns) > n_before
        else session_mod.Turn("user", text, lang=sess.forced_lang or detect_language(text))
    )

    # Never truncate a tutor response: replace an invalid one with a safe,
    # localized message so the SMS contract remains meaningful.
    if len(reply.text) > MAX_CHARS:
        logger.error("Tutor response exceeded the SMS limit (%d characters)", len(reply.text))
        lang = reply.lang if reply.lang in ("en", "sn", "nd") else "en"
        reply.text = {
            "en": "I could not fit that safely into one SMS. Please ask a shorter question.",
            "sn": "Handina kukwanisa kupfupisa mhinduro iyi. Bvunza mubvunzo mupfupi.",
            "nd": "Angenelisi ukufaka impendulo le ku-SMS. Buza umbuzo omfitshane.",
        }[lang]
        reply.source = "template"
        reply.meta = {**reply.meta, "reason": "response_over_limit"}
    reply.chars = len(reply.text)

    store.persist(sess, RESULTS_DIR / "sessions")

    return {
        "session_id": sess.id,
        "user": engine.to_dict(user_turn),
        "reply": engine.to_dict(reply),
    }


@app.post("/api/transcribe")
async def transcribe(request: Request) -> dict:
    """Accepts raw audio bytes (e.g. audio/webm from MediaRecorder)."""
    audio = await request.body()
    if not audio:
        raise HTTPException(status_code=400, detail="Empty audio.")
    mime = request.headers.get("content-type", "audio/webm")
    try:
        text = caimex.transcribe_audio(audio, "speech.webm", mime)
    except caimex.CaimexError as exc:
        return JSONResponse(status_code=502, content={"detail": str(exc)})
    return {"text": text}


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=400)


@app.post("/api/tts")
def tts(req: TTSRequest) -> JSONResponse:
    try:
        audio = caimex.synthesize_speech(req.text)
    except caimex.CaimexError as exc:
        return JSONResponse(status_code=502, content={"detail": str(exc)})
    return JSONResponse(content={"audio_base64": base64.b64encode(audio).decode("ascii")})


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
