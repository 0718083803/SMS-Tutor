"""Phase-3 regression: conversation memory and follow-up context.

Covers the exact conversation from the failure report plus Shona/Ndebele
conversations, session isolation, reset behaviour and intervening messages.
Every check is automated; language QUALITY remains honest (structure only).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import engine  # noqa: E402
from app.session import Session, STORE  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


def send(sess, text, lang=None):
    return engine.respond(sess, text, forced_lang=lang)


# ============================== 1. The exact reported conversation ===========
print("\n--- 1. Nitrogen conversation (the reported failure) ---")
s = Session(id="mem-n")

t0 = send(s, "Explain why plants need nitrogen to grow.")
check("M1 initial question answered with nitrogen content",
      "nitrogen" in t0.text.lower() and t0.chars <= 160 and t0.source != "refusal",
      f"[{t0.source}] {t0.text}")

t1 = send(s, "Explain again.")
check("M2 'Explain again.' re-explains the SAME topic (nitrogen)",
      "nitrogen" in t1.text.lower() and t1.source in ("caimex_again", "template") and t1.chars <= 160,
      f"[{t1.source}] {t1.text}")

t2 = send(s, "Give me an example.")
check("M3 'Give me an example.' gives an on-topic example (not refusal, not unrelated)",
      t2.source != "refusal" and t2.chars <= 160
      and any(w in t2.text.lower() for w in ("nitrogen", "legume", "bean", "maize", "fertiliser", "fertilizer", "chlorophyll")),
      f"[{t2.source}] {t2.text}")

t3 = send(s, "What happens if the plant lacks it?")
check("M4 'What happens if the plant lacks it?' resolves 'it' (deficiency answer, no refusal)",
      t3.source != "refusal" and t3.chars <= 160
      and any(w in t3.text.lower() for w in ("yellow", "stunted", "chlorosis", "chlorophyll", "protein", "growth")),
      f"[{t3.source}] {t3.text}")

t4 = send(s, "Next.")
check("M5 'Next.' advances the same interaction (not 'no problem is open')",
      "no problem is open" not in t4.text.lower() and t4.chars <= 160
      and any(w in t4.text.lower() for w in ("nitrogen", "nitrate", "growth", "leaf", "chlorophyll", "protein", "roots", "soil")),
      f"[{t4.source}] {t4.text}")

# ============================== 2. Shona conversation ========================
print("\n--- 2. Shona conversation with Shona follow-ups ---")
s = Session(id="mem-sn")
t0 = send(s, "Tsanangura photosynthesis.", "sn")
t1 = send(s, "Tsanangura zvakare.", "sn")
t2 = send(s, "Ndipa muenzaniso.", "sn")
t3 = send(s, "Chii chinoitika kana mvura yashaya?", "sn")
check("M6 sn: topic + follow-ups stay in Shona and on-topic",
      all(t.lang == "sn" for t in (t0, t1, t2, t3))
      and all(t.chars <= 160 for t in (t0, t1, t2, t3))
      and all(t.source != "refusal" for t in (t0, t1, t2, t3))
      and any(w in t1.text.lower() for w in ("photosynthesis", "mvura", "chiedza", "co2", "carbon"))
      and any(w in t2.text.lower() or w in t3.text.lower() for w in ("mvura", "photosynthesis", "miti", "chiedza")),
      f"t0[{t0.source}] {t0.text} || t1[{t1.source}] {t1.text} || t2[{t2.source}] {t2.text} || t3[{t3.source}] {t3.text}")

# ============================== 3. Ndebele conversation ======================
print("\n--- 3. Ndebele conversation with Ndebele follow-ups ---")
s = Session(id="mem-nd")
t0 = send(s, "Chaza i-erosion.", "nd")
t1 = send(s, "Chaza futhi.", "nd")
t2 = send(s, "Ngiphe isibonelo.", "nd")
t3 = send(s, "Kwenzekani uma umhlabathi ulahlekile?", "nd")
check("M7 nd: topic + follow-ups stay in Ndebele and on-topic",
      all(t.lang == "nd" for t in (t0, t1, t2, t3))
      and all(t.chars <= 160 for t in (t0, t1, t2, t3))
      and all(t.source != "refusal" for t in (t0, t1, t2, t3))
      and any(w in t1.text.lower() for w in ("erosion", "mhlabathi", "soil"))
      and any(w in t2.text.lower() or w in t3.text.lower() for w in ("erosion", "mhlabathi", "soil", "amanzi")),
      f"t0[{t0.source}] {t0.text} || t1[{t1.source}] {t1.text} || t2[{t2.source}] {t2.text} || t3[{t3.source}] {t3.text}")

# ============================== 4. Session isolation =========================
print("\n--- 4. Two sessions run independently ---")
sa = Session(id="mem-iso-a")
sb = Session(id="mem-iso-b")
ta0 = send(sa, "What is photosynthesis?")
tb0 = send(sb, "What is soil erosion?")
ta1 = send(sa, "Explain again.")
tb1 = send(sb, "Explain again.")
check("M8 session A follow-up refers to photosynthesis, session B to soil erosion",
      "photosynthesis" in ta1.text.lower() or any(w in ta1.text.lower() for w in ("sunlight", "chlorophyll", "glucose", "oxygen"))
      and ("erosion" in tb1.text.lower() or any(w in tb1.text.lower() for w in ("soil", "water", "wind")))
      and "erosion" not in ta1.text.lower() and "photosynthesis" not in tb1.text.lower(),
      f"A: {ta1.text} || B: {tb1.text}")

# ============================== 5. Reset behaviour ===========================
print("\n--- 5. Reset clears context; follow-up asks for topic ---")
s = Session(id="mem-reset")
send(s, "Explain why plants need nitrogen to grow.")
s2 = STORE.reset(s.id)  # explicit reset (the UI 'New' button equivalent)
t = send(s2, "What happens if it is absent?")
check("M9 after reset, referential follow-up asks for the topic (no invention, no refusal)",
      t.source != "refusal" and "nitrogen" not in t.text.lower() and t.chars <= 160 and t.text.strip(),
      f"[{t.source}] {t.text}")

# ============================== 6. Intervening messages ======================
print("\n--- 6. Follow-up after several intervening messages ---")
s = Session(id="mem-intervene")
t0 = send(s, "What is photosynthesis?")
send(s, "What is 15% of 40?")           # intervening maths
send(s, "What is the capital city of Zimbabwe?")  # intervening fact
t = send(s, "Explain again.")
check("M10 'Explain again.' after intervening messages re-explains the MOST RECENT topic (Harare)",
      "harare" in t.text.lower() or "zimbabwe" in t.text.lower(),
      f"[{t.source}] {t.text}")

# ============================== summary ======================================
print("\n==== MEMORY REGRESSION SUMMARY ====")
passed = sum(1 for _, ok, _ in results if ok)
print(f"{passed}/{len(results)} checks passed")
for name, ok, detail in results:
    if not ok:
        print(f"  FAILED: {name} :: {detail[:220]}")

out = ROOT / "results" / "regression_memory.md"
lines = [
    "# Regression — conversation memory and follow-up context",
    "",
    f"Checks passed: {passed}/{len(results)}",
    "",
    "| Check | Result |",
    "|---|---|",
]
lines += [f"| {n} | {'PASS' if ok else 'FAIL'} |" for n, ok, _ in results]
out.write_text("\n".join(lines), encoding="utf-8")
print(f"\nWritten: {out}")
sys.exit(0 if passed == len(results) else 1)
