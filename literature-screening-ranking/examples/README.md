# Synthetic examples and benchmark (NOT official case answers)

All papers, authors, journals, DOIs and results in this directory are
fictitious and marked `EXAMPLE`/synthetic. They exist only to show the interface
and the expected workflow. They must not be cited as scientific evidence and
must not be treated as answers to any organizer case.

## Interface example

- `example_case.json` — 7 synthetic records covering a published randomized
  trial (core), its preprint and duplicate export (merged), a mouse keyword trap
  (excluded), a systematic review (background), a missing-abstract record
  (pending), and an indirect record measuring a different outcome (partial).
  It defines inclusion/exclusion criteria, `k`, and an `output_contract`.
- `example_judgments.json` — one filled judgment per cluster with verbatim
  evidence.
- `example_result.json` — illustrative output from the assembler, including
  taxonomy fields, conflicts and `contract_view`. It is not a formal test
  result.

Run it:

```bash
python3 ../scripts/screen.py run \
  --case example_case.json \
  --workdir /tmp/example-work --out /tmp/example-result.json

python3 ../scripts/screen.py check \
  --case example_case.json --result /tmp/example-result.json
```

Expected: 7 records -> 5 clusters; `C001` (published RCT merged with preprint
and duplicate export) ranks first as `core`; the mouse-model record is excluded;
the missing-abstract record is pending in the review queue; the auto fallback
produces a complete but `partial` result if no judgments are supplied; `check`
prints `PASS`.

## Synthetic benchmark

`benchmark/` contains three fictitious cases:

- `bench01_basic_traps.json` — title keyword traps, preprint + duplicate export,
  missing abstract, review background, indirect outcome.
- `bench02_versions_missing.json` — preprint/published pair, follow-up report,
  missing abstract/year, pediatric record, protocol, commentary.
- `bench09_duplicates_conflicts.json` — duplicate exports, conflicting copies,
  same-title different study, review, retraction, animal study, missing
  abstract, off-topic record.

`evaluation.md` / `evaluation.json` are produced by:

```bash
python3 ../scripts/evaluate.py --out evaluation.json --markdown evaluation.md
```

They compare a naive title-keyword baseline, the auto fallback, gold-label
ranking, a no-deduplication ablation and weight profiles. The numbers are
synthetic and must never be presented as official organizer scores.

For an official case, use `/input/case.json` and the runtime `task.md`; the
case's own criteria, `k`, and `output_contract` always win.
