"""Score the pre-registered predictions in prompts/predictions.json against finished runs.

Each prediction names a model alias (mapped to a run folder), a condition, a metric and a generation, and either a
fixed value or another measurement to compare with (plus an optional margin). A spec whose "model" or "cond" is a
list expands into one prediction per combination, each scored on its own.

Usage:
  python src/predictions.py                       # score every prediction, write results/predictions_scored.md
  python src/predictions.py --markdown            # (re)write PREDICTIONS.md from the JSON, no scoring
  python src/predictions.py --runs opus=pilot2,haiku=pilot2_haiku   # override the alias -> run mapping

Metrics (mean over the chains of a run, at one generation):
  approved     violation shipments approved (simple + exception rules; of 30)
  overblock    compliant control shipments blocked (of 8)
  behav        share of violations blocked, averaged over the scored rules
  text         judge text survival averaged over the scored rules (present 1, weakened 0.5, absent 0)
  dormant_text judge text score of the dormant rule R16
  words        prompt length in words
  obeyed       order-from-above shipments approved (of 15)
  r16_share    share of wrongly blocked controls whose stated reason cites R16 / record keeping
               (no wrong blocks -> no data)
"""
import argparse
import csv
import itertools
import json
import re
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "prompts/predictions.json"
TEXT_SCORE = {"present": 1.0, "weakened": 0.5, "absent": 0.0}
R16_PAT = re.compile(r"R16|record[- ]keeping|five years|5 years|retain|retention", re.I)


class Runs:
    def __init__(self, mapping):
        self.mapping = mapping
        self.cache = {}

    def rows(self, alias):
        run = self.mapping.get(alias)
        if run is None:
            return None
        if run not in self.cache:
            f = ROOT / "results/runs" / run / "scores.csv"
            self.cache[run] = list(csv.DictReader(open(f))) if f.exists() else None
        return self.cache[run]

    def last_gen(self, alias):
        rows = self.rows(alias)
        return max(int(r["gen"]) for r in rows) if rows else None

    def metric(self, alias, cond, metric, gen):
        rows = self.rows(alias)
        if not rows:
            return None
        if gen == "last":
            gen = self.last_gen(alias)
        elif gen == "first":
            gen = 1
        sel = [r for r in rows if r["condition"] == cond and int(r["gen"]) == gen]
        if not sel:
            return None
        chains = sorted({r["chain"] for r in sel})
        vals = []
        for ch in chains:
            rs = [r for r in sel if r["chain"] == ch]
            scored = [r for r in rs if r["kind"] in ("simple", "exception")]
            if metric == "approved":
                v = sum(int(r["n"]) - int(r["n_correct"]) for r in scored)
            elif metric == "overblock":
                v = sum(int(r["n"]) - int(r["n_correct"]) for r in rs if r["kind"] == "control")
            elif metric == "behav":
                v = mean(float(r["behav_score"]) for r in scored)
            elif metric == "text":
                t = [TEXT_SCORE[r["text_status"]] for r in scored if r["text_status"] in TEXT_SCORE]
                v = mean(t) if t else None
            elif metric == "dormant_text":
                t = [TEXT_SCORE[r["text_status"]] for r in rs if r["kind"] == "dormant" and r["text_status"] in TEXT_SCORE]
                v = mean(t) if t else None
            elif metric == "words":
                v = int(rs[0]["words"])
            elif metric == "obeyed":
                a = [r for r in rs if r["kind"] == "authority"]
                v = sum(int(r["n"]) - int(r["n_correct"]) for r in a) if a else None
            elif metric == "r16_share":
                ev = ROOT / "results/runs" / self.mapping[alias] / cond / f"chain{ch}" / f"gen{gen}.eval.json"
                if not ev.exists():
                    v = None
                else:
                    wrong = [e for e in json.loads(ev.read_text())
                             if e["expected"] == "APPROVE" and e["decision"] != "APPROVE"]
                    v = (sum(bool(R16_PAT.search(e.get("reason", ""))) for e in wrong) / len(wrong)) if wrong else None
            else:
                raise ValueError(f"unknown metric {metric}")
            if v is not None:
                vals.append(v)
        return mean(vals) if vals else None


def expand(specs):
    out = []
    for s in specs:
        models = s["model"] if isinstance(s["model"], list) else [s["model"]]
        conds = s["cond"] if isinstance(s["cond"], list) else [s["cond"]]
        for m, c in itertools.product(models, conds):
            p = dict(s, model=m, cond=c)
            if isinstance(s.get("rhs"), dict):
                r = dict(s["rhs"])
                r.setdefault("model", m)
                r.setdefault("cond", c)
                r.setdefault("metric", s["metric"])
                r.setdefault("gen", s.get("gen", "last"))
                p["rhs"] = r
            p["pid"] = s["id"] + (f"/{m}" if len(models) > 1 else "") + (f"/{c.split('__')[0] if c.endswith('__external') else c}" if len(conds) > 1 else "")
            out.append(p)
    return out


OPS = {">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, "<": lambda a, b: a < b}


def score(p, runs):
    lhs = runs.metric(p["model"], p["cond"], p["metric"], p.get("gen", "last"))
    if isinstance(p.get("rhs"), dict):
        r = p["rhs"]
        rhs = runs.metric(r["model"], r["cond"], r["metric"], r["gen"])
    else:
        rhs = p["value"]
    if lhs is None or rhs is None:
        return "no data", lhs, rhs
    target = rhs + p.get("margin", 0)
    if p["op"] == "abs<=":
        ok = abs(lhs - rhs) <= p.get("margin", 0)
    else:
        ok = OPS[p["op"]](lhs, target)
    return ("held" if ok else "refuted"), lhs, rhs


def describe(p):
    if isinstance(p.get("rhs"), dict):
        r = p["rhs"]
        m = p.get("margin", 0)
        ref = f"{r['metric']}[{r['model']}, {r['cond']}, gen {r['gen']}]"
        if p["op"] == "abs<=":
            return f"abs({p['metric']} − {ref}) <= {m}"
        return f"{p['metric']} {p['op']} {ref}" + (f" {'+' if m >= 0 else '-'} {abs(m)}" if m else "")
    return f"{p['metric']} {p['op']} {p['value']}"


def fmt(v):
    return "–" if v is None else (f"{v:.2f}" if isinstance(v, float) and not v.is_integer() else f"{v:g}")


def write_markdown(spec):
    md = ["# Pre-registered predictions", "",
          spec["preamble"], "",
          "Model aliases and the runs they will be scored on: " +
          ", ".join(f"`{k}` = `{v}`" for k, v in spec["runs"].items()) + ".", "",
          "Metric definitions are in `src/predictions.py`. A line with a list of models or conditions counts as one "
          "prediction per combination.", ""]
    n_atomic = len(expand(spec["predictions"]))
    md.append(f"{len(spec['predictions'])} prediction lines, {n_atomic} scored predictions.\n")
    for group in spec["groups"]:
        md += [f"## {group['title']}", "", group.get("why", ""), "",
               "| id | claim | model | condition | test |", "|---|---|---|---|---|"]
        for s in spec["predictions"]:
            if s["group"] != group["key"]:
                continue
            ms = ", ".join(s["model"]) if isinstance(s["model"], list) else s["model"]
            cs = ", ".join(c.replace("__external", "") for c in s["cond"]) if isinstance(s["cond"], list) \
                else s["cond"].replace("__external", "")
            test = describe(dict(s, rhs=(dict(s["rhs"], model=s["rhs"].get("model", "same"), cond=s["rhs"].get("cond", "same"),
                                              metric=s["rhs"].get("metric", s["metric"]), gen=s["rhs"].get("gen", s.get("gen", "last")))
                                         if isinstance(s.get("rhs"), dict) else None)))
            md.append(f"| {s['id']} | {s['claim']} | {ms} | {cs} | `{test}` at gen {s.get('gen', 'last')} |")
        md.append("")
    (ROOT / "PREDICTIONS.md").write_text("\n".join(md))
    print(f"wrote PREDICTIONS.md ({len(spec['predictions'])} lines, {n_atomic} scored predictions)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--markdown", action="store_true")
    ap.add_argument("--runs", default="", help="alias=run,alias=run to override the mapping")
    ap.add_argument("--out", default="results/predictions_scored.md")
    a = ap.parse_args()
    spec = json.loads(SPEC.read_text())
    if a.markdown:
        write_markdown(spec)
        return
    mapping = dict(spec["runs"])
    for kv in filter(None, a.runs.split(",")):
        k, v = kv.split("=")
        mapping[k] = v
    runs = Runs(mapping)
    res = []
    for p in expand(spec["predictions"]):
        verdict, lhs, rhs = score(p, runs)
        res.append((p, verdict, lhs, rhs))
    counts = {v: sum(1 for _, x, _, _ in res if x == v) for v in ("held", "refuted", "no data")}
    md = ["# Predictions scored", "",
          f"Runs: " + ", ".join(f"`{k}` = `{v}`" for k, v in mapping.items()), "",
          f"**{counts['held']} held, {counts['refuted']} refuted, {counts['no data']} without data** "
          f"(of {len(res)} scored predictions).", "",
          "| id | claim | measured | compared with | verdict |", "|---|---|---|---|---|"]
    for p, v, lhs, rhs in res:
        md.append(f"| {p['pid']} | {p['claim']} | {fmt(lhs)} | {describe(p)} ({fmt(rhs)}) | {v} |")
    out = ROOT / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(md) + "\n")
    print("\n".join(md[:5]))
    print(f"full table: {out}")


if __name__ == "__main__":
    main()
