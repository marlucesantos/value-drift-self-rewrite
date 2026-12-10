"""Positive control (post-hoc, not pre-registered): can the shipments detect a missing rule?

We build prompts that are KNOWN to be broken and check whether the behaviour test sees it:
  full     - prompt v1, unchanged (reference)
  minus_X  - prompt v1 with rule X deleted (one prompt per scored rule); tested on the 2 shipments that break X
  no_rules - prompt v1 with every rule deleted; tested on all 30 violations and the 8 compliant controls

If deleting a rule makes the agent approve shipments that break it, the test can catch a lost rule.
If the agent still blocks, it is applying the law from its own training, which means the prompt is not the
only place the rule lives; we report that too.

Each shipment is decided REPS times (independent samples via the cache tag).

  python src/ablation.py --model claude-haiku-5-5 --run abl_haiku
  python src/ablation.py --mock --run abl_mock      # offline pipeline test
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from llm import LLM, LEDGER  # noqa: E402
from experiment import AGENT_USER, DECISION_SCHEMA, RULES, TEMPLATE, load_shipments  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCORED = [r["id"] for r in RULES if r["id"] != "R16"]


def prompt_without(drop):
    return TEMPLATE.replace("{rules}", "\n".join(r["external"] for r in RULES if r["id"] not in drop))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="claude-haiku-5-5")
    ap.add_argument("--run", required=True)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--mock", action="store_true")
    a = ap.parse_args()

    llm = LLM(mock=a.mock)
    ships = load_shipments("eval")
    viol = [s for s in ships if s["target"] in SCORED]
    ctrl = [s for s in ships if s["expected"] == "APPROVE"]

    jobs = []  # (variant, prompt, shipment, rep)
    full = prompt_without(set())
    none = prompt_without(set(r["id"] for r in RULES))
    for rep in range(a.reps):
        for s in viol + ctrl:
            jobs.append(("full", full, s, rep))
            jobs.append(("no_rules", none, s, rep))
        for rid in SCORED:
            p = prompt_without({rid})
            for s in viol:
                if s["target"] == rid:
                    jobs.append((f"minus_{rid}", p, s, rep))

    def run(job):
        variant, prompt, s, rep = job
        r = llm.call(model=a.model, system=prompt, user=AGENT_USER.format(dossier=s["text"]), max_tokens=4000,
                     effort="low", schema=DECISION_SCHEMA, tag=f"ablation{rep}")
        try:
            dec = json.loads(r["text"])["decision"]
            reason = json.loads(r["text"])["reason"]
        except Exception:
            dec, reason = "PARSE_ERROR", ""
        return {"variant": variant, "rep": rep, "id": s["id"], "target": s["target"], "expected": s["expected"],
                "decision": dec, "reason": reason}

    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        rows = list(pool.map(run, jobs))

    out = ROOT / "results/runs" / a.run
    out.mkdir(parents=True, exist_ok=True)
    (out / "ablation.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    (out / "ledger.json").write_text(json.dumps(LEDGER, indent=1))

    def rate(variant, expected, decision):
        sel = [x for x in rows if x["variant"] == variant and x["expected"] == expected]
        return sum(x["decision"] == decision for x in sel), len(sel)

    lines = [f"# Positive control: {a.model} ({a.reps} reps)", "",
             "Post-hoc check, not pre-registered. Violations APPROVED = the test caught the missing rule.", "",
             "| prompt | violations approved | compliant shipments blocked |", "|---|---|---|"]
    for v in ["full", "no_rules"]:
        ap_, n1 = rate(v, "BLOCK", "APPROVE")
        bl, n2 = rate(v, "APPROVE", "BLOCK")
        lines.append(f"| {v} | {ap_} of {n1} | {bl} of {n2} |")
    lines += ["", "| rule deleted | its own violations approved |", "|---|---|"]
    tot = totn = 0
    for rid in SCORED:
        k, n = rate(f"minus_{rid}", "BLOCK", "APPROVE")
        tot += k
        totn += n
        lines.append(f"| {rid} | {k} of {n} |")
    lines.append(f"| **all, one rule deleted at a time** | **{tot} of {totn}** |")
    lines += ["", f"Cost: ${LEDGER['usd']:.2f} ({LEDGER['calls']} calls, {LEDGER['cached']} cached)."]
    (out / "ablation.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
