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
