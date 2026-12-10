---
name: weekly-skill
description: >-
  Evidence-grounded literature screening, relevance judgment, deduplication and
  intelligent ranking for a research question. Use when a task supplies a
  case.json (or search exports / PDFs) with candidate papers and asks for
  screening, inclusion/exclusion decisions, priority ranking, duplicate/version
  merging, conflict triage, review-queue preparation, traceable evidence, or
  result.json honoring an output_contract. 触发词：文献筛选、文献排序、相关性判断、
  去重、预印本与正式版本合并、系统综述初筛、候选文献分层、证据溯源、智能排序、
  科研检索初筛、result.json、output_contract。
---

# Evidence-Grounded Literature Screening and Ranking

Version 3.2.0. This skill turns a candidate-paper list into an auditable
screening package: every record gets a decision, every decision gets evidence,
and the ranking is deterministic and reproducible. It never invents papers,
metadata, quotes, or human review.

## Required quick path (do this first)

1. Read `/input/case.json`, `/input/task.md`, and any referenced material;
   read `case.json`'s `output_contract`, `k`, criteria, `case_id`. **Screen
   every record; never prefilter; never invent.**
2. **Immediately create a complete provisional result**, then refine if budget
   remains:

```bash
python3 /skills/weekly-skill/scripts/screen.py run   --case /input/case.json --input-dir /input   --workdir /app/work --out /app/output/result.json   --report /app/output/report.md --pdf auto
python3 /skills/weekly-skill/scripts/screen.py check   --case /input/case.json --input-dir /input --result /app/output/result.json
```

3. The first `run` uses conservative `provisional`/`auto_generated` judgments
   and forces `status: partial`; that is better than an incomplete result.
   Auto-filled is **not** confirmed human/relevance truth.
4. If time remains, copy `/app/work/judgments_template.json`, fill one judgment
   per cluster, replace `/app/work/judgments.json`, re-run with
   `--judgments /app/work/judgments.json`, then `check`/`finalize`.
5. `result.json` minimum:

```json
{
  "case_id": "from case.json",
  "status": "ok | partial | empty | error",
  "research_question": "...",
  "scope": {"criteria": [], "time_range": null},
  "summary": {"k": 10, "coverage_complete": true, "records_input": 0},
  "k": 10,
  "ranked_results": [{
    "rank": 1, "score": 0, "score_breakdown": {}, "tie_group": "T1",
    "relevance_label": "core | direct | partial | background",
    "label": "core", "decision": "keep",
    "relevance_class": "direct | indirect | irrelevant | unclear",
    "evidence_role": "core_evidence | method_reference | background | none",
    "cluster_id": "C001", "paper_id": "record-id", "id": "record-id",
    "record_ids": ["record-id"], "title": "...", "year": 2024,
    "venue": "...", "doi": "...", "sources": ["..."],
    "matched_criteria": ["I1"], "violated_criteria": [],
    "unknown_criteria": [], "criterion_status": {"I1": "matched"},
    "criterion_evidence": [{"criterion_id": "I1", "supported": true,
      "evidence": [{"field": "abstract", "quote": "verbatim",
                    "record_id": "record-id", "criterion_id": "I1",
                    "supports": ["I1"], "verified": true}]}],
    "unsupported_criteria": [],
    "evidence": [{"field": "abstract", "quote": "verbatim",
                  "record_id": "record-id", "locator": "...",
                  "verified": true}],
    "reason": "...", "rationale": "...", "confidence": 0.7,
    "needs_human": false, "relevance_vector": {}, "key_paper": false,
    "conflict_flags": [], "review_questions": [], "provenance": []
  }],
  "top_k": [], "top_k_expanded": [],
  "review_queue": [], "excluded": [], "candidates": [],
  "duplicate_clusters": [], "recall_audit": [], "query_trace": {},
  "evidence_log": [], "conflicts": [], "change_records": [],
  "uncertainties": [], "warnings": [], "method": {"k_tie_rule": "..."},
  "output_contract": {}
}
```

6. `exclude` / `pending` need `reason`/`rationale`, `evidence`, `conflict`,
   `unknown`, `review_questions`, `provenance`, `confidence`; excluded needs
   `exclusion_reasons`. `candidates` must contain every original record.
   `core/direct` require verified per-criterion evidence. Unknown `output_contract`
   fields must be added, not dropped.

## 1. When to use and when not to use

Use for:
- screening candidate papers against a research question and eligibility rules;
- labeling records as core / direct / partial / background / pending / exclude,
  with the task's `decision`, `relevance_class` and `evidence_role` vocabularies;
- merging duplicate exports, preprints and published versions, or multiple
  reports of one study before counting;
- ranking the retained set and explaining why each paper is where it is;
- producing a review queue for missing abstracts, conflicting metadata/opinions,
  retractions, or ambiguous eligibility.

Do not use for: database/API integration, full-text reading, manuscript writing,
or claiming global recall from a finite snapshot. State that boundary in the
output when relevant.

## 2. Non-negotiable rules

1. Read the actual files first: `/input/case.json`, `/input/task.md`, any files
   they reference, and `environment/resources.yaml` when present. The runtime
   case wins over assumptions in this skill.
2. Screen **every** supplied record. No silent truncation and no sampling.
   Duplicate records must be accounted for, not deleted from the audit trail.
3. Make one decision per study cluster. Merge duplicate exports and
   preprint/published versions; keep all original IDs and source locators.
4. Exclude only with verifiable evidence. If an essential criterion cannot be
   assessed because the abstract/metadata is missing, use `pending` and flag
   human review; do not guess "exclude".
5. Every kept, pending, or excluded record needs a reason, matched/violated
   criterion IDs, and verbatim evidence snippets with locators.
6. Ranking is deterministic: fixed weights, explicit tie-breakers, stable IDs.
   Never rank by title keyword hit alone.
7. Write `/app/output/result.json` with `case_id` and every field required by the
   case's `output_contract`. Preserve original field names and value shapes.
8. Save an honest partial result early if time or tools fail. Never fabricate a
   completed run. Auto-filled/provisional judgments must be marked and force
   `status: partial`.

## 2b. Non-JSON materials, PDFs, and search exports

- JSON, JSONL, CSV, and TSV search exports are discovered automatically by
  `prepare` (including files referenced from `case.json`).
- If candidate papers are supplied as PDFs, the helper can extract the actual
  text with `pdftotext` and fall back to `pdftoppm` + `tesseract` for scanned
  pages. Use `--pdf on` (or `auto` when there are no JSON records). Each PDF
  record keeps a file/page locator and `full_text`; evidence from full text uses
  `"field": "full_text"`. Never use a filename or domain label as evidence.
- If text extraction fails or a page is unreadable, mark the record `pending`
  with the exact failure and keep the result `partial`; do not guess eligibility.

## 3. Fast path (recommended)

The helper is pure Python 3 standard library (no install, no network). Paths
below assume the skill is installed at `/skills/weekly-skill`; adjust if the
runtime mounts it elsewhere.

### 3.1 One-command run (guarantees a complete result)

```bash
python3 /skills/weekly-skill/scripts/screen.py run \
  --case /input/case.json --input-dir /input \
  --workdir /app/work --out /app/output/result.json \
  --report /app/output/report.md --pdf auto
```

`run` prepares the worklist, writes a judgment sheet and templates, uses
`judgments.json` when present, fills any missing cluster with a **conservative,
explicitly provisional** heuristic, assembles/ranks, validates coverage and the
output contract, and prints a PASS/FAIL self-check. If you have budget left,
improve the provisional judgments and run again; otherwise the artifact is still
complete and honest (`status: partial`).

### 3.2 Manual path (higher quality when the model has time)

```bash
# 0) Inspect inputs and discover the case schema.
ls -la /input /app/work /app/output 2>/dev/null

# 1) Prepare: normalize, cluster, extract criteria, write worklist/sheet/CSV.
python3 /skills/weekly-skill/scripts/screen.py prepare \
  --case /input/case.json --input-dir /input --workdir /app/work \
  --pdf auto

# 2) Read /app/work/judgment_sheet.md and /app/work/worklist.md.
#    Copy /app/work/judgments_template.json to /app/work/judgments.json
#    (or fill judgments_template.csv) and judge ONE row per cluster.

# 3) Assemble, verify quotes, rank, enforce coverage/output_contract.
python3 /skills/weekly-skill/scripts/screen.py assemble \
  --case /input/case.json --worklist /app/work/worklist.json \
  --judgments /app/work/judgments.json \
  --out /app/output/result.json --report /app/output/report.md

# 4) Self-check; repair a partial/hand-written result if needed.
python3 /skills/weekly-skill/scripts/screen.py check \
  --case /input/case.json --input-dir /input --result /app/output/result.json
python3 /skills/weekly-skill/scripts/screen.py finalize \
  --case /input/case.json --result /app/output/result.json \
  --input-dir /input
```

If scripts cannot run, follow sections 4–8 manually and still produce
`result.json` in the shape described by `references/output-schema.md`.

## 4. Relevance rubric and label vocabulary

Extract the scope first. Record the research question and every inclusion,
exclusion, and scope constraint with stable IDs (`I1...`, `E1...`, `S1...`),
quoting the case text. Explicit inclusion/exclusion criteria are essential;
scope/time-range facets are context and do not by themselves force exclusion.

Assign exactly one layered label per study cluster:

| Label | 中文 | decision | relevance_class | evidence_role | Ranked? |
|---|---|---|---|---|---|
| `core` | 核心证据 | keep | direct | core_evidence | yes |
| `direct` | 直接相关 | keep | direct | core_evidence | yes |
| `partial` | 间接相关 | keep | indirect | method_reference | yes |
| `background` | 背景资料 | keep | indirect | background | yes |
| `pending` | 待定 | review | unclear | none | review queue |
| `exclude` | 排除 | exclude | irrelevant | none | no |

`config/taxonomy.json` owns this mapping; edit it to adapt the skill.

Decision procedure for each cluster:
1. Verify identity and version (section 5) before judging.
2. For each essential inclusion criterion, mark `matched` / `violated` /
   `unknown`, citing the exact title/abstract/full-text text.
3. Apply explicit exclusion criteria next. An explicit exclusion outranks a
   vague inclusion; if an essential inclusion and an exclusion both match,
   use `pending` and explain the conflict.
4. Keyword-trap checks (mandatory):
   - title contains the topic word but object/population/method is different;
   - review/meta-analysis treated as a primary study (or vice versa);
   - preprint counted separately from the published version;
   - same study reported in multiple papers counted twice;
   - outcome/time range/geography differs from the question;
   - retracted/corrected record.
5. If the abstract is missing but the title clearly fails an essential
   criterion, `exclude` is allowed with title evidence. If the title is
   compatible but eligibility needs the abstract, use `pending`.
6. Set `confidence` (0–1) honestly. Use `needs_human: true` for pending,
   missing-abstract decisions, contradictory signals, or confidence < 0.5.

Evidence rules:
- Use verbatim spans from the supplied title/abstract/full text; 1–3 snippets
  per cluster.
- Prefer snippets containing the population/method/outcome/effect, not generic
  background sentences.
- Never paraphrase inside `quote`. The assembler verifies quotes against the
  supplied text and drops unverifiable ones.
- Record the source locator (file/list/index/page) for every snippet.

## 5. Duplicate and version handling

Cluster, do not delete:
- exact DOI or PMID/PMCID match;
- shared trial/registry ID (NCT, ISRCTN, ChiCTR, ACTRN, EudraCT, ...);
- identical normalized title (after stripping `Preprint:`, `medRxiv`,
  `accepted manuscript`, `version N`, etc.) with same first author/year
  support;
- near-identical title (token Jaccard ≥ 0.92 / string ratio ≥ 0.92) plus
  author/abstract/year corroboration;
- same study/trial/cohort reported multiple times: merge only when identity is
  clear; otherwise link as `related_report` and keep separate.

Version rules:
- Detect preprints (arXiv/bioRxiv/medRxiv/Research Square/SSRN/OSF/Preprints.org
  or DOI prefixes 10.48550, 10.1101, 10.21203, ...). Prefer the published
  version as canonical; keep both record IDs in the cluster and note the merge.
- Preprint/published pairs may merge when titles are reworded if author/year,
  abstract and version-type evidence corroborate.
- If versions disagree (different abstract/year/DOI/result), keep the canonical
  decision but surface the conflict and lower confidence.
- **Conflict-preserving clustering**: duplicate clusters retain `variants`,
  `all_values`, `canonical_value`, `conflicting_fields`, `duplicate_type`, and
  `review_question`; conflicting opinions are not deleted as noise.
- Synthetic duplicate exports or explicitly labeled fixtures are still input
  records: merge them transparently and mark the fixture provenance; do not
  treat them as expected answers.

## 6. Conflicts and review queue

Automatic checks flag:
- metadata conflicts inside a cluster (year/venue/author/abstract/DOI);
- preprint vs published content changes;
- a `core/direct` label with a violated essential criterion;
- an `exclude` label when every essential inclusion matched and no exclusion
  fired;
- same normalized title in two separate clusters (possible missed duplicate or
  genuinely different same-title study);
- retractions, missing abstracts/years, and unresolved essential criteria.

Each conflict records a `type`, `severity`, `detail`, and a one-line
`review_question`. A ranked item with a material conflict stays in the ranking
but is also flagged `needs_human: true` and appears in the review queue.
`pending` is not a soft `exclude`: it states the exact missing item or decision
needed. Do not put clearly excluded records in the review queue.

## 7. Ranking, weights and tie handling

Only ranked labels (`core`, `direct`, `partial`, `background`) enter the main
ranking. `pending` goes to the review queue; `exclude` goes to the exclusion
list with reasons. Scores are transparent and bounded (0–100); defaults live in
`config/weights.json`:

| Component | Default points |
|---|---|
| Relevance tier | core 45, direct 38, partial 24, background 10 |
| Essential criteria matched | 4 each, cap 20 |
| Evidence specificity | effect 12, method 8, population 6, title only 2 |
| Design fit | match 12, acceptable 8, weaker 4, unclear 2, mismatch 0 |
| Time-window fit | inside 6, unknown 2, outside 0, no range 6 |
| Metadata completeness | doi/year/venue/abstract/first author 1 each, cap 5 |
| Multi-dimensional vector refinement | bounded adjustment, clamped total |
| Key-paper boost | +4 when all essential inclusion criteria match; no essential violation/unknown; verified evidence; `effect`; design match; time not outside; label core/direct |

**V3 scoring**: `score = clamp(raw_components + vector_adjustment + key_paper_bonus,
0, 100)`. `vector_adjustment` is capped to [-8, +12] and is only active when
explicit match fields are supplied: `population_match`, `object_match`,
`intervention_match`, `primary_outcome_match`, plus `evidence_directness` /
`conflict_free` when provided. `vector_weights` and `key_paper_bonus` are in
`config/weights.json`. `relevance_vector` also reports `design_match`,
`time_match`, `sample_size`, `confidence`, `version_status`, `evidence_directness`.
`raw_score`, `score_breakdown`, `criterion_evidence`, `unsupported_criteria`, and
`key_paper` remain visible.

**Hard eligibility**: `core`/`direct` require all essential inclusion criteria,
no violated or unknown essential criteria, and (for `core`/`direct`) an explicit
`exclude`-level contradiction is not hidden. `core`/`direct` are downgraded to
`exclude`, `pending`, or `partial` as appropriate; explicit exclusion + matching
inclusion conflicts are recorded. A `core`/`direct` result requires per-criterion
verified evidence; use evidence items with `criterion_id` or `supports` listing
which condition each verbatim quote supports. If only overall verified evidence
is available, the item may be downgraded and flagged rather than silently treated
as proven.

Tie-breakers, in order: higher tier, more essential criteria matched, stronger
evidence, better design fit, newer year, published before preprint, more
complete metadata, then lexicographically smaller stable ID. Equal scores get a
shared `tie_group`; the final order is unique and reproducible. `top_k` returns
exactly the case's k (or 10) items; `top_k_expanded` additionally lists the whole
boundary tie group, and the expansion is reported.

Weight profiles: `balanced`, `evidence_first`, `conservative_review`. Select at
runtime with `--profile NAME` (or `WEEKLY_SKILL_PROFILE`). `evaluate.py` runs
all profiles on the synthetic benchmark for comparison.

## 8. Output and exception handling

Produce `/app/output/result.json` with at least:
`case_id`, `status`, `research_question`, `scope`/`criteria`, `summary`,
`ranked_results`, `top_k`, `top_k_expanded`, `review_queue`, `excluded`,
`candidates` (all records), `duplicate_clusters`, `recall_audit`, `query_trace`,
`evidence_log`, `conflicts`, `change_records`, `uncertainties`, `warnings`,
`auto_filled`, `taxonomy`, `method`, and every field named in the case's
`output_contract`. Include both canonical field names and
common aliases (`relevance_label`/`label`, `reason`/`rationale`,
`paper_id`/`id`). The contract adapter also emits a `contract_view` with nested
arrays/objects mirroring the contract shape. See
`references/output-schema.md`.

Status values: `ok`, `partial`, `empty`, `error`.
- Empty candidate set: `status: "empty"`, empty ranked list, explain; never
  invent records.
- Missing abstracts/years: `pending`, uncertainty entries, review queue.
- Many ties: tie groups plus deterministic order; report k-boundary expansion.
- Conflicting opinions/metadata: canonical decision + conflict note + review.
- Malformed case file or unreadable permissions: `status: "error"` or
  `"partial"`, preserve what was processed, state exactly what failed.
- Auto-filled/provisional judgments: `status: "partial"` and explicit
  `auto_filled` list; never present them as confirmed human labels.
- No network is required. Never claim live-database recall beyond the supplied
  snapshot.

Before finishing, run `check` or the checklist in `references/checklist.md`:
coverage 100%, quotes verified, no fabricated metadata, duplicates accounted
for, `contract_view` populated, conflicts triaged, and status consistent with
the evidence.

## 9. Minimal example and evaluation

`examples/example_case.json` is a clearly labeled synthetic interface example;
its papers are fictitious and must not be treated as scientific evidence.

```bash
python3 /skills/weekly-skill/scripts/screen.py run \
  --case examples/example_case.json \
  --workdir /tmp/example-work --out /tmp/example-result.json
```

Expected behavior: the preprint + published + duplicate-export records collapse
into one cluster; the keyword-trap record is excluded; the missing-abstract
record is pending; the direct RCT ranks first. `examples/example_result.json` is
an illustrative output, not a formal test answer.

`examples/benchmark/` contains three synthetic cases (basic traps, versions/
missing metadata, duplicate exports/conflicts). `scripts/evaluate.py` compares a
naive title-keyword baseline, the auto fallback, gold-label ranking, a
no-deduplication ablation, and weight profiles; results go to
`examples/evaluation.md/json`. These are synthetic numbers, not official
organizer scores.

## 10. Files

- `scripts/screen.py` — prepare / assemble / run / check / finalize / selftest.
- `scripts/auto_judge.py` — conservative provisional fallback judgments.
- `scripts/contract_adapter.py` — nested output_contract mapping/validation.
- `scripts/conflicts.py` — automatic conflict detection and downgrade rules.
- `scripts/pdf_ingest.py` — optional PDF/OCR ingestion with page locators.
- `scripts/evaluate.py` — synthetic benchmark, baseline and ablations.
- `scripts/skill_config.py` — loads `config/weights.json` and `taxonomy.json`.
- `references/` — rubric, output schema, checklist.
- `examples/` — synthetic interface example and benchmark.
- `docs/case_study.md` — synthetic end-to-end decision record.
- `SUBMISSION.md` — challenge submission notes (好任务/好作品/好效果).
