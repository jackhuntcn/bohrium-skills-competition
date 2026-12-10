# Scripts (v3.0.0)

Python 3.8+ standard library only. No network, no model keys, no third-party
packages. Optional PDF ingestion calls preinstalled `pdftotext`, `pdftoppm` and
`tesseract` when available.

## Files

- `screen.py` — main engine: `prepare`, `assemble`, `run`, `check`, `finalize`,
  `selftest`. v3 adds hard eligibility, per-criterion evidence,
  `relevance_vector`, key-paper scoring, conflict-preserving clusters,
  `recall_audit`, `query_trace`, `change_records`.
- `auto_judge.py` — conservative provisional fallback judgments.
- `contract_adapter.py` — nested `output_contract` mapping and validation.
- `conflicts.py` — automatic conflict detection and label consistency.
- `pdf_ingest.py` — optional PDF/OCR ingestion with page locators.
- `evaluate.py` — synthetic benchmark, title-keyword baseline, ablations.
- `skill_config.py` — loads `../config/weights.json` and `taxonomy.json`.

## Canonical invocation

```bash
python3 /skills/weekly-skill/scripts/screen.py run \
  --case /input/case.json --input-dir /input \
  --workdir /app/work --out /app/output/result.json \
  --report /app/output/report.md --pdf auto
```

### run

One command: prepare (JSON/JSONL/CSV/TSV references, optional PDFs), write
worklist/judgment-sheet/JSON+CSV templates/compact worklist, load an existing
`judgments.json` if present, auto-fill missing clusters conservatively, assemble
and rank, honor the output contract, write `result.json`/`report.md`, and run the
self-check. Auto-filled judgments are marked `provisional`, listed in
`auto_filled`, and force `status: partial`. `--no-auto` keeps missing judgments
as `pending`.

### prepare

```bash
python3 screen.py prepare --case /input/case.json --input-dir /input \
  --workdir /app/work --pdf auto
```

Outputs: `worklist.json`, `worklist_compact.json`, `worklist.md`,
`judgment_sheet.md`, `judgments_template.json`, `judgments_template.csv`.
`--extra FILE` reads additional JSON/JSONL/CSV/TSV records. `--pdf auto|on|off`
controls PDF ingestion: `auto` ingests PDFs only when no JSON records are found.

### assemble

```bash
python3 screen.py assemble --case /input/case.json \
  --worklist /app/work/worklist.json --judgments /app/work/judgments.json \
  --out /app/output/result.json --report /app/output/report.md
```

Verifies every evidence quote against supplied title/abstract/full text, drops
unverifiable quotes with a warning, computes transparent scores, ranks with
deterministic tie-breakers, enforces full record coverage, detects conflicts,
and writes `result.json` with a nested `contract_view`. Missing judgments are
auto-filled unless `--strict-missing` is passed. `--k N` overrides the case k;
`--profile balanced|evidence_first|conservative_review` selects weights.

Judgments can be JSON (list or `{"judgments": [...]}`) or CSV. Each item needs
`cluster_id` and `label`; see `judgments_template.csv` and
`../references/output-schema.md`.

### check

```bash
python3 screen.py check --case /input/case.json --input-dir /input \
  --result /app/output/result.json
```

Read-only. Prints `PASS`/`FAIL` with coverage, rank/score order, taxonomy fields,
evidence verification, decision reasons, conflicts, contract view, auto-fill
status and method block. Exit code 1 on failure.

### finalize

```bash
python3 screen.py finalize --case /input/case.json \
  --result /app/output/result.json --input-dir /input
```

Repairs a partial or hand-written result: fills `case_id`, scope, summary, k,
top-k, taxonomy, method, conflicts, candidate audit, and pending review items;
re-applies the contract view; runs `check`. It cannot invent semantic labels and
marks reconstructed items provisional/partial.

### selftest

```bash
python3 screen.py selftest
```

Rebuilds the synthetic example and asserts: 7 records -> 5 clusters; preprint +
published + duplicate export merge; core RCT first; keyword-trap excluded;
missing-abstract pending; empty case; all-tie ranking and k-boundary expansion;
taxonomy/contract/conflict fields; auto fallback coverage; label/evidence
downgrade; preprint-prefix + PMID merge; nested contract view. Also writes
`../examples/example_result.json`.

## evaluate.py

```bash
python3 evaluate.py --out ../examples/evaluation.json \
  --markdown ../examples/evaluation.md
```

Runs the three synthetic benchmark cases and compares a title-keyword baseline,
auto fallback, gold-label ranking, no-dedup ablation, and weight profiles.
Reports precision@k, unique-study precision@k, recall@k, key-paper rank, label
accuracy, duplicate extras, review queue and coverage. Synthetic only; never
claim these as official organizer scores.

## Failure behavior

- Unreadable case file: warning, empty worklist, honest `empty`/`error`; `run`
  writes an error artifact with the exact message.
- Missing abstract/year: no exclusion by default; pending/review when the
  judgment says the decision depends on it.
- Unverifiable quote: dropped and logged; the affected result becomes `partial`.
- Unknown `output_contract` field: `null` + warning and a best-effort
  `contract_view`; the Agent fills it from the canonical block.
- No candidate records: `status: empty`, empty ranked list, no fabrication.
- PDF extraction failure: warning + pending; never fall back to the filename.
- Auto-filled judgments: explicitly marked; `status: partial`.

## Limits

The scripts do not read live databases or claim global recall. They verify
quotes only against supplied title/abstract/full text. Semantic relevance
judgments are made by the executing Agent using the rubric; the scripts make them
auditable, consistent and reproducible.
