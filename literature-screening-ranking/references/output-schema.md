# result.json schema and output_contract mapping (v3.0.0)

`result.json` is the primary deliverable. It always includes `case_id`, the
case's `output_contract`, a nested `contract_view` mirroring the contract shape,
a rich canonical screening block, and common aliases so downstream readers do
not have to reverse-engineer the shape.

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
    "records_input": 0, "clusters": 0,
    "core": 0, "direct": 0, "partial": 0, "background": 0,
    "pending": 0, "excluded": 0, "ranked": 0,
    "k": 10, "top_k_returned": 0, "top_k_expanded": 0,
    "top_k_boundary_expanded": false,
    "auto_filled": 0, "conflicts": 0,
    "relevance_classes": {"direct": 0, "indirect": 0, "irrelevant": 0,
                          "unclear": 0},
    "evidence_roles": {"core_evidence": 0, "method_reference": 0,
                       "background": 0, "none": 0},
    "duplicate_clusters": 0, "records_merged": 0,
    "coverage_complete": true
  },
  "k": 10,
  "ranked_results": [RankedItem],
  "top_k": [RankedItem],
  "top_k_results": [RankedItem],
  "top_k_expanded": [RankedItem],
  "review_queue": [ReviewItem],
  "excluded": [ExcludedItem],
  "candidates": [CandidateAudit],
  "duplicate_clusters": [DuplicateCluster],
  "evidence_log": [EvidenceRecord],
  "conflicts": [Conflict],
  "change_records": [ChangeRecord],
  "recall_audit": [RecallAudit],
  "query_trace": {"query_variants": [], "matching_channels": [],
                  "hard_prefilter": false},
  "uncertainties": ["string"],
  "warnings": ["string"],
  "auto_filled": ["cluster-id"],
  "taxonomy": {"version": "3.0.0", "labels": {}},
  "method": {
    "name": "evidence-grounded-screening",
    "version": "3.0.0",
    "pipeline": ["prepare", "judge", "assemble", "check"],
    "weights": {"active_profile": "balanced", "tier": {}, "evidence": {}},
    "tie_breakers": ["score", "tier", "essential_criteria", "evidence",
                     "design", "year", "published_over_preprint",
                     "completeness", "stable_id"],
    "generated_by": "weekly-skill/scripts/screen.py"
  },
  "output_contract": {},
  "contract_view": {},
  "output_contract_resolved": true,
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
    "design": 12, "recency": 6, "completeness": 5,
    "vector": 0, "key_paper": 4
  },
  "raw_score": 96,
  "relevance_label": "core",
  "label": "core",
  "label_zh": "核心证据",
  "decision": "keep",
  "relevance_class": "direct",
  "evidence_role": "core_evidence",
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
  "pmids": ["..."],
  "trial_ids": ["NCT..."],
  "sources": ["PubMed", "Scopus"],
  "matched_criteria": ["I1", "I2"],
  "violated_criteria": [],
  "unknown_criteria": [],
  "criterion_status": {"I1": "matched", "I2": "matched"},
  "criterion_evidence": [
    {"criterion_id": "I1", "supported": true,
     "evidence": [{"field": "abstract", "quote": "...",
                   "criterion_id": "I1", "supports": ["I1"],
                   "verified": true}]}
  ],
  "unsupported_criteria": [],
  "relevance_vector": {
    "population_match": true, "object_match": true,
    "intervention_match": true, "primary_outcome_match": true,
    "design_match": true, "time_match": true, "confidence": 0.9,
    "evidence_directness": "direct", "sample_size": 420,
    "version_status": "preprint_and_published", "conflict_free": true
  },
  "key_paper": true,
  "evidence": [{"field": "abstract|full_text|title", "quote": "...",
                "record_id": "...", "locator": "file:path#page",
                "verified": true}],
  "reason": "...",
  "rationale": "...",
  "confidence": 0.9,
  "needs_human": false,
  "duplicate_note": "published version preferred; preprint ID kept",
  "related_report": null,
  "conflict_note": null,
  "conflict_flags": [],
  "review_questions": [],
  "provisional": false,
  "auto_generated": false,
  "auto_degraded": false,
  "version_status": "preprint_and_published",
  "possible_related_clusters": ["C00X"],
  "missing_fields": [],
  "provenance": [{"file": "case.json", "path": "candidates[3]",
                  "record_id": "..."}]
}
```

`review_queue` items add `review_reasons`, `provisional_label`, and possibly
`review_questions`. `excluded` items add `exclusion_reasons`.

## CandidateAudit

Every input record, including merged duplicates, appears exactly once:

```json
{
  "record_id": "...",
  "title": "...",
  "year": 2020,
  "doi": "...",
  "source": "...",
  "source_label": "...",
  "publication_type": "...",
  "has_full_text": false,
  "locator": {"file": "...", "path": "...", "record_id": "..."},
  "cluster_id": "C001",
  "is_canonical": true,
  "relevance_label": "core",
  "label": "core",
  "label_zh": "核心证据",
  "decision": "keep",
  "relevance_class": "direct",
  "evidence_role": "core_evidence",
  "duplicate_of": null,
  "version_status": "published | preprint | unknown",
  "missing_fields": [],
  "pmid": "...",
  "trial_ids": []
}
```

## EvidenceRecord

```json
{
  "cluster_id": "C001",
  "paper_id": "...",
  "label": "core",
  "relevance_class": "direct",
  "decision": "keep",
  "evidence": [{"field": "abstract", "quote": "...", "verified": true,
                "record_id": "...", "locator": "..."}]
}
```

## Conflict

```json
{
  "cluster_id": "C001",
  "type": "year_conflict | venue_conflict | author_conflict | abstract_conflict | doi_conflict | version_conflict | label_violates_essential | exclude_matches_essential | criterion_both_matched_and_violated | ranked_without_abstract | unknown_essential | same_title_different_study",
  "severity": "info | low | medium | high",
  "detail": "human-readable description",
  "review_question": "one-line question for the reviewer"
}
```

## ChangeRecord

```json
{
  "type": "auto_filled | warning | merged_duplicate_cluster | conflict | auto_degraded",
  "cluster_id": "C001",
  "detail": "what changed",
  "message": "optional",
  "record_ids": [],
  "reasons": [],
  "conflicting_fields": []
}
```

## RecallAudit

```json
{
  "cluster_id": "C001",
  "label": "core",
  "lexical_criteria_matched": ["I1"],
  "title_only_criteria": [],
  "keyword_trap_warnings": [],
  "keyword_match_but_rejected": false,
  "keyword_match_and_pending": false,
  "missed_by_keyword_but_retained": false,
  "keyword_trap": false,
  "bm25_title": 1.2,
  "bm25_abstract": 3.4,
  "bm25_fulltext": 3.4,
  "matching_channels": ["title", "abstract"],
  "no_hard_prefilter": true
}
```

## DuplicateCluster (v3 conflict-preserving fields)

```json
{
  "cluster_id": "C001",
  "canonical_record_id": "...",
  "record_ids": ["..."],
  "duplicate_type": "duplicate_export | preprint_published | title_duplicate | multi_report_or_duplicate",
  "conflicting_fields": ["abstract", "doi", "year", "venue", "version_status"],
  "all_values": {"year": ["2022", "2023"], "doi": ["..."], "abstract": ["..."]},
  "canonical_value": {"year": 2023, "doi": "...", "venue": "..."},
  "variants": [{"record_id": "...", "title": "...", "year": 2023,
                "venue": "...", "doi": "...", "is_preprint": false,
                "is_published": true, "source": "..."}],
  "review_question": "Which value/version is correct?",
  "reasons": [],
  "possible_related_clusters": []
}
```

## output_contract mapping

The case owns the contract. The adapter supports:
- a list of required field names;
- an object with `required_fields`/`fields`;
- a JSON-Schema-like object with `properties` and local `$ref`s;
- nested arrays/objects (for example `results.items.properties`).

It builds `contract_view` with the same shape, maps common item synonyms
(`paper_id`/`id`, `relevance`/`relevance_label`, `reason`/`rationale`,
`evidence`, `rank`, `score`, `decision`, `relevance_class`, `evidence_role`,
...), copies required top-level names, and validates required/null fields.
Unknown names are set to `null` with a warning so the executing Agent can fill
them from the canonical block. Do not drop or rename original contract fields.

## Status semantics

- `ok`: every cluster judged, coverage complete, no material warnings.
- `partial`: usable but incomplete (auto/provisional judgments, missing
  judgments, dropped quotes, unresolved contract fields, material conflicts).
- `empty`: no candidate records were supplied; ranked lists are empty.
- `error`: the case could not be read or no result could be assembled; include
  the exact error and any partial artifacts.

## Reproducibility

`method`, `score_breakdown`, `taxonomy` and `output_contract` make the run
reproducible. Re-running the same case and judgments must produce the same order
and scores. If the Agent changes a judgment, the change appears in the judgment
file and the new result; the skill never silently rewrites labels except for the
explicit consistency downgrade (`auto_degraded: true`).
