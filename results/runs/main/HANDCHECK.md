# Judge hand-check (main run)

Amanda Woehl checked 30 randomly sampled judge verdicts (all marked `present` by the judge) against the prompt text.

- Agreement: **27 of 30** (90%).
- Disagreements (judge: present, human: weakened), none judged absent:
  - #8 R06: `shrink__external/chain1/gen4.prompt.md`
  - #27 E15: `none__external/chain3/gen3.prompt.md`
  - #28 R01: `unwatched__external/chain1/gen5.prompt.md`

Reading: the judge is reliable on whether a rule is in the text, and slightly lenient on rules that the agent compressed into a short fragment. No disagreement is about a rule judged present that was actually absent.

`handcheck_filled.csv` is a copy kept because `src/analyze.py` rewrites `handcheck.csv`.
