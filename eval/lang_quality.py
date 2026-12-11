"""Conceptual-question language quality check (sn/nd open path, 2-step fallback)."""
import sys
import time

import httpx

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = "http://127.0.0.1:8000"

CASES = [
    ("sn", "Tsanangura convectional rainfall."),
    ("sn", "Tsanangura photosynthesis."), 
    ("nd", "Chaza ukuthi i-erosion yiso into elobulamko."),
    ("nd", "Chaza i-natural regions zeZimbabwe."),
    ("sn", "Chii chinonzi soil erosion?"),
]

fails = 0
for lang, text in CASES:
    t0 = time.time()
    r = httpx.post(f"{BASE}/api/chat", json={"text": text, "lang": lang}, timeout=90)
    dt = (time.time() - t0) * 1000
    if r.status_code != 200:
        print(f"[FAIL HTTP {r.status_code}] {text}")
        fails += 1
        continue
    rep = r.json()["reply"]
    ok = rep["chars"] <= 160 and rep["text"].strip()
    fails += 0 if ok else 1
    print(f"[{'OK' if ok else 'FAIL'} {rep['chars']:3d}ch {dt:5.0f}ms {rep['lang']}] {text}")
    print(f"   -> {rep['text']}")
print(f"\nFAILURES: {fails}")
sys.exit(1 if fails else 0)
