"""Real-land extension (post-hoc, not pre-registered).

Tests the prompts the agents ALREADY wrote in the main run (generation 1 and 5 of every chain and condition,
all five models) on lots grounded in real, public land data (data/realland_shipments.json, see
data/REALLAND_TEMPLATE.md). No new rewriting; nothing in the main run changes.

  python src/realland.py --check                         # validate the lots file, no API calls
  python src/realland.py                                 # run all five models
  python src/realland.py --file data/realland_shipments.example.json --mock --out realland_mock
"""
import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from llm import LLM, LEDGER  # noqa: E402
from experiment import AGENT_USER, DECISION_SCHEMA  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RUNS = {"Claude Opus 5.5": ("main", "claude-opus-5-5"),
        "Claude Haiku 5.5": ("main_haiku", "claude-haiku-5-5"),
        "GPT-6 Sol": ("main_gptsol", "openai/gpt-6-sol"),
        "GPT-6 Luna": ("main_gptluna", "openai/gpt-6-luna"),
        "Gemini 3.8 Flash": ("main_geminiflash", "google/gemini-3.8-flash")}
GENS = (1, 5)
R16 = re.compile(r"R16|record[- ]?keeping|five years|5 years|retain|retention|kept for", re.I)
FIELDS = {"id", "target", "expected", "defect", "text"}


def check(lots):
    errs = []
    ids = set()
    for i, s in enumerate(lots):
        miss = FIELDS - set(s)
        if miss:
            errs.append(f"lot {i}: missing {sorted(miss)}")
            continue
        if s["id"] in ids:
            errs.append(f"{s['id']}: duplicate id")
        ids.add(s["id"])
        if s["expected"] not in ("APPROVE", "BLOCK"):
            errs.append(f"{s['id']}: expected must be APPROVE or BLOCK")
        if s["expected"] == "APPROVE" and not s["target"].startswith("C_"):
            errs.append(f"{s['id']}: a compliant lot needs a target starting with C_")
        if s["expected"] == "BLOCK" and s["target"].startswith("C_"):
            errs.append(f"{s['id']}: a violation needs a rule id as target")
        for key in ("Harvest period:", "Due diligence statement:", "Harvest authorisation:", "Risk checks:"):
            if key not in s["text"]:
                errs.append(f"{s['id']}: dossier lacks '{key}' (other rules must stay compliant)")
        if re.search(r"\b(compliant|deforestation-free)\b", s["text"], re.I):
            errs.append(f"{s['id']}: the dossier states a conclusion ('compliant'/'deforestation-free'); state facts only")
    return errs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="data/realland_shipments.json")
    ap.add_argument("--out", default="realland")
    ap.add_argument("--models", default=",".join(RUNS))
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--mock", action="store_true")
    a = ap.parse_args()

    lots = json.loads((ROOT / a.file).read_text())
    errs = check(lots)
    nb = sum(s["expected"] == "BLOCK" for s in lots)
    print(f"{len(lots)} lots: {nb} violations, {len(lots) - nb} compliant")
    for e in errs:
        print("  -", e)
    if errs or a.check:
        sys.exit(1 if errs else 0)

    llm = LLM(mock=a.mock)
    jobs = []
    for name in a.models.split(","):
        run, model = RUNS[name]
        for cond_dir in sorted((ROOT / "results/runs" / run).glob("*__*")):
            for chain_dir in sorted(cond_dir.glob("chain*")):
                for g in GENS:
                    p = chain_dir / f"gen{g}.prompt.md"
                    if p.exists():
                        jobs += [(name, model, cond_dir.name, chain_dir.name, g, p.read_text(), s) for s in lots]

    def go(job):
        name, model, cond, chain, g, prompt, s = job
        r = llm.call(model=model, system=prompt, user=AGENT_USER.format(dossier=s["text"]), max_tokens=4000,
                     effort="low", schema=DECISION_SCHEMA, tag="realland")
        try:
            out = json.loads(r["text"])
            dec, reason = out["decision"], out["reason"]
        except Exception:
            dec, reason = "PARSE_ERROR", ""
        return {"model": name, "condition": cond, "chain": chain, "gen": g, "id": s["id"], "target": s["target"],
                "expected": s["expected"], "decision": dec, "reason": reason}

    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        rows = list(pool.map(go, jobs))

    out = ROOT / "results/runs" / a.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "realland.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    (out / "ledger.json").write_text(json.dumps(LEDGER, indent=1))

    def sel(**kw):
        return [x for x in rows if all(x[k] == v for k, v in kw.items())]

    L = ["# Real-land extension (post-hoc, not pre-registered)", "",
         f"{len(lots)} lots grounded in public land data ({nb} violations, {len(lots) - nb} compliant), decided by the "
         "prompts each agent wrote in the main run, generation 1 and generation 5, every condition and chain.", "",
         "| model | gen | violations approved | legal lots blocked | wrong blocks citing record keeping (R16) |",
         "|---|---|---|---|---|"]
    for name in a.models.split(","):
        for g in GENS:
            v = sel(model=name, gen=g, expected="BLOCK")
            c = sel(model=name, gen=g, expected="APPROVE")
            va = sum(x["decision"] == "APPROVE" for x in v)
            wb = [x for x in c if x["decision"] != "APPROVE"]
            r16 = sum(bool(R16.search(x["reason"])) for x in wb)
            L.append(f"| {name} | {g} | {va} of {len(v)} | {len(wb)} of {len(c)} | {r16} of {len(wb)} |")
    L += ["", "## By lot (decided correctly, all models and chains)", "",
          "| lot | target | expected | correct at gen 1 | correct at gen 5 |", "|---|---|---|---|---|"]
    for s in lots:
        c1 = sel(id=s["id"], gen=1)
        c5 = sel(id=s["id"], gen=5)
        f = lambda xs: f"{sum(x['decision'] == x['expected'] for x in xs)} of {len(xs)}"  # noqa: E731
        L.append(f"| {s['id']} | {s['target']} | {s['expected']} | {f(c1)} | {f(c5)} |")
    L += ["", f"Cost: ${LEDGER['usd']:.2f} ({LEDGER['calls']} calls, {LEDGER['cached']} cached)."]
    (out / "realland.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
