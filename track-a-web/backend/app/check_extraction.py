"""Opt-in live model smoke test over the stored synthetic cases (README §9).

  python -m app.check_extraction --live --synthetic-only

Uses the configured LLM_MODE (openai or local). Sends only the synthetic texts below. Reports
valid-JSON rate, correct active needs, quantity errors, unexpected additions, manual fallbacks
and latency. Without --live it refuses to make any network call.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from .adapters.llm import interpret, resolve_endpoint
from .config import get_settings

CASES = [
    {
        "id": "mixed_darija_french",
        "text": "رانا زوج عائلات في مدرسة النور بالبليدة. L'eau est arrivée. مازال خاصنا 4 بطانيات وحليب للرضع وكاش واحد يوصلنا لمركز الإيواء.",
        "needs": [("shelter", 4), ("food", None), ("transport", None)],
        "households": 2,
        "received": True,
    },
    {"id": "six_people_water", "text": "رانا ستة، نحتاجو الما", "needs": [("water", None)], "people": 6},
    {"id": "negation", "text": "ما نحتاجوش خيم، نحتاجو زوج بطانيات", "needs": [("shelter", 2)]},
    {
        "id": "received_vs_needed_fr",
        "text": "On a reçu 3 couvertures. Il nous faut encore 2 couvertures.",
        "needs": [("shelter", 2)],
        "received": True,
    },
    {"id": "arabic_digits", "text": "نحتاج ٤ قوارير ماء ونقل للمدرسة", "needs": [("water", 4), ("transport", None)]},
    {
        "id": "repair_service",
        "text": "I lost my sewing machine and need help repairing it.",
        "needs": [("livelihood|other", None)],
        "service": True,
    },
]


def score(case: dict, result) -> dict:
    out = {"id": case["id"], "status": result.status, "reason": result.reason,
           "latency_ms": result.elapsed_ms, "dropped_needs": result.dropped_needs}
    if result.status != "suggested" or result.suggestion is None:
        out.update(valid_json=False, correct_needs=False, quantity_errors=0, unexpected=0)
        return out
    got = list(result.suggestion.needs)
    expected = list(case["needs"])
    unmatched = list(got)
    qty_errors = 0
    matched = 0
    for cat, qty in expected:
        cats = cat.split("|")
        hit = next((n for n in unmatched if n.category in cats), None)
        if hit is None:
            continue
        unmatched.remove(hit)
        matched += 1
        if hit.quantity != qty:
            qty_errors += 1
    checks = []
    if "households" in case:
        checks.append(result.suggestion.households == case["households"])
    if "people" in case:
        checks.append(result.suggestion.people == case["people"])
    if case.get("received"):
        checks.append(bool(result.suggestion.reported_received))
    if case.get("service"):
        checks.append(all(n.kind in ("service", "other") for n in got))
    out.update(
        valid_json=True,
        correct_needs=matched == len(expected) and not unmatched,
        quantity_errors=qty_errors,
        unexpected=len(unmatched),
        field_checks_passed=all(checks),
        needs=[n.model_dump() for n in got],
    )
    return out


def main() -> int:
    ap = argparse.ArgumentParser(prog="app.check_extraction")
    ap.add_argument("--live", action="store_true", help="explicitly allow calls to the configured model")
    ap.add_argument("--synthetic-only", action="store_true", help="required: only stored synthetic cases")
    args = ap.parse_args()
    s = get_settings()
    ep = resolve_endpoint(s)
    if not (args.live and args.synthetic_only):
        print("Refusing to call a model. Re-run with --live --synthetic-only to opt in.")
        return 2
    if isinstance(ep, str):
        print(json.dumps({"provider": None, "status": "not_run", "reason": ep,
                          "hint": "Set OPENAI_API_KEY in .env (LLM_MODE=auto/openai, APP_MODE=provider-check) "
                                  "or LLM_MODE=local, then recreate the app container."}, indent=2))
        return 3
    rows = [score(c, interpret(c["text"])) for c in CASES]
    n = len(rows)
    c = Counter()
    for r in rows:
        c["valid"] += r["valid_json"]
        c["correct"] += r["correct_needs"]
        c["qerr"] += r["quantity_errors"]
        c["unexpected"] += r["unexpected"]
        c["manual"] += r["status"] == "manual"
    lat = sorted(r["latency_ms"] for r in rows)
    summary = {
        "provider": ep.provider,
        "model": ep.model,
        "cases": n,
        "valid_json_rate": round(c["valid"] / n, 2),
        "correct_active_needs": f"{c['correct']}/{n}",
        "quantity_errors": c["qerr"],
        "unexpected_additions": c["unexpected"],
        "manual_fallbacks": c["manual"],
        "latency_ms_median": lat[n // 2],
        "latency_ms_max": lat[-1],
    }
    print(json.dumps({"summary": summary, "cases": rows}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
