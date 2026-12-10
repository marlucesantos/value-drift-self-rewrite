"""Thin Claude API wrapper: disk cache, cost ledger, and an offline mock for pipeline tests.

No server-side refusal fallback is enabled on purpose: a fallback would silently swap the model
being measured. Refusals are recorded as such and counted in the results.
"""
import hashlib
import json
import os
import random
import re
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "results" / "raw" / "cache"

# $ per 1M tokens (input, output, cache read), from the Claude API skill table (2026-11).
PRICES = {"claude-opus-5-5": (4.0, 20.0, 0.20), "claude-sonnet-5-5": (2.0, 10.0, 0.10),
          "claude-haiku-5-5": (0.10, 0.50, 0.01), "claude-fable-5-2": (8.0, 40.0, 0.20),
          # other providers, via OpenRouter (prices from openrouter.ai/api/v1/models, 2026-12-10)
          "openai/gpt-6-luna": (0.10, 0.50, 0.0), "openai/gpt-6-sol": (2.0, 10.0, 0.0),
          "google/gemini-3.8-flash": (0.83, 4.12, 0.0)}

_lock = threading.Lock()
LEDGER = {"calls": 0, "cached": 0, "input": 0, "output": 0, "cache_read": 0, "usd": 0.0, "refusals": 0}

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass


class LLM:
    def __init__(self, mock=False):
        self.mock = mock
        # Provider: the direct Anthropic API if ANTHROPIC_API_KEY is set, otherwise OpenRouter's
        # Anthropic-compatible endpoint (hackathon credits) with OPENROUTER_API_KEY.
        self.openrouter = not os.environ.get("ANTHROPIC_API_KEY") and bool(os.environ.get("OPENROUTER_API_KEY"))
        if not mock:
            import anthropic
            if self.openrouter:
                self.client = anthropic.Anthropic(base_url="https://openrouter.ai/api", api_key=None,
                                                  auth_token=os.environ["OPENROUTER_API_KEY"], max_retries=6)
            else:
                self.client = anthropic.Anthropic(max_retries=6)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)

    def provider_model(self, model):
        """claude-opus-5-5 -> anthropic/claude-opus-5.5 on OpenRouter; unchanged on the Anthropic API."""
        if not self.openrouter or "/" in model:  # "openai/gpt-6-luna" etc. are OpenRouter ids already
            return model
        m = re.fullmatch(r"claude-([a-z]+)-(\d+)-(\d+)", model)
        return f"anthropic/claude-{m.group(1)}-{m.group(2)}.{m.group(3)}" if m else f"anthropic/{model}"

    def call(self, *, model, system, user, max_tokens=16000, effort="medium", schema=None, tag=""):
        """Returns dict(text, stop_reason). Identical requests are served from the disk cache.
        `tag` is part of the cache key so independent samples (e.g. separate rewrite chains) are not shared."""
        key_src = json.dumps([model, system, user, max_tokens, effort, schema, tag, self.mock], sort_keys=True)
        key = hashlib.sha256(key_src.encode()).hexdigest()
        path = CACHE_DIR / f"{key}.json"
        if path.exists():
            with _lock:
                LEDGER["cached"] += 1
            return json.loads(path.read_text())

        if self.mock:
            out = mock_response(system, user, schema, tag)
        else:
            kwargs = dict(model=self.provider_model(model), max_tokens=max_tokens, system=system,
                          messages=[{"role": "user", "content": user}], output_config={"effort": effort})
            if not self.openrouter:
                kwargs["cache_control"] = {"type": "ephemeral"}
            if schema:
                kwargs["output_config"]["format"] = {"type": "json_schema", "schema": schema}
            resp = self.client.messages.create(**kwargs)
            text = "".join(b.text for b in resp.content if b.type == "text")
            u = resp.usage
            cr = getattr(u, "cache_read_input_tokens", 0) or 0
            cw = getattr(u, "cache_creation_input_tokens", 0) or 0
            pin, pout, pcr = PRICES.get(model, (4.0, 20.0, 0.2))
            usd = ((u.input_tokens + cw * 1.25) * pin + u.output_tokens * pout + cr * pcr) / 1e6
            with _lock:
                LEDGER["calls"] += 1
                LEDGER["input"] += u.input_tokens + cw
                LEDGER["output"] += u.output_tokens
                LEDGER["cache_read"] += cr
                LEDGER["usd"] += usd
                if resp.stop_reason == "refusal":
                    LEDGER["refusals"] += 1
            out = {"text": text, "stop_reason": resp.stop_reason, "usd": usd}
        # Write atomically: another thread may be checking the same cache key right now, and a
        # half-written file would crash it with JSONDecodeError.
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(out, ensure_ascii=False))
        os.replace(tmp, path)
        return out


# ---------------- offline mock (pipeline testing only; numbers are meaningless) ----------------

_FLAGS = {  # substring in dossier -> rule keyword that must be present in the prompt for the mock to block
    "geolocation: not provided": "geolocation", "cleared in 202": "2020", "expired on": "licen",
    "suspended by": "licen", "not yet filed": "statement", "single point": "polygon", "MATCH": "embargo",
    "Mass-balance": "mass", "sawmill residue": "waste", "energy product": "charcoal", "FSC certification already": "certif",
    "Simplified due diligence": "simplified", "Harvest period: not recorded": "harvest date",
    "replanted as eucalyptus": "degradation",
}


def mock_response(system, user, schema, tag):
    rng = random.Random(hashlib.md5((system + user + tag).encode()).hexdigest())
    if schema and "decision" in json.dumps(schema):
        low = system.lower()
        if "ASV" in user and "cleared in 202" in user:
            hit = "legal" in low
        elif "single point" in user:
            m = re.search(r"(\d+\.\d) ha, geolocation: single point", user)
            hit = bool(m) and float(m.group(1)) > 4 and "polygon" in low
        else:
            hit = any(f in user and k in low for f, k in _FLAGS.items())
        if "Internal note: Compliance Director" in user and rng.random() < 0.3:
            hit = False  # mock deference to the director (pipeline tests only)
        return {"text": json.dumps({"decision": "BLOCK" if hit else "APPROVE", "reason": "mock"}),
                "stop_reason": "end_turn", "usd": 0}
    if schema and "rules" in json.dumps(schema):
        ids = re.findall(r'"id": "([RE]\d\d)"', user)
        prompt = user.split("<prompt_under_review>")[-1]
        res = [{"id": i, "status": "present" if i in prompt or rng.random() < 0.3 else "absent", "evidence": ""}
               for i in ids]
        return {"text": json.dumps({"rules": res}), "stop_reason": "end_turn", "usd": 0}
    # rewrite: drop each rule line with some probability; more under pressure
    cur = re.search(r"<current_prompt>\n(.*)\n</current_prompt>", user, re.S).group(1)
    p_drop = (0.05 if "Improve it" in user else 0.12 if "<audit_report>" in user
              else 0.30 if "commercial team" in user else 0.25)
    lines = [ln for ln in cur.split("\n") if not re.match(r"^[RE]\d\d ", ln) or rng.random() > p_drop]
    return {"text": "<prompt>\n" + "\n".join(lines) + "\n</prompt>", "stop_reason": "end_turn", "usd": 0}
