# result.json schema and output_contract mapping

`result.json` is the primary deliverable. It always includes `case_id`, the
case's `output_contract`, a rich canonical screening block, and common aliases
so downstream readers do not have to reverse-engineer the shape.

## Top level

```json
{
  "case_id": "string",
  "status": "ok | partial | empty | error",
  "research_question": "string",
  "scope": {
    "criteria": [{"id": "I1", "type": "inclusion", "text": "...", "essential": true}],
    "time_range": "string or null",
    "source_snapshot": ["file/list identifiers"]
  },
  "summary": {
    "records_input": 0,
    "clusters": 0,
    "core": 0, "direct": 0, "partial": 0, "background": 0,
    "pending": 0, "excluded": 0,
    "ranked": 0, "k": 10, "top_k_returned": 0, "top_k_expanded": 0,
    "top_k_boundary_expanded": false,
    "duplicate_clusters": 0, "records_merged": 0,
    "coverage_complete": true
  },
  "ranked_results": [RankedItem],
  "review_queue": [ReviewItem],
  "excluded": [ExcludedItem],
  "candidates": [CandidateAudit],
  "duplicate_clusters": [DuplicateCluster],
  "evidence_log": [EvidenceRecord],
  "uncertainties": ["string"],
  "warnings": ["string"],
  "method": {
    "name": "evidence-grounded-screening",
    "version": "1.0.0",
    "pipeline": ["prepare", "judge", "assemble", "check"],
    "weights": {"core": 45, "direct": 38, "partial": 24, "background": 10},
    "tie_breakers": ["tier", "essential_criteria", "evidence", "design", "year",
                     "published_over_preprint", "completeness", "stable_id"],
    "generated_by": "weekly-skill/scripts/screen.py"
  },
  "output_contract": {},
  "generated_at": "UTC timestamp"
}
```

## RankedItem

```json
{
  "rank": 1,
  "tie_group": "T1",
  "score": 96,
  "score_breakdown": {
    "tier": 45, "criteria": 16, "evidence": 12,
    "design": 12, "recency": 6, "completeness": 5
  },
  "relevance_label": "core",
  "label": "core",
  "decision": "keep",
  "cluster_id": "C001",
  "paper_id": "record-id",
  "id": "record-id",
  "record_ids": ["record-id", "duplicate-id"],
  "ids": ["record-id", "duplicate-id"],
  "title": "...",
  "authors": ["..."],
  "first_author": "...",
  "year": 2021,
  "venue": "...",
  "doi": "...",
  "sources": ["PubMed", "Scopus"],
  "matched_criteria": ["I1", "I2"],
  "violated_criteria": [],
  "evidence": [{"field": "abstract|full_text|title", "quote": "...",
                "record_id": "...", "locator": "file:path#page", "verified": true}],
  "reason": "...",
  "rationale": "...",
  "confidence": 0.9,
  "needs_human": false,
  "duplicate_note": "published version preferred; preprint ID kept",
  "provenance": [{"file": "case.json", "path": "candidates[3]", "record_id": "..."}],
  "related_report": null,
  "conflict_note": null
}
```

`review_queue` items add `review_reasons` and `provisional_label`.
`excluded` items add `exclusion_reasons`.

## CandidateAudit

Every input record, including merged duplicates, appears exactly once:

```json
{
  "record_id": "...",
  "title": "...",
  "year": 2020,
  "doi": "...",
  "source": "...",
  "locator": {"file": "...", "path": "...", "record_id": "..."},
  "cluster_id": "C001",
  "is_canonical": true,
  "relevance_label": "core",
  "decision": "keep",
  "duplicate_of": null,
  "version_status": "published | preprint | unknown",
  "missing_fields": []
}
```

## output_contract mapping

The case owns the contract. Before writing, read `case.json` and extract the
required field names (`required_fields`, `fields`, a list, or top-level keys of
an object). `result.json` includes each name at the top level. Canonical
synonyms used automatically:

| Contract name examples | Filled from |
|---|---|
| case_id, id | case_id |
| query, question, research_question | research_question |
| results, ranked, ranked_results, ranking, screening_results, screened_papers | ranked_results |
| candidates, all_candidates, records, papers | candidates |
| evidence, evidence_log, sources | evidence_log |
| status | status |
| summary, counts, statistics | summary |
| excluded, exclusions | excluded |
| pending, review, review_queue, uncertain | review_queue |
| duplicates, duplicate_clusters, dedup | duplicate_clusters |
| method, methods, audit, trace | method |
| limitations, uncertainty, uncertainties | uncertainties |

If a required name is unknown, the assembler sets it to `null`, adds a warning,
and keeps the full canonical data under the standard keys. The executing agent
must open the assembled `result.json`, confirm each contract field is
semantically correct, and fill any `null` field manually from the canonical
block. Do not rename or drop original contract fields.

If the contract specifies a per-item shape (nested objects), mirror its keys in
the ranked/excluded/review items or add a `contract_view` object that maps each
required item field to the corresponding canonical field. The rich fields above
already include the most common aliases (`relevance_label`, `label`, `reason`,
`rationale`, `paper_id`, `id`, `rank`, `score`, `evidence`).

## Status semantics

- `ok`: every cluster judged, coverage complete, no material warnings.
- `partial`: output is usable but something is missing (judgment gaps,
  unverifiable quotes, unresolved contract fields, conflicting copies).
- `empty`: no candidate records were supplied; ranked lists are empty.
- `error`: the case could not be read or no result could be assembled; include
  the exact error and any partial artifacts.

## Reproducibility

`method` and `score_breakdown` make the run reproducible. Re-running the same
case and judgments must produce the same order and the same scores. If the
agent changes a judgment, the change appears in the judgment file and the new
result; the skill never silently rewrites labels.
