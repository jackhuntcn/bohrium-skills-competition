# Multi-source union rubric

## 1. Source inventory first

Record every source the case requests or supplies: Crossref, EuropePMC,
PubMed, publisher pages/PDFs, Scopus/WoS exports, local imports (Zotero-like
collections/tags). For each source keep `query`, syntax adaptation, budget/
limit handling, pagination, status, returned count, and failure reason. A
source that was planned but not read is a gap, not coverage.

## 2. Field normalization

Use `config/fields.json`. Preserve the distinction between:
- `missing` (absent in the supplied record),
- `unknown` (cannot be determined from supplied material),
- not applicable.

Do not invent a DOI, year, abstract, author expansion, journal expansion, or
PMID. Crossref abstracts are often JATS XML: strip markup but keep the text.
EuropePMC `authorString` is comma-separated `Lastname Initials`; Crossref
authors are structured. Keep both forms in variants when they differ.

## 3. Identity resolution

Strong IDs first (DOI, PMID/PMCID, trial ID), then title/author/year/venue/
abstract corroboration, then version relationships.

- Exact normalized title alone is insufficient when authors/years differ and a
  same-title collision is possible.
- Different study numbers in titles require near-identical abstracts to merge.
- Preprint + published merge when version type, title, author, year and
  abstract corroborate, including reworded titles.
- Follow-up, subgroup, secondary analysis, protocol+results, conference+journal
  are related reports. Link them; do not count them as independent evidence.
- Same title, different author/year/result: keep separate and flag
  `same_title_different_study` for review.
- Retracted records are flagged and excluded from evidence merges; the variant
  remains visible.

Canonical choice: formal published version first, then complete official
record (DOI/PMID), then the record whose title/abstract best matches the
cluster. Every distinct field value remains in `all_values`.

## 4. Field-level merge

Choose canonical values by field-specific source priority (see
`config/fields.json`), then completeness. Store for each field:
`value`, `source_record_ids`, `all_values`, and the rule used.

Conflicting fields are emitted, never silently resolved. A material conflict
needs a one-line `review_question` stating exactly what a human must confirm
(identity, year, DOI mapping, abstract/result, or version).

## 5. Coverage and gaps

Report, don't claim:
- per-source raw rows, contributed works, unique-to-source works;
- merged field completeness and identifier completeness;
- works with no DOI/PMID/PMCID, no abstract, or no year;
- sources/queries with no records, malformed rows, or permission failures;
- reference coverage (parsed DOI/title, internal vs external targets).

No global recall, novelty, latest-publication, or live-coverage claim is made
from a finite snapshot.

## 6. References and iterations

Build one supplied-reference pass:
- union references by DOI/title across records;
- match targets to merged works by DOI then normalized title;
- unmatched references stay external.

Report `iterations[]` with input works, edges considered, external references,
and the explicit note that no live expansion was claimed. If the case supplies
a different iteration protocol, preserve it and record stopping rules/budgets.

## 7. Optional relevance screening

Only apply relevance labels when the case supplies criteria. Hard eligibility,
per-criterion verified evidence, layered labels, ranking, tie handling and
review queues follow `SKILL.md` section 3.6. Screening never removes a source
record from the audit trail.

## 8. Failure degradation

- Source unavailable / rate-limited / empty / malformed / permission-denied:
  continue with other sources; report the gap.
- Encoding exceptions: keep locator, mark fields pending, do not guess.
- Identifier conflicts: do not merge on a conflicting ID alone; flag review.
- Retraction/correction: flag the variant; do not use a retracted record as
  canonical evidence.
- No results: `status: empty` with an explicit source-by-source explanation.
