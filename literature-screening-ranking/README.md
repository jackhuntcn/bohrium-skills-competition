# weekly-skill — evidence-grounded literature screening and ranking

Version 1.0.0. Text-only skill package: `SKILL.md`, one Python 3.8+ standard
library script, reference rubrics, and a synthetic interface example. It adds
no network dependency, no binary assets, and no prepared answers.

## 1. Problem and scope

A literature search routinely returns a long candidate list in which title
keywords are a poor proxy for relevance. The skill addresses four concrete
failures:

1. **Keyword traps** — a title contains the topic word but the object/population,
   design, outcome, or time range is wrong.
2. **Unstable ordering** — reviews, preprints, and primary studies are mixed;
   versions of one paper are counted twice; key evidence sits deep in the list.
3. **Opaque screening** — no one can see why a record was kept, held, or
   excluded, so the result is not auditable.
4. **Unhandled uncertainty** — missing abstracts/metadata and conflicting copies
   are silently forced into a label.

The output is a per-case screening package with a complete candidate audit,
layered labels, a deterministic priority order, a review queue, and verbatim
evidence for every decision. It is a finite-snapshot screening aid, not a live
database search and not a substitute for human eligibility review.

## 2. Inputs

At evaluation time the harness provides:
- `/input/case.json` — research question, criteria/constraints, candidate
  records (possibly via referenced JSON/JSONL/CSV/TSV search exports), `k`, and
  the `output_contract` for that case;
- `/input/task.md` — the case brief;
- optional referenced files and PDFs; `environment/resources.yaml` lists
  preinstalled tools.

The candidate reader normalizes common bibliographic aliases (title/abstract/
full text, DOI, year, authors, venue, source, publication type, version) and
keeps every raw record ID and source locator. JSON/JSONL/CSV/TSV exports are
read directly; if papers arrive as PDFs, extract the actual text with the
provided PDF/OCR tools, store it as `full_text` with a page locator, and never
use a filename or domain label as evidence. Failed extraction becomes `pending`
with an honest `partial` status.

## 3. Outputs

`/app/output/result.json` (plus optional `/app/output/report.md`) contains:
- `case_id`, `status` (`ok`/`partial`/`empty`/`error`), research question and
  criteria;
- `summary` counts, `k`, top-k, coverage and merged-record counts;
- `ranked_results` with rank, score, score breakdown, label, matched/violated
  criteria, verbatim evidence, rationale, confidence, and provenance;
- `review_queue` with the precise unresolved question and missing item;
- `excluded` with exclusion evidence/reasons;
- `candidates` — one audit row for **every** input record, including duplicates;
- `duplicate_clusters`, `evidence_log`, `uncertainties`, `warnings`, `method`;
- every field named by the case's `output_contract`, under its original name.
  Common aliases (`relevance_label`/`label`, `reason`/`rationale`,
  `paper_id`/`id`) are included for downstream consumers.

See `references/output-schema.md` for the full shape.

## 4. Quick start

```bash
# 1) Prepare: normalize, deduplicate, cluster, and build a worklist.
python3 /skills/weekly-skill/scripts/screen.py prepare \
  --case /input/case.json --input-dir /input --workdir /app/work

# 2) Read /app/work/worklist.json + worklist.md. Fill one judgment per cluster
#    in /app/work/judgments.json (copy the template). Quote the supplied text
#    verbatim; set label/confidence/needs_human honestly.
cp /app/work/judgments_template.json /app/work/judgments.json

# 3) Assemble: verify quotes, score, rank, enforce coverage, honor contract.
python3 /skills/weekly-skill/scripts/screen.py assemble \
  --case /input/case.json \
  --worklist /app/work/worklist.json \
  --judgments /app/work/judgments.json \
  --out /app/output/result.json \
  --report /app/output/report.md

# 4) Self-check before finishing.
python3 /skills/weekly-skill/scripts/screen.py check \
  --case /input/case.json --input-dir /input --result /app/output/result.json
```

If `/app/output/result.json` exists early with a partial status, improve it
incrementally; do not overwrite an honest partial result with an invented
complete one.

## 5. Judgment labels

| Label | Use | Ranked |
|---|---|---|
| `core` | All essential criteria + strongest eligible evidence for the question. | yes |
| `direct` | All essential criteria, directly relevant, less direct evidence. | yes |
| `partial` | Some criteria; indirect population/outcome/design but useful. | yes |
| `background` | Background/review/method reference, not direct evidence. | low |
| `pending` | Missing/conflicting information; needs a human. | review queue |
| `exclude` | Clear failure of an essential criterion or explicit exclusion. | no |

Missing abstract/year does **not** justify exclusion by itself; it becomes
`pending` unless the title alone clearly fails. Keyword-trap checks (object,
population, design, outcome, time, version) are mandatory and recorded in the
rationale. Evidence must be a verbatim span of the supplied title/abstract;
the assembler verifies and corrects/drops unverifiable quotes.

## 6. Duplicate and conflict handling

- Exact DOI, identical normalized title with author/year support, or
  near-identical title with abstract/author corroboration -> one cluster.
- Preprint + published version -> one study, published preferred as canonical,
  both IDs retained.
- Multiple reports of one study -> merge only when identity is clear; otherwise
  keep separate and mark `related_report` for review.
- Conflicting copies/labels -> canonical decision + conflict note + review flag;
  never silently pick the convenient copy.
- Synthetic duplicate exports/conflicting-opinion fixtures are processed as
  input and labeled as fixtures, not treated as expected answers.

## 7. Scoring and tie-breaking

Scores are bounded to 100: relevance tier 45/38/24/10; essential criteria
4 each (cap 20); evidence specificity 12/8/6/2; design fit 12/8/4/2/0; time
window 6/2/0; metadata completeness 1 per key field (cap 5). The tier dominates;
recency never outranks relevance. Tie-breakers: score, tier, essential criteria
matched, evidence strength, design fit, newer year, published before preprint,
metadata completeness, stable ID. Equal scores share a `tie_group`; the final
order is unique. `top_k` returns exactly k items; if a tie straddles the k
boundary, `top_k_expanded` lists the whole tie group and the expansion is
reported.

## 8. Failure handling

- **Empty candidate set** — `status: empty`, no invented records.
- **Missing abstract/year** — `pending` + review question + uncertainty.
- **Conflicting criteria** — `pending`, explicit conflict note; explicit
  exclusion outranks a vague inclusion.
- **Unreadable/malformed case** — `status: error`/`partial`, exact error, any
  processed records preserved.
- **Unverifiable quote** — dropped and logged; affected result becomes
  `partial`.
- **Unknown `output_contract` field** — present as `null` + warning; the agent
  fills it manually from the canonical block.
- **No network needed** — never claim live-database recall or fabricated human
  review.

## 9. Minimal example

`examples/` contains a **synthetic, explicitly labeled** case, judgments, and
output. The papers are fictitious and are not a formal test answer.

```bash
python3 scripts/screen.py prepare \
  --case examples/example_case.json --workdir /tmp/example-work
python3 scripts/screen.py assemble \
  --case examples/example_case.json \
  --worklist /tmp/example-work/worklist.json \
  --judgments examples/example_judgments.json \
  --out /tmp/example-work/result.json
python3 scripts/screen.py check \
  --case examples/example_case.json --result /tmp/example-work/result.json
```

Expected: 7 records -> 5 clusters (preprint + published + duplicate export
merged), core RCT first, mouse-model keyword trap excluded, missing-abstract
record pending, `PASS` from `check`. See `examples/README.md` and
`examples/example_result.json`.

## 10. Files, versions, maintenance

```
SKILL.md                     skill entry point and workflow
README.md                    this usage/method guide
SUBMISSION.md                challenge submission notes (好任务/好作品/好效果)
scripts/screen.py            prepare / assemble / check / selftest (v1.0.0)
scripts/README.md            script-level usage and failure behavior
references/rubric.md         expanded eligibility/conflict/evidence rules
references/output-schema.md  result.json fields and output_contract mapping
references/checklist.md      pre-submission self-check
examples/                    synthetic input, judgments, output, README
```

Dependencies: Python 3.8+ standard library only (`json`, `csv`, `re`, `difflib`,
`hashlib`, `unicodedata`, `pathlib`, `argparse`, `tempfile`). No installation,
no model key, no network. Maintenance: re-run `selftest` after editing the
script; re-run `check` after editing a judgment. The skill is deterministic for
fixed inputs and judgments. Scope limits: supplied snapshot only, title/abstract
evidence only, no PDF/full-text parsing and no live database access.
