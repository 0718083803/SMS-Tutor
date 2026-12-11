# SMS Tutor in 160 Characters

A study assistant for Zimbabwean O-Level learners with limited internet access.
Every reply is **160 characters or less**, in **English, Shona or isiNdebele**,
covering **O-Level Maths, Combined Science and Geography**. All AI functionality
runs through **CAIMEX**. Built for the CAIMEX e-Novate hackathon (Stage 2).

## Run it (one click)

```
start.bat
```

Then open **http://127.0.0.1:8000** (opens automatically). No internet hosting,
no login — everything runs locally on this laptop.

## Demo script (10 minutes)

1. **Explain (4 min):** the 160-character constraint, the three subjects, three
   languages, conversation memory (`next`, `explain again`), and the knowledge
   priority (supplied pack → syllabus → CAIMEX).
2. **Judge prompts (4 min):** judges type or speak anything. Show:
   - Maths with changed numbers (deterministic solver computes exact answers)
   - `explain again` / `next` flows (including Shona `tsanangura zvakare` and
     Ndebele `chaza futhi` / `okulandelayo`)
   - Out-of-syllabus questions (polite refusal in the learner's language)
   - The character badge on every reply (green = within 160)
3. **Questions (2 min).**

## Architecture (deliberately lightweight)

```
browser (static/app.js, SMS UI)
   │  POST /api/chat
FastAPI local server (app/main.py)
   │
engine (app/engine.py)
   ├─ language detection + commands      (app/language.py, local)
   ├─ deterministic maths solvers        (app/solver.py, local, exact)
   ├─ supplied pack grounding            (app/knowledge.py)
   ├─ CAIMEX generation/refusal          (app/caimex.py → https://api.caimex.ai/v1)
   └─ validator + safe fallback          (app/validator.py, ≤160 chars)
```

- **Knowledge priority:** supplied practice key → supplied syllabus notes →
  CAIMEX model knowledge → polite refusal.
- **Every AI call goes to CAIMEX** (chat uses the model chain configured in
  `.env`—currently `caimex/auto`, then `deepseek-v4-flash`, `glm-5.3-flash`;
  speech-to-text: `whisper-1`;
  text-to-speech: `tts-1`).
- Maths with numbers is solved deterministically (no hallucinated arithmetic);
  CAIMEX renders the wording in the learner's language.
- The validator retries over-long or wrong-language replies, then falls back to
  an authentic template from the supplied answer-key style. Replies are never
  blindly truncated.

## Configuration

`.env` (kept out of source control):

```
CAIMEX_API_KEY=...
CAIMEX_BASE_URL=https://api.caimex.ai/v1
CAIMEX_MODEL=qwen3.5-122b
CAIMEX_FALLBACK_MODELS=deepseek-v4-flash,glm-5.3-flash,caimex/auto
CHALLENGE_PACK_DIR=C:\Users\HomePC\Downloads\CAIMEX Stage 2 - High School\High School\SMS-Tutor\Stage2-HighSchool-SMS-Tutor
```

## Evaluation

```
python eval\run_eval.py                 # supplied 30 + unseen 22 scenarios
python eval\run_eval.py --lang-mode auto   # also audit auto language detection
```

- Loads `practice_questions.jsonl` + `practice_key.jsonl` **directly from the
  pack** (no recreated content).
- Applies the key's checks (`must` alternatives, `=` case-sensitive), 160-char
  limit, non-empty turns, language flags.
- `eval/unseen_tests.jsonl` is a separate adversarial set (changed numbers,
  misspellings, unseen facts, refusals, long requests, ambiguous prompts).
- Results: `results/summary.md` + `results/eval_results.jsonl`.

## Honest capability notes

- English and Shona: exercised by the supplied and unseen evaluation sets.
- isiNdebele: tested against supplied prompts, but automated checks only verify
  answer presence and coarse language markers; native-quality phrasing still
  needs human review. Some CAIMEX models drift toward Zulu forms, so do not
  claim native-perfect support.
- Speech input uses CAIMEX `whisper-1` (English most reliable; Shona/Ndebele
  transcription quality depends on the model).
