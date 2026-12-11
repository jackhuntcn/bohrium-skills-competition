# result.json schema and output_contract mapping (multi-source union)

## Top level

```json
{
  "case_id": "string",
  "status": "ok | partial | empty | error | pending_review",
  "research_question": "string",
  "scope": {
    "criteria": [{"id": "I1", "type": "inclusion", "text": "...", "essential": true}],
    "time_range": "string or null",
    "source_snapshot": ["files actually read"]
  },
  "summary": {
    "records_input": 0,
    "works": 0,
    "clusters": 0,
    "records_merged": 0,
    "auto_filled": 0,
    "conflicts": 0,
    "coverage_complete": true,
    "change_records": 0,
    "relevance_classes": {}
  },
  "works": [Work],
  "source_records": [SourceRecord],
  "queries": [Query],
  "query_trace": {
    "research_question": "string",
    "criteria_queries": [],
    "query_variants": [],
    "matching_channels": ["title", "abstract", "full_text", "metadata"],
    "hard_prefilter": false,
    "recall_rule": "screen every supplied record; lexical/BM25 hints never remove candidates"
  },
  "coverage": {
    "sources": [{"source": "Crossref", "source_records": 0,
                 "contributed_works": 0, "unique_to_source_works": 0,
                 "field_present": {}}],
    "fields": {"doi": {"present_works": 0, "total_works": 0, "fraction": 0.0}},
    "identifiers": {"doi": {}, "pmid": {}, "pmcid": {}, "trial_id": {}},
    "single_source_works": 0,
    "multi_source_works": 0
  },
  "reference_graph": {"nodes": [], "edges": [], "edge_count": 0,
                      "internal_edges": 0, "external_references": 0},
  "iterations": [{"round": 1, "method": "supplied references (no live expansion)"}],
  "gaps": [{"type": "missing_identifiers | missing_abstract | source_no_records | field_not_covered",
            "work_id": "W001", "detail": "..."}],
  "duplicate_clusters": [DuplicateCluster],
  "recall_audit": [RecallAudit],
  "evidence_log": [EvidenceRecord],
  "conflicts": [Conflict],
  "change_records": [ChangeRecord],
  "uncertainties": [],
  "warnings": [],
  "auto_filled": [],
  "taxonomy": {"version": "1.0.0", "labels": {}},
  "method": {"name": "multi-source-union", "version": "1.0.0"},
  "output_contract": {},
  "contract_view": {},
  "output_contract_resolved": true,
  "generated_at": "UTC timestamp"
}
```

Optional screening fields from `screen.py` (`ranked_results`, `top_k`,
`review_queue`, `excluded`, `candidates`, `k`, `score_breakdown`,
`relevance_vector`, `key_paper`) are retained when the case provides relevance
criteria. They never replace `works`/`source_records`.

## Work

```json
{
  "work_id": "W001",
  "canonical_record_id": "record-id",
  "record_ids": ["crossref-row", "europepmc-row"],
  "source_record_ids": ["crossref-row", "europepmc-row"],
  "sources": ["Crossref", "EuropePMC"],
  "title": "canonical title",
  "abstract": "canonical abstract (markup stripped)",
  "authors": ["Family Given"],
  "first_author": "Family",
  "year": 2023,
  "published_date": "2023-01-15",
  "venue": "Journal title",
  "journal_abbr": "J. Abbrev.",
  "volume": "1", "issue": "2", "pages": "1-10",
  "publisher": "Publisher",
  "doi": "10.xxxx/xxxx",
  "pmid": "12345678",
  "pmcid": "PMC1234567",
  "pmids": ["12345678"],
  "pmcids": ["PMC1234567"],
  "dois": ["10.xxxx/xxxx"],
  "trial_ids": ["NCT00000000"],
  "publication_type": "journal-article",
  "language": "en",
  "keywords": ["..."],
  "field_provenance": {
    "title": {"value": "...", "source_record_ids": ["..."],
              "all_values": ["..."], "rule": "source_priority>title>completeness"}
  },
  "duplicate_type": "duplicate_export | preprint_published | title_duplicate | multi_report_or_duplicate | single",
  "conflicting_fields": ["abstract", "doi", "year", "venue", "version_status"],
  "all_values": {"year": ["2022", "2023"]},
  "canonical_value": {"year": 2023},
  "variants": [{"record_id": "...", "title": "...", "year": 2023,
                "venue": "...", "doi": "...", "is_preprint": false,
                "is_published": true, "source": "Crossref"}],
  "dedup_reasons": ["shared DOI"],
  "version_status": "published | preprint | preprint_and_published | unknown",
  "possible_related_clusters": [],
  "references": [{"doi": "...", "title": "...", "author": "...",
                  "year": 2020, "venue": "...",
                  "from_record_ids": ["..."]}],
  "reference_count": 1,
  "missing_fields": [],
  "screening": {"label": "core", "decision": "keep",
                "relevance_class": "direct", "evidence_role": "core_evidence",
                "rank": 1, "score": 97, "needs_human": false}
}
```

## SourceRecord

Every normalized input row, exactly once. It keeps
`record_id`, canonical bibliographic fields, `source_system`, `source`,
`locator {file,path}`, `work_id`, `is_canonical` is not used here (that flag
lives on candidates in the screening layer), `references`, `trial_ids`, and
`missing_fields`. The original raw row is used for provenance during assembly
but is not copied wholesale into the final result.

## Query

```json
{
  "source": "Crossref",
  "query": "source-specific query or criterion text",
  "file": "sources/crossref.json",
  "status": "read | planned | missing | empty | malformed | rate_limited | permission_denied",
  "records_read": 12,
  "path": "sources.crossref_response.message.items"
}
```

## Conflict / ChangeRecord / RecallAudit

Conflicts carry `cluster_id`, `type`, `severity`, `detail`, and
`review_question`. Change records carry `type`, optional `cluster_id`,
`detail`/`message`, and duplicate/conflict payloads. Recall audit entries carry
`cluster_id`, `label`, lexical matched criteria, BM25 title/abstract/full-text,
matching channels, `keyword_trap`, `keyword_match_but_rejected`,
`missed_by_keyword_but_retained`, and `no_hard_prefilter: true`.

## Output contract

The adapter supports required-field lists, template objects, and JSON-Schema-like
objects with `properties`, nested arrays/objects and local `$ref`s. It emits a
nested `contract_view`, copies required names to the top level, and validates
required/null/type constraints. Unknown fields become `null` with a warning;
the executing Agent must fill them from canonical data. Do not drop a required
field. Common synonyms: `works`/`results`/`records`, `source_records`/
`candidates`, `queries`, `coverage`, `conflicts`, `gaps`, `status`,
`case_id`, `evidence_log`, `method`, `trace`.
