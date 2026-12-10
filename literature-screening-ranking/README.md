# weekly-skill — evidence-grounded literature screening and ranking (v3.1.0)

Text-only skill package: `SKILL.md`, Python 3.8+ standard-library scripts,
configurable taxonomy/weights, reference rubrics, a synthetic example, and a
three-case synthetic benchmark. No network dependency, no binary assets, and no
prepared official answers.

## 1. Problem and scope

A literature search routinely returns a long candidate list in which title
keywords are a poor proxy for relevance. The skill addresses:

1. **Keyword traps** — a title contains the topic word but the object/population,
   design, outcome, time range, or retraction status is wrong.
2. **Unstable ordering** — reviews, preprints, and primary studies are mixed;
   versions of one paper are counted twice; key evidence sits deep in the list.
3. **Opaque screening** — no one can see why a record was kept, held, or
   excluded, so the result is not auditable.
4. **Unhandled uncertainty** — missing abstracts/metadata, conflicting copies or
   opinions, and same-title different studies are silently forced into a label.

The output is a per-case screening package with a complete candidate audit,
layered labels aligned to the task's vocabularies, a deterministic priority
order, a review queue, and verbatim evidence for every decision. It is a
finite-snapshot screening aid, not a live database search and not a substitute
for human eligibility review.

## 2. Inputs

At evaluation time the harness provides:
- `/input/case.json` — research question, criteria/constraints, candidate
  records (possibly via referenced JSON/JSONL/CSV/TSV search exports or PDFs),
  `k`, and the `output_contract` for that case;
- `/input/task.md` — the case brief;
- optional referenced files and PDFs; `environment/resources.yaml` lists
  preinstalled tools.

The reader normalizes common bibliographic aliases (title/abstract/full text,
DOI, PMID, year, authors, venue, source, publication type, version, trial IDs)
and keeps every raw record ID and source locator. PDFs are optional: `--pdf on`
extracts real text with `pdftotext` (OCR fallback) and stores a page locator;
extraction failures become `pending`, never guessed.

## 3. Outputs

`/app/output/result.json` (plus optional `/app/output/report.md`) contains:
- `case_id`, `status` (`ok`/`partial`/`empty`/`error`), research question and
  criteria;
- `summary` counts, `k`, top-k, coverage, merged/auto-filled/conflict counts,
  and `relevance_classes`/`evidence_roles`;
- `ranked_results` with rank, score, score breakdown, layered label
  (`core/direct/partial/background/pending/exclude`), `label_zh`, `decision`
  (`keep/review/exclude`), `relevance_class` (`direct/indirect/irrelevant/
  unclear`), `evidence_role` (`core_evidence/method_reference/background/none`),
  matched/violated criteria, verbatim evidence, rationale, confidence, conflict
  flags, and provenance;
- `top_k` (exactly k) and `top_k_expanded` (boundary tie group);
- `review_queue` with the precise unresolved question and missing item;
- `excluded` with exclusion evidence/reasons;
- `candidates` — one audit row for **every** input record, including duplicates;
- `duplicate_clusters`, `evidence_log`, `conflicts`, `uncertainties`,
  `warnings`, `auto_filled`, `taxonomy`, `method`;
- every field named by the case's `output_contract`, under its original name,
  plus a nested `contract_view` mirroring the contract shape. Common aliases
  (`relevance_label`/`label`, `reason`/`rationale`, `paper_id`/`id`) are included.

See `references/output-schema.md` for the full shape.

## 4. Quick start

### One command (complete result, honest fallback)

```bash
python3 /skills/weekly-skill/scripts/screen.py run \
  --case /input/case.json --input-dir /input \
  --workdir /app/work --out /app/output/result.json \
  --report /app/output/report.md --pdf auto
```

`run` writes the worklist, judgment sheet, JSON/CSV templates, and a
`judgments_used.json` audit; fills missing clusters with a conservative
provisional heuristic; assembles/ranks; enforces coverage and the output
contract; and self-checks. Auto-filled judgments force `status: partial` and
appear in `auto_filled`; never present them as confirmed human labels.

### Manual path (higher quality)

```bash
# 1) Prepare: normalize, deduplicate, cluster, extract criteria.
python3 /skills/weekly-skill/scripts/screen.py prepare \
  --case /input/case.json --input-dir /input --workdir /app/work --pdf auto

# 2) Read /app/work/judgment_sheet.md + worklist.md. Fill one judgment per
#    cluster in judgments.json (or judgments_template.csv).

# 3) Assemble: verify quotes, score, rank, enforce coverage/contract.
python3 /skills/weekly-skill/scripts/screen.py assemble \
  --case /input/case.json --worklist /app/work/worklist.json \
  --judgments /app/work/judgments.json \
  --out /app/output/result.json --report /app/output/report.md

# 4) Check and repair.
python3 /skills/weekly-skill/scripts/screen.py check \
  --case /input/case.json --input-dir /input --result /app/output/result.json
python3 /skills/weekly-skill/scripts/screen.py finalize \
  --case /input/case.json --result /app/output/result.json --input-dir /input
```

`assemble` auto-fills missing clusters by default; use `--strict-missing` to
keep them `pending` instead. `finalize` repairs a partial/hand-written
`result.json` (missing aliases/contract fields/candidate audit/review items) and
re-runs the check.

## 5. Judgment labels and conflict triage

| Label | 中文 | decision | relevance_class | evidence_role |
|---|---|---|---|---|
| `core` | 核心证据 | keep | direct | core_evidence |
| `direct` | 直接相关 | keep | direct | core_evidence |
| `partial` | 间接相关 | keep | indirect | method_reference |
| `background` | 背景资料 | keep | indirect | background |
| `pending` | 待定 | review | unclear | none |
| `exclude` | 排除 | exclude | irrelevant | none |

Missing abstract/year does **not** justify exclusion by itself; it becomes
`pending` unless the title clearly fails. Keyword-trap checks (object,
population, design, outcome, time, version, retraction) are mandatory and
recorded in the rationale. Evidence must be a verbatim span of the supplied
title/abstract/full text; the assembler verifies and corrects/drops unverifiable
quotes.

Automatic conflict checks flag metadata disagreements, preprint/published
content changes, labels that contradict essential criteria, same-title different
studies, retractions, missing material metadata, and unresolved essential
criteria. Each conflict carries a `review_question`; ranked items with a
material conflict remain ranked but are flagged for review.

## 6. Duplicate and conflict handling

- Exact DOI, PMID/PMCID, or trial/registry ID -> one cluster.
- Identical normalized title after stripping `Preprint:`/version markers, with
  author/year support -> one cluster.
- Near-identical title plus abstract/author corroboration -> one cluster.
- Preprint + published version -> one study, published preferred as canonical,
  both IDs retained; content changes become conflict flags.
- Multiple reports of one study -> merge only when identity is clear; otherwise
  keep separate and link `possible_related_clusters` for review.
- Same normalized title in separate clusters -> high-severity
  `same_title_different_study` conflict (possible missed duplicate or genuinely
  different paper).
- Conflicting copies/opinions -> canonical decision + conflict note + review;
  never silently pick the convenient copy.
- Synthetic duplicate-export/conflict fixtures are processed as input and
  labeled as fixtures, not treated as expected answers.

## 7. Scoring, profiles and tie-breaking

Scores are bounded to 100: relevance tier 45/38/24/10; essential criteria
4 each (cap 20); evidence specificity 12/8/6/2; design fit 12/8/4/2/0; time
window 6/2/0/6; metadata completeness 1 per key field (cap 5); bounded
multi-dimensional `relevance_vector` adjustment (-8…+12); key-paper bonus +4.
Final score = raw components + vector adjustment + key-paper bonus, clamped to
[0,100]. The tier still dominates; recency never outranks relevance.

**Hard eligibility**: `core/direct` require all essential inclusion conditions;
no violated/unknown essential condition; explicit conflicts are not hidden.
**Per-criterion evidence**: each matched essential condition needs a verified
verbatim span, tagged `criterion_id` or `supports`. `criterion_evidence` and
`unsupported_criteria` show what is supported. **Key paper**: all essential
matches + no violated/unknown + verified evidence + effect + design match +
time not outside + label core/direct + formal version if available.
**Conflict-preserving clustering**: `all_values`, `canonical_value`,
`conflicting_fields`, `variants`, `duplicate_type`, `review_question`.
**Recall audit**: `query_trace`, BM25 title/abstract/full-text, matching
channels, keyword-trap checks, `missed_by_keyword_but_retained`,
`keyword_match_but_rejected`; lexical matching never hard-drops a record.
**Change records**: `change_records`, `auto_filled`, `auto_degraded`, `conflicts`,
`review_questions`, `uncertainties`, `warnings`, `status`.

Tie-breakers: score, tier, essential criteria matched, evidence strength, design
fit, newer year, published before preprint, metadata completeness, stable ID.
Equal scores share a `tie_group`; the final order is unique. `top_k` has exactly
k; `top_k_expanded` separately lists boundary ties.

`config/weights.json` provides `balanced`, `evidence_first`, and
`conservative_review` profiles; `key_paper_bonus`, `vector_weights`, tier,
criteria, evidence, design, recency, completeness and k are editable. Select
with `--profile NAME` or `WEEKLY_SKILL_PROFILE`. `config/taxonomy.json` owns
label names/mappings and review thresholds.

`config/weights.json` provides `balanced`, `evidence_first`, and
`conservative_review` profiles; select with `--profile NAME` or
`WEEKLY_SKILL_PROFILE`. `config/taxonomy.json` owns label names/mappings and
review thresholds.

## 8. Synthetic benchmark and ablations

```bash
python3 scripts/evaluate.py --out examples/evaluation.json \
  --markdown examples/evaluation.md
```

The benchmark contains three fictitious cases under `examples/benchmark/`:
title traps, preprint/published + missing metadata, and duplicate exports +
conflicts/retraction. It compares:
- **naive title-keyword baseline** (the failure mode the task describes);
- **skill auto fallback** (end-to-end);
- **skill with gold labels** (ranking quality isolated from labeling);
- **no-deduplication ablation**;
- **input-order stability** (Kendall tau, top-k Jaccard, key-paper rank);
- **weight profiles**.

Current synthetic results (mean over 3 cases, not official organizer scores):

| Condition | P@k | Unique P@k | nDCG@k | Recall@k | Key-paper rank |
|---|---|---|---|---|---|
| Naive title-keyword baseline | 0.222 | 0.222 | 0.255 | 0.222 | 3.667 |
| Skill (auto fallback) | 0.417 | 0.417 | 0.973 | 1.000 | 1.000 |
| Skill (gold labels) | 0.417 | 0.417 | 1.000 | 1.000 | 1.000 |

The numbers are regenerated by `evaluate.py`; the markdown includes per-case
tables, label accuracy, duplicate counts, review sizes, and the no-dedup
ablation. These are synthetic and must not be presented as official benchmark
results.

## 9. Failure handling

- **Empty candidate set** — `status: empty`, no invented records.
- **Missing abstract/year** — `pending` + review question + uncertainty.
- **Conflicting criteria** — `pending`, explicit conflict note; explicit
  exclusion outranks a vague inclusion.
- **Unreadable/malformed case** — `status: error`/`partial`, exact error, any
  processed records preserved.
- **Unverifiable quote** — dropped and logged; affected result becomes
  `partial`.
- **Unknown `output_contract` field** — present as `null` + warning; the agent
  fills it from the canonical block; `contract_view` still mirrors the schema.
- **Auto-filled judgment** — marked `provisional`/`auto_generated`, listed in
  `auto_filled`, and forces `status: partial`.
- **PDF extraction failure** — warning + `pending`, never filename-based
  fabrication.
- **No network needed** — never claim live-database recall or fabricated human
  review.

## 10. Files, versions, maintenance

```
SKILL.md                     skill entry point and workflow
README.md                    this usage/method guide
SUBMISSION.md                challenge submission notes (好任务/好作品/好效果)
CHANGELOG.md                 version history
LICENSE                      MIT license for the code/text
config/taxonomy.json         label mappings, aliases, review thresholds
config/weights.json          transparent scoring weights and profiles
scripts/screen.py            prepare/assemble/run/check/finalize/selftest
scripts/auto_judge.py        conservative provisional fallback
scripts/contract_adapter.py  nested output_contract mapping/validation
scripts/conflicts.py         conflict detection and label-consistency rules
scripts/pdf_ingest.py        optional PDF/OCR ingestion
scripts/evaluate.py          synthetic benchmark, baseline and ablations
scripts/skill_config.py      config loader
scripts/README.md            script-level usage and failure behavior
references/rubric.md         expanded eligibility/conflict/evidence rules
references/output-schema.md  result.json fields and contract mapping
references/checklist.md      pre-submission self-check
examples/                    synthetic interface example + benchmark + evaluation
docs/case_study.md           synthetic end-to-end decision record
```

Dependencies: Python 3.8+ standard library only. PDF ingestion optionally uses
preinstalled `pdftotext`/`pdftoppm`/`tesseract`. No installation, model key, or
network. Maintenance: re-run `selftest` and `evaluate.py` after edits; re-run
`check`/`finalize` after editing a judgment. The skill is deterministic for
fixed inputs and judgments. Scope limits: supplied snapshot only, title/
abstract/full-text evidence only, no live database access and no invented human
review.
