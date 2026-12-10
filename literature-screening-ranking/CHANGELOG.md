# Changelog

## 2.0.0 (2026-12-10)

Full optimization pass after the first scored submission.

### Added
- One-command `screen.py run` with a conservative auto-fill fallback that
  guarantees complete coverage without pretending auto labels are human labels.
- `scripts/auto_judge.py`: criterion anchoring, keyword-trap checks, retraction
  detection, missing-text handling, provisional flags.
- `scripts/contract_adapter.py`: nested JSON-Schema-like `output_contract`
  mapping, `contract_view`, required/null validation, local `$ref` resolution.
- `scripts/conflicts.py`: metadata/abstract/DOI/version conflicts, label/evidence
  contradictions, same-title different-study collisions, auto-downgrade rules.
- `scripts/pdf_ingest.py`: real PDF text extraction with page locators and an
  OCR fallback; extraction failures stay pending.
- `scripts/evaluate.py` + `examples/benchmark/` + `evaluation.md/json`: synthetic
  title-keyword baseline, auto fallback, gold-label ranking, no-dedup ablation,
  weight profiles.
- `config/taxonomy.json` and `config/weights.json` with `balanced`,
  `evidence_first`, `conservative_review` profiles.
- `judgment_sheet.md`, `judgments_template.csv`, `worklist_compact.json`.
- `finalize` command to repair/validate a partial or hand-written result.
- `decision`, `relevance_class`, `evidence_role`, `label_zh`, `criterion_status`,
  `conflict_flags`, `review_questions`, `provisional`, `auto_generated`,
  `auto_degraded`, `conflicts`, `auto_filled`, `taxonomy`, `contract_view`.
- `docs/case_study.md`, `LICENSE`, `config/README.md`.

### Changed
- Label vocabulary is aligned with the task's three axes while preserving the
  layered `core/direct/partial/background/pending/exclude` labels.
- Deduplication now uses PMID/PMCID, trial/registry IDs, version-prefix
  stripping, preprint/published pairs and same-study report links.
- `assemble` auto-fills missing judgments by default (use `--strict-missing` to
  keep pending); auto-filled output is always `partial`.
- Ranking weights are configurable; `top_k` is exactly k and
  `top_k_expanded` reports boundary ties separately.
- Cross-cluster same-title collisions are flagged instead of silently merged.
- Example/benchmark material is explicitly synthetic and marked as such.

### Fixed
- Avoid false exclusion triggers from negation words in exclusion criteria.
- Avoid treating title-only generic keywords as a full inclusion match.
- Avoid downgrading an explicit exclusion when only some inclusion criteria
  matched.
- Record the title as a minimal evidence locator when a judgment has no quote.
- Remove stale "no candidate records" warnings after PDF/extra ingestion.

## 1.0.0 (2026-12-10)

- Initial skill: prepare/assemble/check/selftest, layered labels, duplicate
  clustering, deterministic ranking, evidence verification, synthetic example,
  README/rubric/schema/checklist, GitHub link.
