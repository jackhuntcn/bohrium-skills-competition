# weekly-skill — multi-source literature union (v1.0.0)

Text-only skill package for turning Crossref, EuropePMC, PubMed, publisher and
local-import responses into one deduplicated, field-complete, traceable union
set. No live database access, no binary assets, and no prepared official answers.

## Quick start

```bash
python3 /skills/weekly-skill/scripts/multi_search.py run \
  --case /input/case.json --input-dir /input \
  --workdir /app/work --out /app/output/result.json \
  --report /app/output/report.md --pdf auto

python3 /skills/weekly-skill/scripts/multi_search.py check \
  --case /input/case.json --input-dir /input --result /app/output/result.json
```

`run` discovers every supplied record (nested JSON, JSONL, CSV/TSV, RIS,
BibTeX, optional PDF), normalizes fields, clusters duplicates/versions, merges
fields by source priority, preserves conflicts, builds coverage and a supplied
reference graph, and writes an auditable `result.json`. If screening criteria
are present it also applies the layered relevance engine; if time is short it
auto-fills provisional judgments and marks the result `partial`.

## Inputs

- `/input/case.json`: question, sources/queries, criteria (optional), `k`,
  `output_contract`, and source responses. Supported shapes include Crossref
  `message.items`, EuropePMC `resultList.result`, generic `results/records/
  papers`, CSV/TSV exports, RIS/BibTeX files, and PDFs.
- `/input/task.md` and any referenced files.
- `environment/resources.yaml` when present (preinstalled tools only).

No record is invented. A source that is planned but not supplied is reported as
a gap.

## Outputs

`result.json` top level (plus `contract_view` for the exact contract shape):
`case_id`, `status`, `research_question`, `scope`, `summary`, `works`,
`source_records`, `queries`, `query_trace`, `coverage`, `reference_graph`,
`iterations`, `gaps`, `duplicate_clusters`, `recall_audit`, `evidence_log`,
`conflicts`, `change_records`, `uncertainties`, `warnings`, `auto_filled`,
`taxonomy`, `method`, and every `output_contract` field.

Each work includes canonical bibliographic fields, identifiers, sources,
field provenance, duplicate type, conflicting fields/all values/variants,
references, and optional screening.

## Method in brief

1. **Source inventory / query adaptation** — per-source query, syntax, limit/
   pagination status and read count. No mechanical copy-paste query claim.
2. **Normalization** — DOI/PMID/PMCID/trial IDs, authors, journal, dates,
   volume/issue/pages, types, keywords, references; missing ≠ unknown.
3. **Identity resolution** — strong IDs, then normalized title + author + year
   + abstract similarity; preprint/published and reworded-title versions;
   related reports linked, not double-counted.
4. **Field merge** — source-priority rules in `config/fields.json`; keep every
   distinct value and conflict.
5. **Coverage / references** — per-source and field completeness, supplied
   reference graph, one explicit supplied-reference iteration; no live claim.
6. **Optional screening** — hard eligibility, per-criterion evidence, layered
   labels, deterministic ranking when criteria are supplied.

See `references/field-map.md` for schemas, `references/output-schema.md` for the
result shape, and `references/rubric.md` for decision rules.

## Synthetic benchmark

```bash
python3 scripts/evaluate.py --out examples/evaluation.json \
  --markdown examples/evaluation.md
```

Three fictitious cases compare naive concatenation, the skill auto path,
gold-label screening, a no-dedup ablation, and input-order stability. Current
synthetic mean (not official scores): skill pairwise F1 1.000, B-cubed F1 1.000,
provenance 1.000, duplicate extras resolved by merging (see
`examples/evaluation.md` for per-case tables).

## Failure handling

Missing/empty/malformed/rate-limited sources, absent identifiers, missing
abstracts, identifier conflicts, encoding problems, retractions and permission
errors are reported in `queries`, `coverage`, `gaps`, `conflicts`, and
`uncertainties`. The union continues with the sources that did respond.
Auto-filled judgments are provisional and force `partial`.

## Files

```
SKILL.md
README.md
SUBMISSION.md
CHANGELOG.md
LICENSE
config/fields.json
config/taxonomy.json
config/weights.json
config/README.md
scripts/multi_search.py
scripts/screen.py
scripts/auto_judge.py
scripts/conflicts.py
scripts/contract_adapter.py
scripts/pdf_ingest.py
scripts/evaluate.py
scripts/skill_config.py
references/field-map.md
references/output-schema.md
references/rubric.md
references/checklist.md
examples/example_case.json
examples/example_result.json
examples/benchmark/
examples/evaluation.json
examples/evaluation.md
docs/case_study.md
```

Dependencies: Python 3.8+ standard library; optional `pdftotext`, `pdftoppm`,
`tesseract`. No network, model key, or credentials required.
