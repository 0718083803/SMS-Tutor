# 10-Minute Demo Script — SMS Tutor in 160 Characters

**Before the demo (2 minutes prior):** double-click `start.bat`
(browser opens at http://127.0.0.1:8000). Confirm the green
"● CAIMEX ready" panel. Press **＋ New** once.

---

## 0:00–4:00 — Explanation (your words)

Key points to make while showing the screen:

1. **The constraint drives the design.** 160 characters is a hard SMS limit —
   point at the green badge under every reply (`57/160 ✓`). The validator
   retries over-long replies and falls back to a safe template; nothing is
   ever blindly truncated.
2. **Knowledge priority** (say it explicitly for the rubric):
   1. supplied practice data + answer key,
   2. supplied syllabus notes (passed to CAIMEX directly — they are tiny),
   3. CAIMEX model knowledge for in-syllabus questions,
   4. polite refusal outside scope, in the learner's language.
3. **Numbers are never hallucinated.** Maths with numbers is solved by a
   deterministic local solver; CAIMEX writes the wording. *Changed numbers
   still work* — this is the judge-proof part.
4. **Languages:** English, Shona, isiNdebele. Every CAIMEX reply is anchored
   on the authentic phrasing from the supplied answer key and validated;
   honest note: Ndebele is strong for factual/short answers, weaker for
   long conceptual prose (like a good learner).
5. **Memory:** the tutor tracks the current problem, step index and language —
   `next` / `explain again` work, also in Shona/Ndebele.

## 4:00–8:00 — Live judge prompts

Hand the laptop to the judges. Suggested flow if they ask "what should I type?":

| # | Type this | What it shows |
|---|---|---|
| 1 | `A right-angled triangle has short sides of 9 cm and 12 cm. How long is the longest side?` | Deterministic solver (15 cm) |
| 2 | change to `5 cm and 12 cm` | New numbers → 13 cm (no memorisation) |
| 3 | `explain again` | Memory + re-explanation |
| 4 | `Explain step by step: Solve 6x + 14 = 38.` then `next`, `next` | Step-by-step flow |
| 5 | Language selector → **Shona**, then `Gadzirisa 7x + 5 = 40.` | Shona reply, verified answer |
| 6 | `Handinzwisise, tsanangura zvakare` | Shona "explain again" |
| 7 | Language selector → **isiNdebele**, `Yini uphawu lwe-potassium?` | Ndebele reply |
| 8 | `Ngubani ozanqoba iligi yebhola kulumnyaka?` | Out-of-scope refusal in Ndebele |
| 9 | `What gas do plants take in for photosynthesis?` then `...give out...` | Science facts, both directions |
| 10 | 🎤 **Mic**: speak "What is the capital city of Zimbabwe?" | Speech-to-text via CAIMEX |
| 11 | ▶ **Speaker** on any reply | Read-aloud via CAIMEX TTS |

Do **not** type for the judges; let them. If anything odd is typed, the tutor
still answers with something safe — that is the point of the fallbacks.

## 8:00–10:00 — Questions (be ready with)

- **"Where do answers come from?"** — the badge on every reply shows the
  source: verified solver, supplied key, CAIMEX+syllabus, refusal, fallback.
- **"What if CAIMEX is down?"** — safe localized fallback replies; the app
  never crashes; the health panel shows CAIMEX status.
- **"Ndebele quality?"** — honest: short factual answers are solid (anchored
  on the key's authentic Ndebele); conceptual prose is understandable but not
  native-perfect. Zulu-capable models drift, so replies are validated and
  re-anchored.
- **"How is 160 enforced?"** — server-side validator + retry + template
  fallback + API-boundary guarantee. `results/summary.md` shows 0 violations
  over 69 evaluated turns.

## Fallback prompts (if judges are shy)

Use the chips on the left panel: Pythagoras (EN), Linear equation (SN),
Element symbol (ND), `explain again`, `next`.
