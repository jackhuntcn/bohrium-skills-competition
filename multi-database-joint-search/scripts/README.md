# Scripts (challenge-5c918ff0, v1.0.0)

Python 3.8+ standard library only. Optional PDF ingestion uses preinstalled
`pdftotext` / `pdftoppm` / `tesseract` when available. No network, model keys,
or credentials are required.

## Main entry point

```bash
python3 /skills/weekly-skill/scripts/multi_search.py run \
  --case /input/case.json --input-dir /input \
  --workdir /app/work --out /app/output/result.json \
  --report /app/output/report.md --pdf auto
```

### multi_search.py

Commands:
- `run`: prepare → optional judgments/auto-fill → screen assemble → union
  build → contract adapt → check. Writes `worklist.json`, `worklist_compact.json`,
  `worklist.md`, `judgment_sheet.md`, `judgments_template.json/csv`,
  `judgments_used.json`, `result.json`, optional report.
- `prepare`: discovery/normalization/clustering only; writes a union preview.
- `check`: validates union coverage, provenance, contract view and required
  fields.
- `finalize`: repairs or rebuilds a partial result from the prepared clusters.
- `selftest`: synthetic Crossref + EuropePMC union test.

`run` options: `--extra FILE`, `--pdf auto|on|off`, `--profile NAME`,
`--no-auto`, `--k N`, `--judgments FILE`.

### screen.py

Shared discovery/normalization/clustering/screening engine:
- `prepare`: JSON/JSONL/CSV/TSV/RIS/BibTeX/PDF discovery, canonical records,
  clusters, criteria, worklist/sheet/CSV/compact.
- `assemble`: relevance judgments, evidence verification, scoring, ranking,
  conflicts, contract adaptation.
- `run`: one-command screening path.
- `check`: full screening-result validation.
- `finalize`: repair a screening result.
- `selftest`: engine regression tests (uses temp files by default).

### Supporting modules

- `auto_judge.py`: conservative provisional judgments.
- `conflicts.py`: conflict detection and label consistency.
- `contract_adapter.py`: recursive `output_contract` mapping.
- `pdf_ingest.py`: PDF/OCR text ingestion with page locators.
- `evaluate.py`: synthetic union benchmark (clustering, coverage, provenance,
  no-dedup ablation, input-order stability).
- `skill_config.py`: loads `config/` taxonomy/weights.

## Failure behavior

- Missing/malformed source files: warning + gap; continue with readable sources.
- Empty record set: `empty` result with explicit gaps.
- PDF extraction failure: warning + pending record field; never filename metadata.
- Identifier conflicts: keep variants and a review question.
- Unresolvable contract field: `null` + warning in `contract_view`; the Agent
  fills it from canonical data.

## Limits

The union is computed only from supplied snapshot material. BM25/lexical hints
never drop a record. No live remote coverage, global novelty, or fabricated
full-text/citation status is claimed.
