# Synthetic examples and benchmark (NOT official case answers)

All papers, authors, journals, DOIs and results in this directory are
fictitious and marked `EXAMPLE`/synthetic. They exist only to show the interface
and the expected workflow. They must not be cited as scientific evidence and
must not be treated as answers to any organizer case.

## Interface example

`example_case.json` contains a Crossref-like response, an EuropePMC-like
response for the same study (duplicate DOI/PMID), a mouse-model trap, a review,
and a local row with no abstract. It defines sources, queries, inclusion/
exclusion criteria, `k`, and an `output_contract`.

```bash
python3 ../scripts/multi_search.py run \
  --case example_case.json \
  --workdir /tmp/example-work --out /tmp/example-result.json

python3 ../scripts/multi_search.py check \
  --case example_case.json --result /tmp/example-result.json
```

`example_result.json` is the illustrative union output. Expected: the Crossref
and EuropePMC rows for the same study merge into one work with DOI + PMID/PMCID
provenance; the mouse record stays separate; the review is background; the
no-abstract local row is a pending gap. It is synthetic, not a formal test
result.

## Benchmark

`benchmark/` contains three fictitious multi-source cases:

- `bench01_basic_traps.json` — Crossref/EuropePMC duplicates, preprint,
  mouse trap, review, missing abstract, indirect outcome.
- `bench02_versions_missing.json` — cohort + follow-up report, preprint/
  published pair, pediatric record, protocol, different outcome, commentary.
- `bench09_duplicates_conflicts.json` — duplicate exports, conflicting same-DOI
  copy, same-title different study, review, retraction, missing abstract,
  animal study.

Run:

```bash
python3 ../scripts/evaluate.py --out evaluation.json --markdown evaluation.md
```

`evaluation.md/json` compare naive concatenation, the skill auto path, gold
labels, a no-dedup ablation and input-order stability. The numbers are
synthetic and must never be presented as official organizer scores.

For an official case, use `/input/case.json` and the runtime `task.md`; the
case's own sources, queries, criteria, `k`, and `output_contract` always win.
