# screen.py

Version 1.0.0. Python 3.8+ standard library only. No network access, no
third-party packages, no model calls. Source: authored for this skill; the
algorithm and weights are documented in `../SKILL.md` and
`../references/rubric.md`.

## Install / path

The script is plain Python; copy it with the skill directory. At evaluation time
the skill is expected at `/skills/weekly-skill`, so the canonical path is:

```bash
python3 /skills/weekly-skill/scripts/screen.py --help
```

If the skill is mounted elsewhere, use the absolute path to this file. No
`pip install` is required.

## Commands

### prepare

```bash
python3 screen.py prepare \
  --case /input/case.json \
  --input-dir /input \
  --workdir /app/work
```

Reads the case JSON and any referenced/adjacent JSON, JSONL, CSV, or TSV
exports. Normalizes bibliographic aliases, assigns stable record IDs, clusters
duplicates and preprint/published versions, extracts criteria and the research
question, emits a worklist, a human-readable summary, and a judgments template.

Outputs under `--workdir`:
- `worklist.json` — clusters, all records, criteria, output_contract, k, warnings;
- `judgments_template.json` — one row per cluster to fill in;
- `worklist.md` — compact human view.

### assemble

```bash
python3 screen.py assemble \
  --case /input/case.json \
  --worklist /app/work/worklist.json \
  --judgments /app/work/judgments.json \
  --out /app/output/result.json \
  --report /app/output/report.md
```

Verifies every evidence quote against supplied title/abstract text, drops
unverifiable quotes with a warning, computes the documented score, ranks with
deterministic tie-breakers, enforces full record coverage, and writes
`result.json`. Missing judgments become `pending`, never a guessed label.
`--k N` overrides the case's k.

The judgments file is either a list or an object with a `judgments` list. Each
item needs `cluster_id` and `label`; the other fields are strongly recommended
(see `../references/output-schema.md` and the template).

### check

```bash
python3 screen.py check --case /input/case.json --input-dir /input \
  --result /app/output/result.json
```

Reads only; prints `PASS`/`FAIL` with concrete problems: coverage mismatch,
rank sequence/score order, non-ranked labels in the ranking, unverified
evidence, missing reasons, missing output_contract fields, absent method block.
Exit code 1 on failure.

### selftest

```bash
python3 screen.py selftest
```

Rebuilds the bundled synthetic example, asserts 7 records -> 5 clusters, checks
that the core RCT ranks first, the keyword-trap record is excluded, the
missing-abstract record is pending, the empty case returns `empty`, and an
all-tie case gets unique ranks plus top-k boundary expansion. Also writes
`../examples/example_result.json`.

## Failure behavior

- Unreadable case file: discovery warning, empty worklist, `status: empty`
  unless a partial result can be assembled; the agent must report the error.
- Missing abstract/year: no exclusion by default; the record is pending with an
  uncertainty entry when the judgment says so.
- Unverifiable quote: dropped and logged; result status becomes `partial` if a
  judgment was affected.
- Unknown output_contract field: set to `null` with a warning; the agent must
  fill it from the canonical block.
- No candidate records: `status: empty`, empty ranked list, no fabrication.

## Limits

The script does not read PDFs or full text and does not call databases. It
verifies quotes only against the supplied title/abstract (and any abstract
fields found in the case file). Semantic relevance judgments are made by the
executing agent using the rubric; the script makes them auditable and
reproducible, not automatic.
