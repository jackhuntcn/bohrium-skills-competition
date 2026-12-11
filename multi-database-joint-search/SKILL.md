---
name: weekly-skill
description: >-
  Multi-source literature union across Crossref, EuropePMC, PubMed, publisher
  and local imports/selection: source-specific query adaptation, field
  normalization, deduplication, conflict-aware merging, provenance and coverage
  reporting. Use when a task supplies multiple database responses/exports
  (JSON/JSONL/CSV/RIS/BibTeX/PDF) or query specs and expects one deduplicated,
  field-complete, traceable record set with source gaps stated. 触发词：多数据库
  联合检索、Crossref、EuropePMC、PubMed、publisher、字段归一、去重合并、来源回溯、
  覆盖比较、引用图、增量导入、多源查询、结果合并。
---

# Multi-Source Literature Union (Crossref / EuropePMC / Publisher / Local)

Version 1.0.0. This skill turns several source-shaped responses for one research
question into **one deduplicated union set** whose every field can be traced to
the source record(s) that supplied it. It does not claim live remote coverage.

## Required quick path (do this first)

1. Read `/input/case.json`, `/input/task.md`, referenced files and
   `environment/resources.yaml` when present. Extract the research question,
   requested sources, query specs, criteria (if any), `k`, and
   `output_contract`. **Screen/union every supplied record; never prefilter;
   never invent a missing source or field.**
2. Create a complete provisional union immediately, then refine:

```bash
python3 /skills/weekly-skill/scripts/multi_search.py run \
  --case /input/case.json --input-dir /input \
  --workdir /app/work --out /app/output/result.json \
  --report /app/output/report.md --pdf auto
python3 /skills/weekly-skill/scripts/multi_search.py check \
  --case /input/case.json --input-dir /input --result /app/output/result.json
```

3. If time remains, copy `/app/work/judgments_template.json` to
   `/app/work/judgments.json` (or fill the CSV sheet), re-run with
   `--judgments`, then `finalize` and `check`.
4. Auto-filled screening judgments are `provisional`/`auto_generated` and force
   `status: partial`; they are a safety net, not confirmed relevance truth.

## 1. When to use / not use

Use for multi-source search/union tasks: source inventory and query adaptation,
field normalization, identity resolution, duplicate/version merging, field-level
provenance, coverage/gap reporting, supplied-reference expansion, and honest
degradation when a source is missing/rate-limited/malformed.

Do not use for: bypassing service limits, unauthorized aggregation, single-library
full-text reading, writing, or claiming global recall / latest-publication /
novelty from a finite snapshot. If the case asks only for relevance screening
without multiple sources, the screening engine in `screen.py` still applies.

## 2. Non-negotiable rules

1. Read actual files first. The runtime case and its `output_contract` win over
   this skill's defaults.
2. **Every supplied source record is accounted for exactly once** in
   `source_records` and exactly once in a merged work cluster. Duplicate rows
   are merged, never silently deleted from the audit trail.
3. Cluster identity before field merging. One merged work = one study identity;
   multiple reports of one study may be linked as related, not independent.
4. Every canonical field keeps provenance: `field_provenance[field]` stores the
   chosen value, `source_record_ids`, all distinct values, and the rule.
5. Conflicts are preserved (`all_values`, `canonical_value`,
   `conflicting_fields`, `variants`, `review_question`); never overwrite a
   material conflict silently.
6. Missing, unknown, and not-applicable are different. Do not infer a missing
   DOI, year, abstract, author, or journal from a similar record.
7. Write `/app/output/result.json` with `case_id` and every
   `output_contract` field. Honest `status`, `gaps`, `uncertainties`, and
   `change_records` are part of the deliverable.
8. Save a partial result early. A source failure, rate limit, malformed export,
   or empty response is a reported gap, not a reason to fabricate coverage.

## 3. Workflow

### 3.1 Source inventory and query adaptation

- Identify requested sources (Crossref, EuropePMC, PubMed, publisher, Scopus/
  WoS exports, local Zotero/endnote-like imports) from the case.
- For each source, record: query text/spec, source-specific syntax adaptation
  (field tags, phrase quoting, date filters), pagination/limit handling,
  status (`read`, `missing`, `empty`, `malformed`, `rate_limited`,
  `permission_denied`), returned count, and raw file/path.
- Do **not** copy one query mechanically into every source in the plan; adapt
  field names (e.g. Crossref `query.bibliographic`/`filter` vs EuropePMC
  `AUTH:`/`TITLE:`) in the query log. If no live response is supplied, mark the
  plan as `planned` and the gap explicit; do not claim the source was searched.

### 3.2 Ingest and normalize

Supported inputs: nested JSON (`message.items`, `resultList.result`, etc.),
JSONL, CSV/TSV exports, RIS, BibTeX, and PDFs (optional `pdftotext`/OCR).
Normalize to the canonical schema in `config/fields.json`:

`title, abstract, full_text, authors[], first_author, year, published_date,
venue, journal_abbr, volume, issue, pages, publisher, doi, pmid, pmcid,
trial_ids, publication_type, language, keywords, references[]`.

- Crossref: `title[]`, `author[]{given,family}`, `published* date-parts`,
  `container-title[]`, JATS abstract (strip markup), `reference[]`.
- EuropePMC: `authorString`, `journalInfo.journal.title/isoabbrev`,
  `pubYear/firstPublicationDate`, `abstractText`, `pmid/pmcid`.
- Publisher/local: keep citation_* / byline / PDF text and local collection/tag
  provenance; do not let a local note overwrite a stronger bibliographic field.

### 3.3 Identity resolution (clustering)

Union-Find over source records. Merge when identity is corroborated:

1. **Strong IDs**: normalized DOI, PMID/PMCID, ISBN+title, trial/registry ID.
2. **Title/author/year**: normalized title (strip `Preprint:`, version markers),
   token Jaccard + `difflib` ratio, first-author key, year window, venue/pages.
3. **Abstract corroboration**: token Jaccard for near titles and version pairs.
4. **Versions**: preprint + published (including reworded titles when author,
   year, abstract and version type corroborate). Prefer the formal version.
5. **Not merged**: same title with different author/year/result; follow-up or
   secondary reports; protocol + results. Link as related and flag review.
6. **Guards**: different study/cohort numbers in titles do not merge on title
   alone; retracted records are excluded from evidence merges and flagged.

Record `dedup_reasons`, `duplicate_type`, `possible_related_clusters`, and
`conflicting_fields` for every merged cluster.

### 3.4 Field-level merge

Choose each canonical field by source priority, then completeness, then the
cluster canonical record. Priorities are in `config/fields.json`; defaults:

- DOI: Crossref > Publisher > EuropePMC > PubMed > Local
- PMID/PMCID: EuropePMC/PubMed > Crossref > Publisher > Local
- Title/venue/authors: Publisher/Crossref > EuropePMC > PubMed > Local
- Abstract: Publisher/EuropePMC > Crossref (often absent) > PubMed > Local
- Year/date: Crossref published* > EuropePMC > Publisher > PubMed > Local

Preserve every distinct value in `all_values` and conflicting fields with a
`review_question`. References are unioned by DOI/title and keep every
contributing source record ID.

### 3.5 Coverage, reference graph and iterations

- `coverage.sources`: per-source raw rows, contributed works, unique-to-source
  works, and field presence.
- `coverage.fields`: merged-field completeness.
- `coverage.identifiers`: DOI/PMID/PMCID/trial coverage.
- `reference_graph`: supplied references matched to merged works by DOI/title;
  unmatched references stay external. One supplied-reference pass is reported in
  `iterations` with an explicit no-live-expansion note.
- `gaps`: missing identifiers, missing abstracts, source-not-read, empty
  fields, unresolved duplicates/title collisions, and material conflicts.

### 3.6 Optional relevance screening

If the case provides inclusion/exclusion criteria, the screening engine adds
layered labels:

| Label | decision | relevance_class | evidence_role |
|---|---|---|---|
| core | keep | direct | core_evidence |
| direct | keep | direct | core_evidence |
| partial | keep | indirect | method_reference |
| background | keep | indirect | background |
| pending | review | unclear | none |
| exclude | exclude | irrelevant | none |

Screening never drops a source record from `source_records`. Hard eligibility,
per-criterion verified evidence, deterministic ranking and this challenge's
`screen.py` rules still apply.

## 4. Output

`/app/output/result.json` contains at least: `case_id`, `status`,
`research_question`, `scope`, `summary`, `works`, `source_records`, `queries`,
`coverage`, `reference_graph`, `iterations`, `gaps`, `duplicate_clusters`,
`recall_audit`, `query_trace`, `evidence_log`, `conflicts`, `change_records`,
`uncertainties`, `warnings`, `auto_filled`, `taxonomy`, `method`, and every
field named by `output_contract` (plus `contract_view`). See
`references/output-schema.md`.

Each work carries `work_id`, `canonical_record_id`, `record_ids`, `sources`,
canonical bibliographic fields, IDs, `field_provenance`,
`duplicate_type`, `conflicting_fields`, `all_values`, `canonical_value`,
`variants`, `references`, `version_status`, and optional `screening`.

Status values: `ok`, `partial`, `empty`, `error`, `pending_review`.
- `empty` only when no source record was supplied.
- `partial` when a source, field, identifier, conflict or judgment is missing.
- `error` only when no union could be assembled; preserve the exact failure.

## 5. Failure handling

- Source unavailable / empty / malformed / rate-limited / permission-denied:
  record it in `queries`, `coverage`, and `gaps`; continue with the sources
  that did respond. Never claim the failed source was searched.
- Field absent or changed in a source: mark `missing`, keep `unknown` distinct,
  and report field completeness; do not backfill from a similar record.
- Identifier conflicts (same DOI different works, same PMID different titles):
  cluster only with corroboration; otherwise flag `identity_conflict` review.
- Encoding exceptions (RIS/BibTeX/PDF): keep the raw locator, mark the record
  `pending` for that field, and report the parser warning.
- Retracted/corrected records: flag and exclude from evidence merges; keep the
  variant visible for audit.
- No network is required. Never claim live remote coverage, global novelty, or
  fabricated full text/citation status.

## 6. Minimal example and evaluation

`examples/example_case.json` is a clearly labeled synthetic example with
Crossref-like and EuropePMC-like nested responses plus a local row. Its papers
are fictitious.

```bash
python3 /skills/weekly-skill/scripts/multi_search.py run \
  --case examples/example_case.json \
  --workdir /tmp/example-work --out /tmp/example-result.json
```

Expected: Crossref + EuropePMC rows for one study merge into one work, the
mouse record stays separate, the review stays separate, the missing-abstract
record is a gap/pending item, and every field keeps provenance.

`examples/benchmark/` contains three synthetic union cases. Run:

```bash
python3 /skills/weekly-skill/scripts/evaluate.py \
  --out examples/evaluation.json --markdown examples/evaluation.md
```

It compares naive concatenation, the skill auto path, gold-label screening, a
no-dedup ablation, and input-order stability (partition equality). Ratings are
synthetic only and must not be presented as official scores.

## 7. Files

- `scripts/multi_search.py` — union orchestration, coverage, references.
- `scripts/screen.py` — discovery, normalization, clustering, screening,
  contract/check/finalize/selftest engine.
- `scripts/auto_judge.py`, `conflicts.py`, `contract_adapter.py`,
  `pdf_ingest.py`, `evaluate.py`, `skill_config.py`.
- `config/fields.json`, `config/taxonomy.json`, `config/weights.json`.
- `references/` — field map, output schema, rubric, checklist.
- `examples/` — synthetic interface example and benchmark.
- `docs/case_study.md`, `CHANGELOG.md`, `LICENSE`, `SUBMISSION.md`.
