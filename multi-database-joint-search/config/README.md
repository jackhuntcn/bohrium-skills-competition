# Configuration

`screen.py` loads these files from this directory (or
`WEEKLY_SKILL_CONFIG_DIR`) and falls back to built-in defaults if a file is
missing.

## taxonomy.json

- `labels`: layered label -> `zh`, `decision`, `relevance_class`,
  `evidence_role`, `ranked`, `tier`.
- `aliases`: accepted input aliases (English/Chinese) for each label.
- `review_rules`: pending labels, confidence threshold for automatic review,
  whether a ranked label is downgraded on a violated/unknown essential
  criterion, and whether `core/direct` require abstract/full text.

The default mapping aligns with the task's vocabulary:

| Label | decision | relevance_class | evidence_role |
|---|---|---|---|
| core | keep | direct | core_evidence |
| direct | keep | direct | core_evidence |
| partial | keep | indirect | method_reference |
| background | keep | indirect | background |
| pending | review | unclear | none |
| exclude | exclude | irrelevant | none |

## weights.json

- `tier_points`: relevance-tier points.
- `criteria_per_essential_match` / `criteria_cap`: criterion coverage points.
- `evidence_points`: effect/method/population/title-only/none.
- `design_points`: match/acceptable/weaker/unclear/mismatch.
- `recency_points`: inside/unknown/outside/no-range.
- `completeness_fields` / `completeness_cap`: metadata completeness.
- `tie_breakers`: documented deterministic order.
- `profiles`: `balanced`, `evidence_first`, `conservative_review` overrides.

Select a profile at runtime:

```bash
python3 scripts/screen.py run --profile evidence_first ...
python3 scripts/evaluate.py   # compares all profiles on the synthetic benchmark
```

Weights are an ordering device, not a probability. Keep the tier dominant;
recency must not outrank relevance.
