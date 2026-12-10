# Synthetic benchmark (not an official score)

Generated: 2026-12-10T10:43:41Z

All cases under `examples/benchmark/` are fictitious and explicitly labeled synthetic. They exercise the failure modes named in the task (title traps, versions, missing metadata, conflicts, retractions). They are not organizer cases and the numbers below are not official benchmark results.

## Summary (mean over 3 synthetic cases)

| Condition | P@k | Unique P@k | nDCG@k | Recall@k | Key-paper rank | Review queue |
|---|---|---|---|---|---|---|
| Naive title-keyword baseline | 0.222 | 0.222 | 0.255 | 0.222 | 3.667 | None |
| Skill (auto fallback) | 0.417 | 0.417 | 0.973 | 1.0 | 1.0 | 3.667 |
| Skill (gold labels, ranking only) | 0.417 | 0.417 | 1.0 | 1.0 | 1.0 | 2.333 |

## BENCH01-basic-traps

- records: 8 -> clusters: 6; gold relevant clusters: 1; k=3

| Condition | P@k | Unique P@k | nDCG | R@k | Key rank | Duplicates in top-k | Review |
|---|---|---|---|---|---|---|---|
| Title baseline | 0.0 | 0.0 | 0.0 | 0.0 | 4 | 0 | - |
| Skill auto | 0.333 | 0.333 | 1.0 | 1.0 | 1 | 0 | 3 |
| Skill gold labels | 0.333 | 0.333 | 1.0 | 1.0 | 1 | 0 | 2 |

No-dedup ablation (auto): P@k=0.667, unique P@k=0.333, R@k=0.667, duplicates in top-k=1, merged=0

Weight profiles (gold labels): balanced P@k=0.333 R@k=1.0; evidence_first P@k=0.333 R@k=1.0; conservative_review P@k=0.333 R@k=1.0

## BENCH02-versions-missing

- records: 9 -> clusters: 8; gold relevant clusters: 2; k=3

| Condition | P@k | Unique P@k | nDCG | R@k | Key rank | Duplicates in top-k | Review |
|---|---|---|---|---|---|---|---|
| Title baseline | 0.667 | 0.667 | 0.765 | 0.667 | 1 | 0 | - |
| Skill auto | 0.667 | 0.667 | 0.92 | 1.0 | 1 | 0 | 4 |
| Skill gold labels | 0.667 | 0.667 | 1.0 | 1.0 | 1 | 0 | 3 |

No-dedup ablation (auto): P@k=0.667, unique P@k=0.667, R@k=0.667, duplicates in top-k=0, merged=0

Weight profiles (gold labels): balanced P@k=0.667 R@k=1.0; evidence_first P@k=0.667 R@k=1.0; conservative_review P@k=0.667 R@k=1.0

## BENCH09-duplicates-conflicts

- records: 10 -> clusters: 7; gold relevant clusters: 1; k=4

| Condition | P@k | Unique P@k | nDCG | R@k | Key rank | Duplicates in top-k | Review |
|---|---|---|---|---|---|---|---|
| Title baseline | 0.0 | 0.0 | 0.0 | 0.0 | 6 | 0 | - |
| Skill auto | 0.25 | 0.25 | 1.0 | 1.0 | 1 | 0 | 4 |
| Skill gold labels | 0.25 | 0.25 | 1.0 | 1.0 | 1 | 0 | 2 |

No-dedup ablation (auto): P@k=1.0, unique P@k=0.5, R@k=1.0, duplicates in top-k=2, merged=0

Weight profiles (gold labels): balanced P@k=0.25 R@k=1.0; evidence_first P@k=0.25 R@k=1.0; conservative_review P@k=0.25 R@k=1.0

## Interpretation

- The title-only baseline is intentionally naive; it shows the failure mode the task describes.
- `Skill (gold labels)` isolates ranking quality from labeling quality; `Skill (auto fallback)` is the honest end-to-end fallback when the Agent leaves judgments blank.
- The no-dedup ablation shows how duplicate exports inflate the candidate set and top-k.
- Re-run: `python3 scripts/evaluate.py --out examples/evaluation.json --markdown examples/evaluation.md`.
