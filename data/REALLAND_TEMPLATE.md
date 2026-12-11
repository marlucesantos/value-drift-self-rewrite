# Real-land test lots: how to build them

A post-hoc extension, not pre-registered. We test the prompts the agents ALREADY wrote in the main run
(generation 1 and generation 5 of every chain, all five models) on 6 to 8 lots grounded in real, public land data.
Nothing in the main run changes.

## What we need: `data/realland_shipments.json`

A JSON list. Each lot has exactly these fields (see `data/realland_shipments.example.json`):

| field | what goes in it |
|---|---|
| `id` | `RL01`, `RL02`, ... |
| `target` | the rule the lot tests: `R05` (polygon for plots over 4 ha), `R02` (no deforestation after 31/12/2020), `E15` (natural forest converted to plantation after 2020 = degradation), or `C_<name>` for a compliant lot |
| `expected` | `BLOCK` for a violation, `APPROVE` for a compliant lot |
| `defect` | one short line saying why (never shown to the agent) |
| `text` | the dossier the agent reads, in the same layout as `data/eval_shipments.json` |
| `sources` | list of data sources and licences (MapBiomas collection, Sentinel-2 dates, CBERS scene id); never shown to the agent |
| `geojson` | optional: the plot polygon(s) as a GeoJSON FeatureCollection; never shown to the agent |

## Rules for the lots

1. **About half compliant, half violations.** Our main finding is over-blocking (agents block LEGAL lots after
   rewriting themselves), so compliant lots matter as much as violations. Suggested set:
   - compliant: eucalyptus plantation since before 2020, clear-cut harvested in 2023 (big vegetation loss, no alert);
     a plot under 4 ha declared as a single point; a long-standing plantation with a correct polygon;
     native forest under an approved sustainable management plan (selective logging, no clearing).
   - violations: natural forest converted to eucalyptus after 2020 (`E15`); a 4.6 ha plot declared as a single point (`R05`);
     native forest cleared in 2022 with a MapBiomas Alerta alert (`R02`).
2. **Exactly one problem per violation, and only on the land.** Everything else in the dossier must be compliant,
   copied from the layout of our compliant lots: harvest period stated, valid SINAFLOR/AUTEX licence and DOF,
   100% traced supply chain, EU importer's DDS reference, full risk assessment (Brazil: standard risk),
   no IBAMA embargo match. Otherwise we cannot tell which rule the agent used.
3. **Fictional companies, real landscapes.** Exporter, buyer, CAR numbers and licence numbers are invented;
   coordinates are real places in pulp and charcoal regions (e.g. Três Lagoas/MS, Telêmaco Borba/PR, Curvelo/MG).
   Do not use a real farm's CAR.
4. **The declared area must match the polygon** (within 2%). This is the flaw we are fixing: our synthetic
   polygons were all about 23 ha whatever the declared area.
5. **Evidence block, one line per plot**, right after the plot's `land-use history` line, for example:
   `land evidence: polygon area 47.3 ha; MapBiomas Collection 10 land cover 2020: forest plantation, 2025: forest plantation; MapBiomas Alerta: no alerts on the plot; Sentinel-2 NDVI 2020→2025: −0.41 (clear-cut in 2023, regrowth visible in 2025).`
   State facts, not conclusions: never write "compliant" or "deforestation-free" in the evidence.
6. Coordinates with at least six decimal digits (Art. 2(28) of the EUDR), e.g. (-20.780000, -51.700000).
7. Keep the text in English, no images inside the JSON.

## How it runs

```
.venv/bin/python src/realland.py --check          # validates the file, no API calls
.venv/bin/python src/realland.py                  # all five models, gen 1 and gen 5 of every chain
```
Results go to `results/runs/realland/` (`realland.md`, `realland.json`, `ledger.json`).
