"""SMS Tutor evaluation harness.

Loads the SUPPLIED practice questions and answer key directly from the
challenge pack (no recreated content) and runs every scenario through the
real engine. Also runs a separate unseen/adversarial set to measure
generalisation. Produces a visible pass/fail summary and JSONL records.

Check semantics (derived from the supplied key):
- "must": list of groups; each group is a list of acceptable alternatives.
- A leading '=' means case-sensitive matching; otherwise case-insensitive.
- Matching is done on the raw reply AND a whitespace-stripped variant
  (the key's own reference replies contain 'x = 10' while checks say 'x=10').
- checks.turns lists the reply indices a check applies to (0-based).
- key.nonempty lists turns whose replies must be non-empty.
Every reply must also be <= 160 characters.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import engine  # noqa: E402
from app import knowledge  # noqa: E402
from app import language as langs  # noqa: E402
from app.session import Session  # noqa: E402

MAX_CHARS = 160


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", "", s)


def contains_alt(text: str, alt: str) -> bool:
    """Alternative matching: raw + whitespace-stripped, with '=' case-sensitivity."""
    case_sensitive = alt.startswith("=")
    needle = alt[1:] if case_sensitive else alt.lower()
    targets = [text, norm_ws(text)]
    if not case_sensitive:
        targets = [t.lower() for t in targets]
        needle_variants = [needle, norm_ws(needle)]
    else:
        needle_variants = [needle, norm_ws(needle)]
    for t in targets:
        for n in needle_variants:
            if n and n in t:
                return True
    return False


def numeric_substring_only(text: str, alt: str) -> bool:
    """True if a purely-numeric alternative matched only inside a longer number."""
    if not re.fullmatch(r"\d+(\.\d+)?", alt):
        return False
    pattern = re.compile(rf"(?<![\d.]){re.escape(alt)}(?![\d])")
    return not bool(pattern.search(text.lower())) and alt in norm_ws(text).lower()


def run_scenario(sc, engine_module, forced_lang: str | None = None) -> dict:
    """Run one scenario (dict with turns/checks) through a fresh session."""
    session = Session(id=f"eval-{sc['id']}")
    records = []
    for i, user_text in enumerate(sc["turns"]):
        t0 = time.time()
        turn = engine_module.respond(session, user_text, forced_lang=forced_lang)
        dt = int((time.time() - t0) * 1000)
        records.append({
            "turn": i,
            "user": user_text,
            "reply": turn.text,
            "chars": len(turn.text),
            "source": turn.source,
            "subject": turn.subject,
            "latency_ms": turn.latency_ms or dt,
            "model": turn.meta.get("model", ""),
        })

    result = {
        "id": sc["id"],
        "lang": sc.get("lang", "en"),
        "subject": sc.get("subject", ""),
        "kind": sc.get("kind", ""),
        "turns": records,
        "checks_passed": 0,
        "checks_failed": 0,
        "failures": [],
        "char_ok": all(r["chars"] <= MAX_CHARS for r in records),
        "nonempty_ok": True,
        "language_flags": [],
        "weak_numeric": [],
        "auto_verdict": "PASS",
    }

    # non-empty requirements
    for idx in sc.get("nonempty", []):
        if idx < len(records) and not records[idx]["reply"].strip():
            result["nonempty_ok"] = False
            result["failures"].append({"turn": idx, "type": "nonempty"})

    # supplied checks
    for check in sc.get("checks", []):
        idxs = check.get("turns", [0])
        joined = " ".join(records[i]["reply"] for i in idxs if i < len(records))
        for group in check.get("must", []):
            if any(contains_alt(joined, alt) for alt in group):
                result["checks_passed"] += 1
                for alt in group:
                    if numeric_substring_only(joined, alt):
                        result["weak_numeric"].append(alt)
            else:
                result["checks_failed"] += 1
                result["failures"].append({
                    "turn": idxs,
                    "type": "must",
                    "expected_any": group,
                    "got": [records[i]["reply"] for i in idxs if i < len(records)],
                })

    # language flags (auto-detectable issues; wording quality stays human review)
    expected_lang = sc.get("lang", "en")
    for r in records:
        detected = langs.detect_language(r["user"])  # sanity of our detection
        reply_lang = _reply_language(r["reply"])
        if expected_lang in ("sn", "nd") and reply_lang == "en" and len(r["reply"]) > 25:
            result["language_flags"].append({"turn": r["turn"], "reply_lang": reply_lang})

    if result["failures"] or not result["char_ok"] or not result["nonempty_ok"]:
        result["auto_verdict"] = "FAIL"
    return result


def _reply_language(text: str) -> str:
    t = f" {text.lower()} "
    sn_hits = len([p for p in langs.SN_MARKERS if len(p) >= 5 and p in t])
    nd_hits = len([p for p in langs.ND_MARKERS if len(p) >= 5 and p in t])
    if sn_hits == 0 and nd_hits == 0:
        return "en"
    return "sn" if sn_hits >= nd_hits else "nd"


def load_scenarios(pack_dir: Path) -> list[dict]:
    questions = {}
    with open(pack_dir / "practice_questions.jsonl", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                q = json.loads(line)
                questions[q["id"]] = q
    key = {}
    with open(pack_dir / "practice_key.jsonl", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                k = json.loads(line)
                key[k["id"]] = k
    out = []
    for qid in sorted(questions):
        q, k = questions[qid], key.get(qid, {})
        out.append({
            "id": qid,
            "turns": q["turns"],
            "lang": k.get("lang", "en"),
            "subject": k.get("subject", ""),
            "kind": k.get("kind", "single"),
            "checks": k.get("checks", []),
            "nonempty": k.get("nonempty", []),
            "expected": k.get("expected", ""),
        })
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="SMS Tutor evaluation")
    parser.add_argument("--pack", default=str(knowledge.config.CHALLENGE_PACK_DIR))
    parser.add_argument("--unseen", default=str(ROOT / "eval" / "unseen_tests.jsonl"))
    parser.add_argument("--out", default=str(ROOT / "results"))
    parser.add_argument("--skip-practice", action="store_true")
    parser.add_argument("--skip-unseen", action="store_true")
    parser.add_argument(
        "--lang-mode", choices=["forced", "auto"], default="forced",
        help="forced = simulate the UI language selector (scenario language); "
             "auto = rely on automatic language detection",
    )
    args = parser.parse_args()

    pack_dir = Path(args.pack)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    scenarios = [] if args.skip_practice else load_scenarios(pack_dir)
    unseen = []
    if not args.skip_unseen and Path(args.unseen).is_file():
        with open(args.unseen, encoding="utf-8") as fh:
            unseen = [json.loads(line) for line in fh if line.strip()]

    results = []
    forced = None if args.lang_mode == "auto" else None  # set per scenario below
    print(f"Running {len(scenarios)} supplied + {len(unseen)} unseen scenarios "
          f"(lang-mode={args.lang_mode}) ...\n")

    # Language-detection audit (no engine calls): how well does auto detection
    # match the scenario language on first turns?
    detect_total, detect_ok = 0, 0
    per_lang = {"en": [0, 0], "sn": [0, 0], "nd": [0, 0]}
    for sc in scenarios + unseen:
        if sc.get("lang") in per_lang and sc["turns"]:
            want = sc["lang"]
            got = langs.detect_language(sc["turns"][0])
            detect_total += 1
            per_lang[want][1] += 1
            if got == want:
                detect_ok += 1
                per_lang[want][0] += 1

    for sc in scenarios:
        res = run_scenario(sc, engine, forced_lang=sc.get("lang") if args.lang_mode == "forced" else None)
        res["set"] = "practice"
        results.append(res)
        mark = "PASS" if res["auto_verdict"] == "PASS" else "FAIL"
        print(f"[{mark}] {res['id']} ({sc['kind']}/{sc['lang']}) checks+{res['checks_passed']}/-{res['checks_failed']}")
        for f in res["failures"]:
            print(f"      FAIL {f}")
    for sc in unseen:
        res = run_scenario(sc, engine, forced_lang=sc.get("lang") if args.lang_mode == "forced" else None)
        res["set"] = "unseen"
        results.append(res)
        mark = "PASS" if res["auto_verdict"] == "PASS" else "FAIL"
        print(f"[{mark}] {res['id']} ({sc.get('kind', '')}/{sc.get('lang', '')}) checks+{res['checks_passed']}/-{res['checks_failed']}")
        for f in res["failures"]:
            print(f"      FAIL {f}")

    # ---- summary ----
    total = len(results)
    passed = sum(1 for r in results if r["auto_verdict"] == "PASS")
    all_turns = [t for r in results for t in r["turns"]]
    latencies = [t["latency_ms"] for t in all_turns]
    sources = {}
    for t in all_turns:
        sources[t["source"]] = sources.get(t["source"], 0) + 1
    overlong = [t for t in all_turns if t["chars"] > MAX_CHARS]
    lang_flagged = sum(1 for r in results if r["language_flags"])
    weak = [(r["id"], a) for r in results for a in r["weak_numeric"]]

    summary = {
        "total_scenarios": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(100 * passed / total, 1) if total else 0.0,
        "lang_mode": args.lang_mode,
        "detection_accuracy": {
            "overall": f"{detect_ok}/{detect_total}",
            "en": f"{per_lang['en'][0]}/{per_lang['en'][1]}",
            "sn": f"{per_lang['sn'][0]}/{per_lang['sn'][1]}",
            "nd": f"{per_lang['nd'][0]}/{per_lang['nd'][1]}",
        },
        "total_turns": len(all_turns),
        "char_limit_violations": len(overlong),
        "nonempty_failures": sum(1 for r in results if not r["nonempty_ok"]),
        "language_flagged_scenarios": lang_flagged,
        "weak_numeric_matches": weak,
        "latency_ms_avg": round(statistics.mean(latencies), 0) if latencies else 0,
        "latency_ms_p95": round(sorted(latencies)[int(0.95 * len(latencies)) - 1], 0) if latencies else 0,
        "sources": sources,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }

    lines = [
        "# SMS Tutor — Evaluation Summary",
        f"",
        f"Generated: {summary['generated_at']}",
        f"",
        f"| Metric | Value |",
        f"|---|---|",
        f"| Scenarios | {total} ({passed} passed, {total - passed} failed) |",
        f"| Pass rate | {summary['pass_rate']}% |",
        f"| Language mode | {args.lang_mode} |",
        f"| Detection audit (first turns) | {summary['detection_accuracy']} |",
        f"| Turns | {len(all_turns)} |",
        f"| Replies over {MAX_CHARS} chars | {len(overlong)} |",
        f"| Non-empty failures | {summary['nonempty_failures']} |",
        f"| Language-flagged scenarios | {lang_flagged} (human review) |",
        f"| Avg latency | {summary['latency_ms_avg']} ms |",
        f"| p95 latency | {summary['latency_ms_p95']} ms |",
        f"| Sources | {sources} |",
        f"| Weak numeric matches (review) | {weak} |",
    ]
    fails = [r for r in results if r["auto_verdict"] == "FAIL"]
    if fails:
        lines.append("\n## Failures\n")
        for r in fails:
            lines.append(f"- **{r['id']}** ({r['set']}, {r['kind']}/{r['lang']}): {r['failures']}")
    flags = [r for r in results if r["language_flags"]]
    if flags:
        lines.append("\n## Language flags (human review)\n")
        for r in flags:
            for fl in r["language_flags"]:
                t = r["turns"][fl["turn"]]
                lines.append(f"- **{r['id']}** turn {fl['turn']} [{r['lang']}, reply looks {fl['reply_lang']}]: {t['reply']}")

    (out_dir / "eval_results.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in results), encoding="utf-8"
    )
    (out_dir / "summary.md").write_text("\n".join(lines), encoding="utf-8")

    print("\n==== SUMMARY ====")
    for k, v in summary.items():
        print(f"{k}: {v}")
    print(f"\nResults written to {out_dir / 'summary.md'} and eval_results.jsonl")
    verdict = "ALL PASS" if passed == total and not overlong else "FAILURES PRESENT"
    print(f"VERDICT: {verdict}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
