---
name: weekly-skill
description: >-
  Evidence-grounded literature screening, relevance judgment, deduplication and
  intelligent ranking for a research question. Use when a task supplies a
  case.json (or search exports) with candidate papers and asks for screening,
  inclusion/exclusion decisions, priority ranking, duplicate/version merging,
  review-queue triage, traceable evidence, or result.json honoring an
  output_contract. 触发词：文献筛选、文献排序、相关性判断、去重、预印本与正式版本合并、
  系统综述初筛、候选文献分层、证据溯源、智能排序。
---

# Evidence-Grounded Literature Screening and Ranking

Version 1.0.0. This skill turns a candidate-paper list into an auditable
screening package: every record gets a decision, every decision gets evidence,
and the ranking is deterministic and reproducible. It never invents papers,
metadata, quotes, or human review.

## 1. When to use and when not to use

Use for:
- screening candidate papers against a research question and eligibility rules;
- labeling records as core / direct / partial / background / pending / exclude;
- merging duplicate exports, preprints and published versions, or multiple
  reports of one study before counting;
- ranking the retained set and explaining why each paper is where it is;
- producing a review queue for missing abstracts, conflicting metadata, or
  ambiguous eligibility.

Do not use for: database/API integration, full-text reading, manuscript writing,
or claiming global recall from a finite snapshot. State that boundary in the
output when relevant.

## 2. Non-negotiable rules

1. Read the actual files first: `/input/case.json`, `/input/task.md`, and any
   files they reference. The runtime case wins over assumptions in this skill.
2. Screen **every** supplied record. No silent truncation and no sampling.
   Duplicate records must be accounted for, not deleted from the audit trail.
3. Make one decision per study cluster. Merge duplicate exports and
   preprint/published versions; keep all original IDs and source locators.
4. Exclude only with verifiable evidence. If an essential criterion cannot be
   assessed because the abstract/metadata is missing, use `pending` and flag
   human review; do not guess "exclude".
5. Every kept, pending, or excluded record needs a reason, matched/violated
   criterion IDs, and verbatim evidence snippets (title/abstract) with locators.
6. Ranking is deterministic: fixed weights, explicit tie-breakers, stable IDs.
   Never rank by title keyword hit alone.
7. Write `/app/output/result.json` with `case_id` and every field required by the
   case's `output_contract`. Preserve original field names and value shapes.
8. Save an honest partial result early if time or tools fail. Never fabricate a
   completed run.

## 2b. Non-JSON materials, PDFs, and search exports

- Read `environment/resources.yaml` when present; it lists the preinstalled
  tools. Do not assume a tool exists.
- JSON, JSONL, CSV, and TSV search exports are discovered automatically by
  `prepare` (including files referenced from `case.json`).
- If candidate papers are supplied as PDFs, read the actual file with the
  provided PDF-text tool (e.g. `pdftotext -layout file.pdf -`) or OCR for
  scanned pages. Build a record with `record_id`, `title`, `abstract` or
  `full_text`, and a locator such as `{"file": "...pdf", "page": 3}`; put it in
  a JSON/JSONL file under the input/work directory and let `prepare` normalize
  it. Evidence from full text uses `"field": "full_text"` and a page-level
  locator. Never use the file name or a domain label as evidence.
- If text extraction fails or a page is unreadable, mark the record `pending`
  with the exact failure and keep the result `partial`; do not guess its
  eligibility.

## 3. Fast path (recommended)

The helper script is pure Python 3 standard library (no install, no network).
Paths below assume the skill is installed at `/skills/weekly-skill`; adjust if
the runtime mounts it elsewhere.

```bash
# 0) Inspect inputs and discover the case schema.
ls -la /input /app/work /app/output 2>/dev/null
python3 /skills/weekly-skill/scripts/screen.py prepare \
  --case /input/case.json --input-dir /input --workdir /app/work

# 1) Read /app/work/worklist.json and /app/work/worklist.md.
#    Copy /app/work/judgments_template.json to /app/work/judgments.json and
#    fill ONE judgment per cluster using the rubric in section 4.

# 2) Assemble, verify quotes, rank, and enforce coverage/output_contract.
python3 /skills/weekly-skill/scripts/screen.py assemble \
  --case /input/case.json \
  --worklist /app/work/worklist.json \
  --judgments /app/work/judgments.json \
  --out /app/output/result.json \
  --report /app/output/report.md

# 3) Self-check (prints PASS/FAIL and writes no fabricated data).
python3 /skills/weekly-skill/scripts/screen.py check \
  --case /input/case.json --input-dir /input --result /app/output/result.json
```

If the script cannot run, follow sections 4–7 manually and still produce
`result.json` in the shape described by `references/output-schema.md`.

`prepare` accepts case JSON, JSONL, CSV/TSV exports, lists referenced by path,
and multiple export lists. It normalizes bibliographic aliases (title/abstract/
doi/year/venue/type/version), clusters duplicates, and emits a compact worklist
plus a judgment template. It does not decide relevance for you.

## 4. Relevance rubric

Extract the scope first. Record the research question and every inclusion,
exclusion, and scope constraint with stable IDs (`I1...`, `E1...`, `S1...`),
quoting the case text. Mark essential criteria; if the case does not say, treat
explicit inclusion/exclusion criteria as essential and context as non-essential.
Derive PICO-style facets when possible: object/population, method/design,
outcome/evidence, time/place, publication type.

Assign exactly one label per study cluster:

| Label | Meaning | Ranked? |
|---|---|---|
| `core` | Meets all essential criteria; directly answers the question with the requested evidence/design. | yes |
| `direct` | Meets all essential criteria; directly relevant but not the strongest evidence or not the primary target. | yes |
| `partial` | Meets some criteria; indirect (different outcome, broader population, weaker design) but useful context/methods. | yes |
| `background` | Background/review/method reference only; not eligible as direct evidence. | yes, low |
| `pending` | Cannot decide from supplied metadata (e.g. missing abstract/year) or signals conflict. | review queue |
| `exclude` | Clearly fails an essential inclusion criterion or hits an explicit exclusion. | no |

Decision procedure for each cluster:
1. Verify identity and version (section 5) before judging.
2. For each essential inclusion criterion, mark `matched` / `violated` /
   `unknown`, citing the exact title/abstract text.
3. Apply explicit exclusion criteria next. An explicit exclusion outranks a
   vague inclusion; if an essential inclusion and an exclusion both match,
   use `pending` and explain the conflict.
4. Keyword-trap checks (mandatory):
   - title contains the topic word but object/population/method is different;
   - review/meta-analysis treated as a primary study (or vice versa);
   - preprint counted separately from the published version;
   - same study reported in multiple papers counted twice;
   - outcome/time range/geography differs from the question.
5. If the abstract is missing but the title clearly fails an essential
   criterion, `exclude` is allowed with title evidence. If the title is
   compatible but eligibility needs the abstract, use `pending`.
6. Set `confidence` (0–1) honestly. Use `needs_human: true` for pending,
   missing-abstract decisions, contradictory signals, or confidence < 0.5.

Evidence rules:
- Use verbatim spans from the supplied title/abstract; 1–3 snippets per cluster.
- Prefer snippets containing the population/method/outcome/effect, not generic
  background sentences.
- Never paraphrase inside `quote`. The assembler verifies quotes against the
  supplied text and drops unverifiable ones.
- Record the source locator (file/list/index/record ID) for every snippet.

## 5. Duplicate and version handling

Cluster, do not delete:
- exact DOI match (case/prefix-insensitive);
- identical normalized title with same first author or year within ±1;
- near-identical title (token Jaccard ≥ 0.92 or string ratio ≥ 0.92) plus
  author/abstract/year corroboration;
- same study/trial/cohort reported multiple times: merge only when the record
  identity is clearly the same; otherwise link as `related_report` and keep
  separate.

Version rules:
- Detect preprints (arXiv/bioRxiv/medRxiv/Research Square/SSRN/OSF/Preprints.org
  or DOI prefixes 10.48550, 10.1101, 10.21203, ...). Prefer the published
  version as canonical when available; keep both record IDs in the cluster and
  note the merge.
- If versions disagree (different abstract/year/DOI), keep the canonical
  decision but surface the conflict and lower confidence.
- Synthetic duplicate exports or explicitly labeled fixtures are still input
  records: merge them transparently and mark the fixture provenance; do not
  treat them as expected answers.

## 6. Ranking and tie handling

Only `core`, `direct`, `partial`, `background` enter the main ranking.
`pending` goes to the review queue; `exclude` goes to the exclusion list with
reasons. Scores are transparent and bounded (0–100):

| Component | Points |
|---|---|
| Relevance tier | core 45, direct 38, partial 24, background 10 |
| Essential criteria matched | 4 each, cap 20 |
| Evidence specificity | effect 12, method 8, population 6, title only 2 |
| Design fit | match 12, acceptable 8, weaker 4, unclear 2, mismatch 0 |
| Time-window fit | inside 6, unknown 2, outside 0 |
| Metadata completeness | doi/year/venue/abstract/first author 1 each, cap 5 |

Tie-breakers, in order: higher tier, more essential criteria matched, stronger
evidence, better design fit, newer year, published before preprint, more
complete metadata, then lexicographically smaller stable ID. Equal scores get a
shared `tie_group`; the final order is still unique and reproducible. `top_k`
returns exactly the case's k (or 10) items; `top_k_expanded` additionally lists
the whole boundary tie group, and the expansion is reported.

## 7. Output and exception handling

Produce `/app/output/result.json` with at least:
`case_id`, `status`, `research_question`, `scope`/`criteria`, `summary`,
`ranked_results`, `review_queue`, `excluded`, `candidates` (all records),
`duplicate_clusters`, `evidence_log`, `uncertainties`, `method`, `warnings`, and
every field named in the case's `output_contract`. Include both canonical field
names and common aliases (`relevance_label`/`label`, `reason`/`rationale`,
`paper_id`/`id`) so downstream readers can consume it without guessing. See
`references/output-schema.md`.

Status values: `ok`, `partial`, `empty`, `error`.
- Empty candidate set: `status: "empty"`, empty ranked list, explain; never
  invent records.
- Missing abstracts/years: `pending`, uncertainty entries, review queue.
- Many ties: tie groups plus deterministic order; report k-boundary expansion.
- Conflicting opinions/metadata: canonical decision + conflict note + review.
- Malformed case file or unreadable permissions: `status: "error"` or
  `"partial"`, preserve what was processed, state exactly what failed.
- No network is required. Never claim live-database recall beyond the supplied
  snapshot.

Before finishing, run the script's `check` command or the checklist in
`references/checklist.md`: coverage 100%, quotes verified, no fabricated
metadata, duplicates accounted for, output_contract fields present, and status
consistent with the evidence.

## 8. Minimal example (synthetic, not an official case)

`examples/example_case.json` is a clearly labeled synthetic interface example;
its papers are fictitious and must not be treated as scientific evidence.

```bash
python3 /skills/weekly-skill/scripts/screen.py prepare \
  --case examples/example_case.json --workdir /tmp/example-work
# fill /tmp/example-work/judgments_template.json (or use the provided example
# judgments file, which is also synthetic)
python3 /skills/weekly-skill/scripts/screen.py assemble \
  --case examples/example_case.json \
  --worklist /tmp/example-work/worklist.json \
  --judgments examples/example_judgments.json \
  --out examples/example_result.json
```

Expected behavior: the preprint + published + duplicate-export records collapse
into one cluster; the keyword-trap record is excluded; the missing-abstract
record is pending; the direct RCT ranks first. `examples/example_result.json`
is an illustrative output, not a formal test answer.

## 9. Files

- `scripts/screen.py` — prepare / assemble / check / selftest (Python 3.8+,
  stdlib only).
- `references/rubric.md` — expanded eligibility, conflict and evidence rules.
- `references/output-schema.md` — result.json fields, aliases, output_contract
  mapping.
- `references/checklist.md` — pre-submission self-check.
- `examples/` — synthetic input, judgments, and output.
- `SUBMISSION.md` — challenge submission notes (好任务/好作品/好效果).
