# Screening and ranking rubric (expanded)

This reference is the decision manual behind `SKILL.md` section 4. It is written
so a second reviewer can reproduce every label and rank from the supplied
record plus the recorded evidence.

## 1. Scope extraction

Record, verbatim where possible:
- research question / objective / query;
- object or population (species, disease, age group, setting);
- intervention/exposure and comparator;
- outcomes that count as direct evidence;
- eligible study designs and publication types;
- time window, geography, language;
- explicit inclusion criteria, explicit exclusion criteria;
- required `k`, label vocabulary, and output contract.

Give every criterion a stable ID and a type (`inclusion`, `exclusion`, `scope`).
Mark essential vs desirable. When the case is silent, explicit inclusion and
exclusion criteria are essential; generic context is desirable. If two criteria
conflict, record the conflict and use `pending` for records whose decision
depends on it.

## 2. Identity before relevance

A label is attached to a study cluster, not to a raw export row. Before judging:
1. normalize DOI (strip `https://doi.org/`, `doi:`; case-insensitive);
2. normalize title (Unicode NFKC, casefold, punctuation to spaces, collapse);
3. cluster exact DOI, identical title plus author/year corroboration, or
   near-identical title (Jaccard ≥ 0.92 / ratio ≥ 0.92) with abstract or author
   support;
4. identify preprints and published versions; keep both IDs, prefer the
   published version as canonical;
5. distinguish true duplicates from related reports of the same study. If the
   relationship is plausible but not certain, keep records separate and add a
   `related_report` note to the review queue.

Never drop a raw record from the audit trail. `result.json.candidates` must
account for every original record ID.

## 3. Label definitions and boundary cases

### core
Meets every essential criterion, uses the requested/strongest eligible design,
and the abstract contains direct evidence about the outcome. A title keyword is
not sufficient. A survey of the right population without the outcome is not
core.

### direct
Meets every essential criterion and is directly relevant, but evidence is less
direct (e.g. secondary outcome, subgroup, acceptable but not preferred design).
Still included in the main ranking.

### partial
Meets some essential criteria; useful for context, mechanisms, methods, or
adjacent populations/outcomes. Examples: same intervention but different
outcome; same population but a different exposure; a narrative review of the
right topic when only primary studies count as evidence.

### background
General background, methods reference, or a review that is not eligible as
direct evidence but helps interpretation. Rank below partial.

### pending
Identity or eligibility cannot be determined from supplied data:
- abstract missing and title does not settle eligibility;
- year/venue missing and a time/publication constraint is essential;
- two essential criteria conflict or metadata copies disagree materially;
- the record is a correction/erratum/comment whose relationship to the primary
  study is unclear.

`pending` is not a soft `exclude`. It is an explicit request for human review
with a precise question.

### exclude
Clearly fails an essential inclusion criterion or matches an explicit
exclusion. The evidence must show the failure (population/object mismatch,
wrong design, outside time window, retracted, not a research paper). Do not
exclude solely because the abstract is missing.

## 4. Keyword-trap checklist

For every record that looks relevant from the title, check:
- Does the abstract study the same object/population, or only reuse the term?
- Is the design eligible (RCT/cohort/case-control/systematic review as
  required), or is it a protocol, comment, editorial, or animal study?
- Is the outcome the one the question asks about, or a surrogate/other outcome?
- Is the time window/geography/language satisfied?
- Is this the same study as another record (preprint, conference version,
  secondary analysis, duplicate export)?
- Does the abstract contradict the title or claim a different result?

Record the check outcome in `rationale`; if a trap is detected, cite the
snippet that shows the mismatch.

## 5. Evidence and confidence

Evidence items must be verbatim spans from the supplied title or abstract,
stored as `{"field": "title"|"abstract", "quote": "...", "record_id": "...",
"locator": "..."}`. Prefer spans with the population, design, outcome, or
effect. The assembler verifies each quote and replaces near-matches with the
actual sentence; unverifiable quotes are dropped and logged.

Confidence guidance:
- 0.85–1.0: explicit eligibility plus direct evidence;
- 0.6–0.84: explicit eligibility, indirect evidence, or minor metadata gaps;
- 0.4–0.59: one essential criterion inferred, or conflicting copies;
- < 0.4: decision depends on missing information → `pending` or
  `needs_human: true`.

Confidence is not a relevance score. A high-confidence exclusion stays excluded;
a low-confidence inclusion goes to review.

## 6. Conflicts and duplicates

- Conflicting labels across duplicate copies: prefer the canonical published
  record, record both labels, keep the more conservative decision, and flag
  review if the conflict affects eligibility.
- Preprint vs published: one study, one decision; use the published metadata
  and note the preprint ID. If the published version changed the outcome or
  population, flag the conflict.
- Multiple reports: merge only when identity is clear; otherwise link and mark
  `related_report`, and avoid double-counting in summary counts (report both
  raw record count and cluster count).
- Errata/retractions: if detectable from supplied metadata, exclude or pending
  with explicit evidence and a review note. Never assume a retraction that is
  not in the input.
- Synthetic fixtures (e.g. duplicate exports or conflicting opinions inserted
  for testing): process them as input, label the fixture provenance, and do not
  infer expected answers from the fixture labels.

## 7. Ranking rationale

The score is an ordering device, not a probability. Every component is visible
in `score_breakdown`. The tier dominates; criteria and evidence refine within a
tier. Recency never outranks relevance. A paper outside the time window gets 0
recency points but is only excluded if the window is an explicit exclusion
criterion.

Tie-breakers exist so re-running on the same input yields the same order:
tier, essential criteria count, evidence specificity, design fit, year, version
status, metadata completeness, stable ID. Report `tie_group` for equal scores
and explain any top-k boundary expansion.

## 8. Review queue

The review queue should let a human act in one pass. Each item states:
- the unresolved question (eligibility, identity, or metadata);
- the evidence gathered so far;
- the minimal missing item(s) needed to decide;
- the current provisional label and confidence.

Do not put clearly excluded records in the review queue, and do not hide
low-confidence inclusions there without also keeping them in the ranking with
`needs_human: true`.

## 9. Task vocabulary mapping

Every layered label also carries the task's three vocabulary axes, configured in
`config/taxonomy.json`:

| Label | decision | relevance_class | evidence_role |
|---|---|---|---|
| core | keep | direct | core_evidence |
| direct | keep | direct | core_evidence |
| partial | keep | indirect | method_reference |
| background | keep | indirect | background |
| pending | review | unclear | none |
| exclude | exclude | irrelevant | none |

This lets a whiteboard or downstream checker consume whichever vocabulary it
uses without losing the layered decision. `label_zh` is also emitted for Chinese
review.

## 10. Automatic fallback and conflicts

The executing Agent should make the semantic judgments. If it runs out of
budget, `auto_judge.py` provides a **conservative, provisional** fallback:
- inclusion criteria require a distinctive anchor term in the abstract/full
  text, not a generic word such as "intervention" and not title alone;
- exclusion criteria use explicit trap patterns (animal/child, review/protocol/
  comment, retraction, year window) rather than raw keyword overlap;
- missing text becomes `pending`; clear violations become `exclude`;
- evidence is selected verbatim from the supplied text;
- every auto judgment is marked `provisional`/`auto_generated`, listed in
  `auto_filled`, and forces `status: partial`.

Automatic conflict checks cover:
- metadata disagreements inside a cluster (year/venue/author/abstract/DOI);
- preprint vs published content changes;
- labels that contradict essential criteria (core/direct with a violated
  essential criterion; exclude when every essential inclusion matched and no
  exclusion fired);
- the same normalized title in separate clusters;
- retractions, missing abstracts/years, unresolved essential criteria.

Each conflict has a `review_question`. Ranked items with a material conflict
remain ranked but are flagged `needs_human: true` and added to the review queue.
A `background` record that fails a primary-evidence exclusion may be retained as
background context; a `core/direct` record that fails an essential criterion is
downgraded to `pending`.

## 11. Synthetic evaluation protocol

`scripts/evaluate.py` uses three explicitly synthetic cases under
`examples/benchmark/`. It compares:
1. a naive title-keyword baseline (title only, duplicates counted separately);
2. the skill with auto-filled judgments;
3. the skill with gold labels (isolates ranking from labeling);
4. a no-deduplication ablation;
5. balanced/evidence-first/conservative weight profiles.

Metrics: precision@k, unique-study precision@k, recall@k, key-paper rank,
duplicate extras in top-k, label accuracy, review-queue size and coverage.
These numbers are synthetic and must never be presented as official organizer
scores. The official comparison is generated by the platform from the fixed
cases and the base/skill Agent runs.

## 12. v3 per-criterion evidence, hard eligibility and ranking refinement

For every `matched_criteria` ID on a `core` or `direct` record, attach at least
one verified verbatim evidence item supporting that specific condition. Use:

```json
{
  "field": "abstract",
  "quote": "exact span from the paper",
  "criterion_id": "I1",
  "supports": ["I1"],
  "record_id": "paper-id"
}
```

- `criterion_evidence` lists, per condition, `supported` and the evidence items.
- `unsupported_criteria` lists matched conditions that have no verified support.
- Unsupported essential inclusion blocks `core`/`direct`; a `core`/`direct`
  record with unknown/violated essential conditions, or with a contradiction, is
  downgraded. Explicit exclusion vs. matching inclusion is preserved as a
  conflict and review question, not silently dropped.
- **Hard eligibility**: separate `eligible_for_ranking` from ranking score.
  `pending` and `exclude` are not sorted as low relevant papers.
- **Multi-dimensional relevance vector** (add bounded adjustment, not title
  match): `population_match`, `object_match`, `intervention_match`,
  `primary_outcome_match`, `design_match`, `time_match`, `evidence_directness`,
  `sample_size`, `conflict_free`, `version_status`, `confidence`. Distinguish
  primary vs secondary outcomes and relevant vs. incidental keyword hits.
- **Key-paper boost**: all essential inclusion matched; no essential
  violated/unknown; verified evidence; direct evidence/effect; design match;
  time not outside; published/formal version if available; conflicts triaged.
- **Ranking calibration**: nDCG@k, MRR, precision@k, recall@k, key-paper rank,
  label accuracy, unique-study@k, pending/review size, efficiency; compare
  title-keyword baseline; no claiming synthetic checks equal official results.
- **Stability**: repeat with shuffled candidate order, noise records, subsets;
  report Kendall tau / Spearman, top-k Jaccard, key-paper rank variance.
- **Tie handling**: score tie → evidence/design/year/version/completeness →
  stable ID; report `tie_group`; `top_k_expanded` separate.

## 13. Conflict-preserving clustering

When merging a duplicate cluster, do not choose one metadata value silently.
Emit `all_values`, `canonical_value`, `conflicting_fields`, `variants`,
`review_question`. Separate:
- exact duplicate / duplicate export;
- preprint + published (including title rewording when corroborated);
- corrected / erratum / retracted;
- conference + journal;
- follow-up / subgroup / secondary report (related, not independent evidence);
- protocol + results;
- same title different study;
- same cohort multiple reports;
- conflicting copies.

`search09` checks: duplicate exports must not occupy multiple top-k slots;
conflicting opinions must remain visible; no fabricated resolution; canonical
record selection must not erase a material field conflict.

## 14. Snapshot recall audit

If any lexical query/filter is added, it must not hard-drop records before
semantic judgment. Emit `query_trace`: query variants, PICO/criterion queries,
matching channels (title/abstract/full_text/metadata). Emit `recall_audit` per
cluster: lexical hits, BM25 title/abstract/full-text, phrase/channel match,
keyword-trap warnings, `keyword_match_but_rejected`,
`missed_by_keyword_but_retained`, `no_hard_prefilter`. BM25 is a recall hint,
not a substitute for relevance judgment; no claim of external database recall.
