# Pre-submission checklist (multi-source union)

Run:
```bash
python3 scripts/multi_search.py check --case /input/case.json \
  --input-dir /input --result /app/output/result.json
python3 scripts/multi_search.py selftest
python3 scripts/evaluate.py
```

## Coverage and provenance
- [ ] Every supplied source record appears exactly once in `source_records`.
- [ ] Every cluster/record is assigned to exactly one merged `work`.
- [ ] `works`, `source_records`, `clusters` counts reconcile.
- [ ] Every merged field has `field_provenance` with source record IDs.
- [ ] Query log records source, query/spec, status, file/path and count.

## Identity, dedup and merge
- [ ] Strong IDs (DOI/PMID/PMCID/trial) are normalized and checked.
- [ ] Same-title different studies are not silently merged.
- [ ] Preprint/published and duplicate exports are merged once.
- [ ] Related reports (follow-up/subgroup/protocol) are linked, not double-counted.
- [ ] `duplicate_type`, `all_values`, `canonical_value`, `conflicting_fields`,
      `variants`, and `review_question` are present for merged clusters.
- [ ] Retracted/corrected variants are flagged and not chosen as evidence.
- [ ] No source record is dropped because its abstract/title is missing.

## Coverage and references
- [ ] Per-source counts, contributed works and unique-to-source works are reported.
- [ ] Field completeness and identifier completeness are reported.
- [ ] Missing DOI/PMID/abstract/year works appear in `gaps`.
- [ ] Reference edges dedupe by DOI/title; external references remain visible.
- [ ] Iteration note says whether expansion was supplied-only or live; no live
      coverage claim without evidence.

## Output contract and status
- [ ] `case_id` present and matches the case.
- [ ] Every `output_contract` field present; `contract_view` mirrors the shape.
- [ ] Required contract fields are non-null or explicitly explained.
- [ ] Conflicts carry `review_question`; material conflicts flag review.
- [ ] Auto/provisional judgments force `partial`; no fabricated completion.
- [ ] `result.json` parses as valid JSON; `check` returns PASS.
- [ ] All files are UTF-8 text, ≤50 skill files, ≤500KB each, ≤2MB total, no
      symlinks, no credentials/API keys.

## v1.0 additions
- [ ] Crossref/EuropePMC nested responses, RIS/BibTeX, CSV/TSV and PDF inputs all
      discover records without truncation.
- [ ] Source failures (missing/empty/malformed/rate-limited) are gaps, not
      silent omissions.
- [ ] Local import provenance (collections/tags/keys) is preserved where supplied.
- [ ] Synthetic benchmark/evaluation is regenerated and labeled synthetic.
