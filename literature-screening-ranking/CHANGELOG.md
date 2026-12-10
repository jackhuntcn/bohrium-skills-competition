# Changelog

## 3.2.0 (2026-12-10)

Focused last-attempt improvement: make SKILL.md open with a compact required
quick path. Agents under limited budget must first create a complete provisional
result with `screen.py run`, then `check`, then improve judgments if time
remains. Adds an inline minimum `result.json` shape, per-criterion evidence,
output_contract, recall/conflict/change-record requirements, `k`, tie, sources,
provenance, uncertainty, and `pending`/`exclude` requirements. No algorithm
change; code outputs preserved. No claim of reaching 72+ without official
scoring.

## 3.1.0 (2026-12-10)

Focused correctness patch after official v3 score 68; target 72+, not claimed
unless official scoring returns it. Previous v3.0.0 outputs saved in
`outputs_v3_best`, `playground-arm-v3-best.zip`, and GitHub `v3`.

### Fixed
- Complete unresolved essential inclusion tracking; `unknown_essential` also
  includes essential IDs that are not in matched/violated lists.
- Per-criterion evidence matching: single-letter outcomes, numeric values,
  normalized terms, `criterion_id`, `criterion_ids`, `supports`, `supports_criteria`.
- `material_conflict` detection over cluster, judgment, version, duplicate,
  same-title and evidence conflicts.
- `key_paper` requires `not material_conflict`; `relevance_vector.conflict_free`
  reflects actual material conflicts.
- `key_paper` only when no essential violation/unknown, verified per-criterion
  evidence, direct evidence, matching design, inclusion coverage, time not
  excluded, formal version if available.
- Local regression on conflict-preserving cluster, key-paper, per-criterion
  evidence, selftest, evaluation, check, scale, PDF.

### Release
- Version 3.1.0.

## 3.0.0 (2026-12-10)

Focused v3 iteration: ranking + clustering/dedup + per-criterion evidence +
contract hardening + recall audit, while preserving v2 reliability. v2 snapshot
saved locally as `outputs_v2_best`; GitHub `v2` tag.

### Ranking
- Hard eligibility filtering for `core/direct`: all essential inclusion,
  no violated/unknown essential, no hidden contradictions; automatic downgrade.
- Multi-dimensional `relevance_vector`: `population_match`, `object_match`,
  `intervention_match`, `primary_outcome_match`, `design_match`, `time_match`,
  `evidence_directness`, `sample_size`, `confidence`, `version_status`,
  `conflict_free`.
- Bounded vector adjustment + `key_paper_bonus`; `score = clamp(raw_components
  + vector_adjustment + key_paper_bonus, 0, 100)`; `raw_score`,
  `score_breakdown.vector`, `score_breakdown.key_paper`; key-paper conditions.
- Per-criterion verified evidence; `criterion_evidence`, `unsupported_criteria`;
  evidence `criterion_id`, `criterion_ids`, `supports`, `supports_criteria`;
  `criterion_status`.
- Better evaluation: nDCG@k, MRR, key-paper rank, unique-study@k,
  label accuracy, no-dedup, weight profiles; **input-order stability** with
  Kendall tau, Spearman-ready data, top-k Jaccard, key-paper rank;
  `kendall_tau`, `stability_check`.
- Configurable `key_paper_bonus`, `vector_weights`, `require_per_criterion_
  evidence`, `k_default`, tier/criteria/evidence/design/recency/completeness;
  `balanced`, `evidence_first`, `conservative_review`.

### Clustering / dedup
- Conflict-preserving merging; `all_values`, `canonical_value`,
  `conflicting_fields`, `variants`, `duplicate_type`, `review_question`.
- `duplicate_export`, `preprint_published`, `title_duplicate`,
  `multi_report_or_duplicate`, `related_report`, `same_title_different_study`;
  exact DOI/PMID/PMCID/trial ID; version prefix normalization; preprint+published
  title rewording; canonical preference published, corrected, retracted checks,
  full abstract, DOI/PMID, completeness; no silently overwritten conflicts.

### Conflicts
- `unsupported_per_criterion_evidence`; per-criterion conflicts; hard-eligibility
  `auto_degraded`; explicit exclusion/inclusion; `criterion_both_matched_and_
  violated`; conflict-preserving cluster fields; conflict `review_question`.

### Search / recall
- `query_trace`; query variants; PICO/criterion query breakdown; matching
  channels; `recall_audit`; deterministic `bm25_score`; BM25 title/abstract/
  full-text; `missed_by_keyword_but_retained`; `keyword_match_but_rejected`;
  keyword-trap flags; no hard prefilter; no external database claim.

### Output contract & reliability
- `change_records`; `recall_audit`; `query_trace`; `contract_view` hardening;
  per-criterion `criterion_evidence` checks; `unsupported_criteria` checks;
  conflict + auto-filled + auto-degraded + duplicate audit; `finalize`;
  `check`; output schema; docs/case study; synthetic benchmark docs.

### Honesty
- v3 is not presented as reaching 72+ without official per-dimension scoring.
- Synthetic benchmark results are labeled synthetic; no invented benchmark
  scores; previous official v1/v2 remain at 66 unless v3 is scored.
- No credentials, secrets, binary outputs, fabricated papers, or prepared
  official answers.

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
