"""HTTP smoke test against the running local server (the exact stack judges hit)."""
import json
import sys
import time

import httpx

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = "http://127.0.0.1:8000"

PROMPTS = [
    ("en", None, "A right-angled triangle has short sides of 9 cm and 40 cm. How long is the longest side?"),
    ("sn", "sn", "Gadzirisa 7x + 5 = 40."),
    ("nd", None, "Yini i-square root ka 676?"),
    ("en", None, "explain again"),
    ("en", None, "Who won the football league last year?"),
    ("sn", None, "Ndeipi guta guru reZimbabwe?"),
]

session_id = None
failures = 0
print(f"smoke test against {BASE}\n")
for expect_lang, forced, text in PROMPTS:
    t0 = time.time()
    try:
        r = httpx.post(f"{BASE}/api/chat", json={
            "session_id": session_id, "text": text, "lang": forced or "auto",
        }, timeout=60)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR reaching server: {exc!r}")
        sys.exit(2)
    dt = (time.time() - t0) * 1000
    if r.status_code != 200:
        print(f"HTTP {r.status_code}: {r.text[:200]}")
        failures += 1
        continue
    data = r.json()
    session_id = data["session_id"]
    reply = data["reply"]
    ok_chars = reply["chars"] <= 160
    if not ok_chars:
        failures += 1
    status = "OK " if ok_chars else "FAIL"
    print(f"[{status} {dt:5.0f}ms {reply['chars']:3d}ch {reply['source']:>15s} {reply['lang']}] {text[:44]}")
    print(f"       -> {reply['text']}")

# health + a transcription roundtrip with a real CAIMEX-generated clip
r = httpx.get(f"{BASE}/api/health", timeout=60)
print(f"\nhealth: {r.status_code} {r.json()}")

tts = httpx.post(f"{BASE}/api/tts", json={"text": "What is the capital city of Zimbabwe?"}, timeout=60)
if tts.status_code == 200:
    import base64
    audio = base64.b64decode(tts.json()["audio_base64"])
    tr = httpx.post(f"{BASE}/api/transcribe", content=audio,
                    headers={"Content-Type": "audio/mpeg"}, timeout=90)
    print(f"tts->transcribe roundtrip: {tr.status_code} {tr.json().get('text', '')!r}")
else:
    print(f"tts endpoint: HTTP {tts.status_code}")
    failures += 1

print(f"\nFAILURES: {failures}")
sys.exit(1 if failures else 0)
