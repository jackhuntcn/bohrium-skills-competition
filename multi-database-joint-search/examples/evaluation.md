# Synthetic multi-source union benchmark

Generated: 2026-12-11T01:55:14Z

All cases under `examples/benchmark/` are fictitious and explicitly labeled synthetic. They exercise the failure modes named in the task (cross-source identity, duplicates and versions, missing fields, conflicts and missing sources). They are not organizer cases and the numbers below are not official benchmark results.

## Summary (mean over 3 synthetic cases)

| Condition | Pairwise F1 | B-cubed F1 | Dup. extras | Provenance | DOI complete | Abstract complete | Authors complete | Review |
|---|---|---|---|---|---|---|---|---|
| Naive concatenation | 0.0 | 0.874 | 2.0 | 0.0 | 0.888 | 0.888 | 0.963 | 0.0 |
| Skill (auto) | 1.0 | 1.0 | 2.0 | 1.0 | 0.897 | 0.855 | 0.958 | 3.667 |
| Skill (gold labels) | 1.0 | 1.0 | 2.0 | 1.0 | 0.897 | 0.855 | 0.958 | 3.0 |

## MULTI-BENCH01-basic

- source records: 8 -> skill clusters: 6; gold clusters: 6

| Condition | Pairwise F1 | B-cubed F1 | works | dup extras | conflicts | review |
|---|---|---|---|---|---|---|
| Naive concat | 0.0 | 0.857 | 8 | 2 | 0 | 0 |
| Skill auto | 1.0 | 1.0 | 6 | 2 | 4 | 3 |
| Skill gold | 1.0 | 1.0 | 6 | 2 | 4 | 2 |

Input-order stability: {"partition_equal": true, "clusters_original": 6, "clusters_shuffled": 6, "partition_jaccard": 1.0}

## MULTI-BENCH02-versions

- source records: 9 -> skill clusters: 8; gold clusters: 8

| Condition | Pairwise F1 | B-cubed F1 | works | dup extras | conflicts | review |
|---|---|---|---|---|---|---|
| Naive concat | 0.0 | 0.941 | 9 | 1 | 0 | 0 |
| Skill auto | 1.0 | 1.0 | 8 | 1 | 4 | 4 |
| Skill gold | 1.0 | 1.0 | 8 | 1 | 4 | 4 |

Input-order stability: {"partition_equal": true, "clusters_original": 8, "clusters_shuffled": 8, "partition_jaccard": 1.0}

## MULTI-BENCH09-conflicts

- source records: 10 -> skill clusters: 7; gold clusters: 7

| Condition | Pairwise F1 | B-cubed F1 | works | dup extras | conflicts | review |
|---|---|---|---|---|---|---|
| Naive concat | 0.0 | 0.824 | 10 | 3 | 0 | 0 |
| Skill auto | 1.0 | 1.0 | 7 | 3 | 6 | 4 |
| Skill gold | 1.0 | 1.0 | 7 | 3 | 6 | 3 |

Input-order stability: {"partition_equal": true, "clusters_original": 7, "clusters_shuffled": 7, "partition_jaccard": 1.0}

## Interpretation

- Naive concatenation counts every source row separately, so duplicate exports inflate `works` and pairwise recall is low.
- The skill merges by identifier/title/version rules and keeps field provenance; gold-label results isolate clustering/merging from labeling quality.
- No-dedup ablation keeps every row separate (`records_merged=0`).
- Re-run: `python3 scripts/evaluate.py --out examples/evaluation.json --markdown examples/evaluation.md`.
