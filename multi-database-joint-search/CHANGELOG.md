# Changelog

## 1.0.0 (2026-12-11)

First release for challenge `challenge-5c918ff0`.

### Added
- `scripts/multi_search.py`: one-command multi-source union with `run`,
  `prepare`, `check`, `finalize`, `selftest`.
- Crossref/EuropePMC nested-response discovery; generic JSON/JSONL/CSV/TSV,
  RIS, BibTeX and optional PDF ingestion.
- Canonical field normalization: DOI, PMID/PMCID, trial IDs, authors,
  venue/journal abbreviation, published dates, volume/issue/pages, publisher,
  language, keywords and references.
- Identity clustering with Union-Find: strong identifiers, title/author/year/
  abstract matching, preprint/published versions and related reports.
- Conflict-preserving merge: `all_values`, `canonical_value`,
  `conflicting_fields`, `variants`, `duplicate_type`, `review_question`.
- Field-level provenance, per-source coverage, field completeness, identifier
  coverage, single-source works, supplied-reference graph and one explicit
  supplied-reference iteration.
- `query_trace`, `recall_audit` (BM25 hints, matching channels, keyword traps)
  and `gaps` for sources/fields/identifiers that were not supplied.
- Reused screening subsystem for cases that do supply relevance criteria:
  hard eligibility, per-criterion verified evidence, layered labels,
  deterministic ranking and confidence/conflict triage.
- Recursive `output_contract` adapter with `contract_view` and validation.
- `config/fields.json` (field map/priorities), taxonomy and weight configs.
- Synthetic example, three benchmark cases, evaluation scripts and case study.
- PDF/OCR ingestion with page locators; failures are pending gaps, never
  fabricated.

### Honesty
- No live external search, global recall, novelty, or latest-publication claim.
- Synthetic benchmark numbers are labeled synthetic and are not official scores.
- No prepared answers, credentials, API keys or binary files are included.
