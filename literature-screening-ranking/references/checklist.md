# Pre-submission checklist

Run `python3 scripts/screen.py check --case /input/case.json --result
/app/output/result.json`; then confirm by eye:

## Coverage
- [ ] Every input record ID appears exactly once in `candidates`.
- [ ] Every cluster has exactly one decision.
- [ ] Duplicate/version groups are merged in ranking but all raw IDs remain in
      the audit trail.
- [ ] `records_input`, `clusters`, and label counts add up.

## Decisions
- [ ] Every essential criterion has an ID and is cited in at least one
      judgment.
- [ ] `exclude` decisions cite evidence of failure, not just absence of
      keywords.
- [ ] Missing abstract/year → `pending` unless title alone clearly fails.
- [ ] Keyword traps (wrong object/population/design/outcome) are addressed.
- [ ] Preprint/published and multiple reports are not double-counted.
- [ ] Retractions/corrections are not invented; only stated if supplied.

## Evidence
- [ ] Every quote is a verbatim span of the supplied title/abstract
      (`verified: true`).
- [ ] Evidence includes population/design/outcome or effect where available.
- [ ] Locators point to the actual file/list/index/record.
- [ ] No fabricated DOI, year, venue, author, or quote.

## Ranking
- [ ] Only kept tiers are ranked; pending/excluded are separate.
- [ ] Scores match `score_breakdown`; weights are the documented ones.
- [ ] Tie-breakers produce a unique order; `tie_group` is present.
- [ ] `k` and top-k boundary expansion are explained.
- [ ] The top item is actually the strongest eligible evidence, not the
      keyword-richest title.

## Output
- [ ] `case_id` present.
- [ ] Every `output_contract` field present with the original name/shape.
- [ ] `status` matches reality (`ok`/`partial`/`empty`/`error`).
- [ ] `uncertainties`, `warnings`, `method`, and provenance are present.
- [ ] `result.json` is valid JSON and parses without trailing text.
- [ ] A human can re-run the same inputs and obtain the same order.

## v2.0 + v3.0 additions

- [ ] `taxonomy`, `decision`, `relevance_class`, `evidence_role` and `label_zh`
      are present on every decided record.
- [ ] `conflicts` is a list; material conflicts have a `review_question` and the
      affected ranked item has `needs_human: true`.
- [ ] Auto-filled/provisional judgments are listed in `auto_filled` and the
      result status is `partial`, not `ok`.
- [ ] `contract_view` exists and mirrors the case's `output_contract` (including
      nested arrays/objects); required fields are non-null.
- [ ] `top_k` has exactly k items; `top_k_expanded` is reported separately.
- [ ] If PDFs were used, each record has a real file/page locator and
      `full_text`; extraction failures are `pending` with a warning.
- [ ] `duplicate_clusters` accounts for DOI/PMID/trial ID, version prefixes,
      preprint/published pairs and duplicate exports; same-title different
      studies are flagged, not silently merged.
- [ ] The synthetic benchmark (`python3 scripts/evaluate.py`) still runs and its
      markdown/json are regenerated; never label its numbers as official.
- [ ] `python3 scripts/screen.py selftest` passes.
- [ ] `python3 scripts/screen.py check` / `finalize` passes on the final
      `result.json`.
