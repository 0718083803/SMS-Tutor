"""Browser-path verification: the exact reported cases through the real HTTP API."""
import sys
import json
import time

import httpx

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = "http://127.0.0.1:8000"

CASES = [
    ("H1", "nd", "Yini isibonakaliso sekhemikhali se-potassium?", lambda r: "k" in r.lower()),
    ("H2", "sn", "Chii chinokonzera kushanduka kwemwaka wegore?", lambda r: True),  # semantic only
    ("H3", "sn", "Sei ropa richidiwa kutakura oxygen mumuviri?", lambda r: any(w in r.lower() for w in ("ropa", "blood", "respiration", "muviri", "zvitokwe", "hetero"))),
    ("H4", "sn", "Kana 3x + 5 = 20, x inokosha ngani?", lambda r: "5" in r),
    ("H5", "nd", "Kuyini ukuguguleka komhlabathi njalo kubangelwa yini?", lambda r: True),
    ("H6", "en", "How does a plane mirror form an image?", lambda r: "mirror" in r.lower() or "virtual" in r.lower()),
    ("H7", "en", "Who won the football league last year?", lambda r: "syllabus" in r.lower()),
]

fails = 0
sid = None
print(f"browser-path verification against {BASE}\n")
for cid, lang, text, content_ok in CASES:
    t0 = time.time()
    r = httpx.post(f"{BASE}/api/chat", json={"session_id": None, "text": text, "lang": lang}, timeout=90)
    dt = (time.time() - t0) * 1000
    if r.status_code != 200:
        print(f"[FAIL {cid}] HTTP {r.status_code}: {r.text[:120]}")
        fails += 1
        continue
    rep = r.json()["reply"]
    refused = rep["source"] == "refusal"
    ok = content_ok(rep["text"]) and (not refused if cid != "H7" else refused) and rep["chars"] <= 160 and rep["lang"] == lang
    fails += 0 if ok else 1
    print(f"[{'OK' if ok else 'FAIL'} {cid} {rep['lang']} {rep['chars']:3d}ch {dt:5.0f}ms {rep['source']:>15s}] {text[:48]}")
    print(f"      -> {rep['text']}")

# UI assets
for path in ("/", "/static/app.js", "/static/style.css", "/api/health", "/health"):
    rr = httpx.get(f"{BASE}{path}", timeout=30)
    print(f"GET {path}: {rr.status_code}")

print(f"\nFAILURES: {fails}")
sys.exit(1 if fails else 0)
