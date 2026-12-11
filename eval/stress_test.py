"""Judge-prompt stress test: rapid fire, parallel conversations, edge cases."""
import concurrent.futures
import sys
import time

import httpx

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = "http://127.0.0.1:8000"

FAIL = 0


def chat(text, session_id=None, lang="auto", timeout=60):
    r = httpx.post(f"{BASE}/api/chat", json={
        "session_id": session_id, "text": text, "lang": lang,
    }, timeout=timeout)
    return r


print("=== 1. rapid successive messages (same session, no waiting) ===")
sid = None
texts = ["Solve 2x + 4 = 18.", "next", "explain again", "What is 20% of 60?", "Who is the president of France?"]
for t in texts:
    r = chat(t, sid)
    if r.status_code != 200:
        print(f"  HTTP {r.status_code} for {t!r}")
        FAIL += 1
        continue
    d = r.json()
    sid = d["session_id"]
    rep = d["reply"]
    ok = rep["chars"] <= 160
    FAIL += 0 if ok else 1
    print(f"  [{'OK' if ok else 'FAIL'} {rep['chars']:3d}ch {rep['latency_ms']:5d}ms] {t!r} -> {rep['text']}")

print("\n=== 2. parallel separate conversations ===")
def one(i):
    prompts = [
        "A right-angled triangle has short sides of 5 cm and 12 cm. How long is the longest side?",
        "Yini uphawu lwe-iron?",
        "What is the capital city of Zimbabwe?",
        "Tsanangura convectional rainfall.",
    ]
    r = chat(prompts[i % len(prompts)])
    if r.status_code != 200:
        return (False, f"HTTP {r.status_code}", 0)
    d = r.json()
    return (d["reply"]["chars"] <= 160, d["reply"]["text"], d["reply"]["latency_ms"])

with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
    for ok, text, ms in ex.map(one, range(8)):
        FAIL += 0 if ok else 1
        print(f"  [{'OK' if ok else 'FAIL'} {ms:5d}ms] {text}")

print("\n=== 3. ambiguous / misspelled / long ===")
edge = [
    "explain",  # ambiguous
    "Wht is the squre root of 144?",  # misspelled maths
    "plz plz plz tell me everything about photosynthesis with all details examples and diagrams and the full process step by step including light and dark reactions and how it helps farming",  # long
    "hello",  # greeting
    " ",  # whitespace only -> 400 expected
]
for t in edge:
    r = chat(t)
    if t.strip() == "":
        ok = r.status_code == 400
        print(f"  [{'OK' if ok else 'FAIL'}] empty input -> HTTP {r.status_code} (expect 400)")
        FAIL += 0 if ok else 1
        continue
    if r.status_code != 200:
        print(f"  [FAIL] {t!r} -> HTTP {r.status_code}: {r.text[:100]}")
        FAIL += 1
        continue
    rep = r.json()["reply"]
    ok = rep["chars"] <= 160 and rep["text"].strip() != ""
    FAIL += 0 if ok else 1
    print(f"  [{'OK' if ok else 'FAIL'} {rep['chars']:3d}ch {rep['latency_ms']:5d}ms] {t[:40]!r} -> {rep['text']}")

print("\n=== 4. language selector (forced) ===")
for lang, text in [
    ("sn", "What is 15% of 40?"),   # English text, forced Shona reply
    ("nd", "What is the symbol of sodium?"),
    ("en", "Gadzirisa 3x + 3 = 12."),
]:
    r = chat(text, lang=lang)
    rep = r.json()["reply"]
    ok = rep["chars"] <= 160 and rep["lang"] == lang
    FAIL += 0 if ok else 1
    print(f"  [{'OK' if ok else 'FAIL'} {rep['lang']} {rep['chars']:3d}ch] {text!r} -> {rep['text']}")

print(f"\nTOTAL FAILURES: {FAIL}")
sys.exit(1 if FAIL else 0)
