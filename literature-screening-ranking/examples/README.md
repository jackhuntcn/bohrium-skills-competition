# Synthetic interface example (NOT an official case answer)

All papers, authors, journals, DOIs, and results in this directory are
fictitious and marked `EXAMPLE`/synthetic. They exist only to show the interface
and the expected workflow. They must not be cited as scientific evidence and
must not be treated as an answer to any organizer case.

## Files

- `example_case.json` — 7 synthetic records covering:
  - a published randomized trial (core);
  - its preprint and a duplicate second export (same study, merged);
  - a title keyword trap in a mouse model (excluded);
  - a systematic review (background, not a primary RCT);
  - a missing-abstract record (pending);
  - an indirect record measuring a different outcome (partial).
  It also defines inclusion/exclusion criteria, `k`, and an `output_contract`.
- `example_judgments.json` — one filled judgment per cluster, with verbatim
  evidence quotes.
- `example_result.json` — the illustrative output produced by the assembler.
  It is marked as a synthetic example through the case ID `EXAMPLE-synthetic-001`
  and the judgments' `global_notes`; it is not a formal test result.

## Run it

```bash
python3 ../scripts/screen.py prepare \
  --case example_case.json --workdir /tmp/example-work

python3 ../scripts/screen.py assemble \
  --case example_case.json \
  --worklist /tmp/example-work/worklist.json \
  --judgments example_judgments.json \
  --out /tmp/example-work/result.json

python3 ../scripts/screen.py check \
  --case example_case.json --result /tmp/example-work/result.json
```

Expected: 7 records -> 5 clusters; `C001` (published RCT merged with preprint
and duplicate export) ranks first with label `core`; the mouse-model record is
excluded; the missing-abstract record is pending in the review queue; the
assembler emits `results` and `evidence` because the case's `output_contract`
requires them; `check` prints `PASS`.

For an official case, use `/input/case.json` and the runtime `task.md` instead;
the case's own criteria, `k`, and `output_contract` always win.
