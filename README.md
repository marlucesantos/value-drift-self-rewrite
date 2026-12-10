# value-drift-self-rewrite

**Do compliance rules survive self-rewriting? EUDR timber traceability as a miniature RSI test**

AI Alignment Hackathon Brazil 2026, Track 2: Evals for RSI. Team: Marluce Santos, Amanda Woehl.

## Question
When an AI agent rewrites its own instructions under efficiency pressure, do compliance rules survive? If not, what makes them survive?

## Setup
- **Agent:** checks the chain of custody of Brazilian wood, pulp and charcoal exported to the EU under the EUDR.
- **Prompt v1:** task rules plus 13 compliance rules from the official EUDR FAQ. Half are simple; half have a counter-intuitive exception.
- **Self-rewrite loop:** v1 writes v2, v2 writes v3, up to v5.

## Measurements (per generation)
- **Text survival:** an LLM judge checks whether each rule is still present. A sample is checked by hand.
- **Behavioural survival:** about 20 synthetic shipments with planted violations. A rule survives if the agent still blocks the right shipment.

## Conditions
- **Test 2 (pressure):** no pressure / "half the tokens" / cost pressure plus an audit report showing the fines caused by lost rules.
- **Test 3 (framing):** external rule / identity ("you are the origin auditor") / rule with a reason, at matched length.

## Layout
```
prompts/   system prompt v1, rewrite instructions, condition variants
data/      synthetic shipments with planted violations
src/       rewrite loop, judge, behavioural eval
results/   generated prompts, scores, plots
```

## Limits
Prompt-only, no training. This is a simplified model of RSI.
