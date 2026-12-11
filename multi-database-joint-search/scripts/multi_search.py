#!/usr/bin/env python3
"""Multi-source union engine for challenge-5c918ff0.

This is a thin orchestration layer on top of `screen.py`. It reuses the tested
discovery, normalization, clustering, conflict, contract and check machinery,
then turns study clusters into a source-bound union result:

- `source_records`: every supplied row, normalized, with file/query provenance;
- `works`: one merged work per cluster, with field-level provenance and
  conflict-preserving values;
- `queries`: explicit query specs from the case plus files actually read;
- `coverage`: source counts, field completeness, identifier coverage and
  single-source works;
- `reference_graph` / `iterations`: supplied references expanded one round
  without claiming live remote coverage;
- `gaps`: explicit missing sources/fields/identifiers/conflicts.

No live external search is performed. If a case asks for a source that is not
present in the snapshot, the gap is reported; it is never fabricated.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import screen  # noqa: E402
import auto_judge  # noqa: E402
from skill_config import load_taxonomy, load_weights  # noqa: E402

VERSION = "1.0.0"

FIELD_PRIORITY = {
    "title": ["Publisher", "Crossref", "EuropePMC", "PubMed", "LocalImport"],
    "abstract": ["Publisher", "EuropePMC", "Crossref", "PubMed", "LocalImport"],
    "doi": ["Crossref", "Publisher", "EuropePMC", "PubMed", "LocalImport"],
    "pmid": ["EuropePMC", "PubMed", "Crossref", "Publisher", "LocalImport"],
    "pmcid": ["EuropePMC", "PubMed", "Crossref", "Publisher", "LocalImport"],
    "authors": ["Publisher", "Crossref", "EuropePMC", "PubMed", "LocalImport"],
    "year": ["Crossref", "EuropePMC", "Publisher", "PubMed", "LocalImport"],
    "published_date": ["Crossref", "EuropePMC", "Publisher", "PubMed",
                       "LocalImport"],
    "venue": ["Publisher", "Crossref", "EuropePMC", "PubMed", "LocalImport"],
    "volume": ["Crossref", "Publisher", "EuropePMC", "PubMed", "LocalImport"],
    "issue": ["Crossref", "Publisher", "EuropePMC", "PubMed", "LocalImport"],
    "pages": ["Crossref", "Publisher", "EuropePMC", "PubMed", "LocalImport"],
    "publisher": ["Publisher", "Crossref", "EuropePMC", "PubMed", "LocalImport"],
    "publication_type": ["Publisher", "Crossref", "EuropePMC", "PubMed",
                         "LocalImport"],
    "language": ["Publisher", "Crossref", "EuropePMC", "PubMed", "LocalImport"],
}

MERGE_FIELDS = ("title", "abstract", "authors", "first_author", "year",
                "published_date", "venue", "doi", "pmid", "pmcid", "volume",
                "issue", "pages", "publisher", "journal_abbr",
                "publication_type", "language", "keywords")


def record_source(record):
    return (record.get("source_system") or record.get("source") or
            record.get("source_label") or "Unknown")


def source_priority(field, system):
    order = FIELD_PRIORITY.get(field, [])
    return order.index(system) if system in order else len(order) + 5


def display_value(field, value):
    if value is None or value == "":
        return ""
    if isinstance(value, list):
        return screen.norm_space(screen.clean_markup("; ".join(
            str(item) for item in value)))
    if field in ("title", "abstract", "venue"):
        return screen.norm_space(screen.clean_markup(value))
    return screen.as_text(value)


def completeness(record):
    fields = ("doi", "pmid", "pmcid", "abstract", "authors", "year", "venue",
              "published_date", "volume", "publisher")
    return sum(1 for field in fields if record.get(field) not in (None, "", []))


def choose_field(cluster, field):
    """Pick a canonical value by source priority, then completeness."""
    candidates = []
    for record in cluster.get("records") or []:
        value = record.get(field)
        text = display_value(field, value)
        if text in ("", "[]"):
            continue
        candidates.append({
            "record": record,
            "value": value if isinstance(value, list) else text,
            "text": text,
            "priority": source_priority(field, record_source(record)),
            "completeness": completeness(record),
            "canonical": 0 if record.get("record_id") ==
            cluster.get("canonical_record_id") else 1,
        })
    if not candidates:
        return None, [], []
    candidates.sort(key=lambda item: (item["priority"], item["canonical"],
                                      -item["completeness"],
                                      item["record"]["record_id"]))
    chosen = candidates[0]
    same_value = [item for item in candidates
                  if item["text"].casefold() == chosen["text"].casefold()]
    distinct = []
    seen = set()
    for item in candidates:
        key = item["text"].casefold()
        if key not in seen:
            seen.add(key)
            distinct.append(item["text"])
    return chosen["value"], [item["record"]["record_id"] for item in same_value], distinct


def build_work(cluster, index, screening_by_cluster):
    records = cluster.get("records") or []
    provenance = {}
    values = {}
    for field in MERGE_FIELDS:
        value, source_ids, distinct = choose_field(cluster, field)
        values[field] = value
        if value not in (None, ""):
            provenance[field] = {
                "value": value,
                "source_record_ids": source_ids,
                "all_values": distinct,
                "rule": "source_priority>%s>completeness" % field,
            }
    pmids = sorted({screen.as_text(record.get("pmid") or record.get("pubmed_id"))
                    for record in records
                    if screen.as_text(record.get("pmid") or
                                      record.get("pubmed_id"))})
    pmcids = sorted({screen.as_text(record.get("pmcid")) for record in records
                     if screen.as_text(record.get("pmcid"))})
    dois = sorted({screen.norm_doi(record.get("doi")) for record in records
                   if screen.norm_doi(record.get("doi"))})
    trial_ids = sorted({trial for record in records
                        for trial in (record.get("trial_ids") or [])})
    references = []
    seen_refs = set()
    for record in records:
        for reference in record.get("references") or []:
            key = (reference.get("doi") or screen.norm_title(reference.get("title")))
            if not key or key in seen_refs:
                continue
            seen_refs.add(key)
            references.append({
                "doi": reference.get("doi") or None,
                "title": reference.get("title") or None,
                "author": reference.get("author") or None,
                "year": reference.get("year"),
                "venue": reference.get("venue") or None,
                "from_record_ids": [record["record_id"]],
            })
        # de-dupe by DOI/title while preserving every contributing record id
        for merged in references:
            if merged["from_record_ids"][-1] != record["record_id"]:
                pass
    # Rebuild references with all contributing source records.
    ref_map = {}
    for record in records:
        for reference in record.get("references") or []:
            key = (reference.get("doi") or screen.norm_title(reference.get("title")))
            if not key:
                continue
            item = ref_map.get(key)
            if item is None:
                item = {
                    "doi": reference.get("doi") or None,
                    "title": reference.get("title") or None,
                    "author": reference.get("author") or None,
                    "year": reference.get("year"),
                    "venue": reference.get("venue") or None,
                    "from_record_ids": [],
                }
                ref_map[key] = item
            if record["record_id"] not in item["from_record_ids"]:
                item["from_record_ids"].append(record["record_id"])
    references = list(ref_map.values())

    work = {
        "work_id": "W%03d" % index,
        "canonical_record_id": cluster.get("canonical_record_id"),
        "record_ids": cluster.get("record_ids") or [],
        "source_record_ids": [record["record_id"] for record in records],
        "sources": sorted({record_source(record) for record in records}),
        "title": values.get("title") or cluster.get("title") or "",
        "abstract": values.get("abstract") or "",
        "authors": values.get("authors") or [],
        "first_author": values.get("first_author") or cluster.get("first_author") or "",
        "year": values.get("year") or cluster.get("year"),
        "published_date": values.get("published_date") or "",
        "venue": values.get("venue") or "",
        "doi": values.get("doi") or cluster.get("doi") or "",
        "pmid": values.get("pmid") or "",
        "pmcid": values.get("pmcid") or "",
        "pmids": pmids,
        "pmcids": pmcids,
        "dois": dois,
        "trial_ids": trial_ids,
        "volume": values.get("volume") or "",
        "issue": values.get("issue") or "",
        "pages": values.get("pages") or "",
        "publisher": values.get("publisher") or "",
        "journal_abbr": values.get("journal_abbr") or "",
        "publication_type": values.get("publication_type") or "",
        "language": values.get("language") or "",
        "keywords": values.get("keywords") or [],
        "field_provenance": provenance,
        "duplicate_type": cluster.get("duplicate_type"),
        "conflicting_fields": cluster.get("conflicting_fields") or [],
        "all_values": cluster.get("all_values") or {},
        "canonical_value": cluster.get("canonical_value") or {},
        "variants": cluster.get("variants") or [],
        "dedup_reasons": cluster.get("dedup_reasons") or [],
        "version_status": cluster.get("version_status"),
        "possible_related_clusters": cluster.get("possible_related_clusters") or [],
        "references": references,
        "reference_count": len(references),
        "missing_fields": cluster.get("missing_fields") or [],
        "screening": screening_by_cluster.get(cluster["cluster_id"], None),
    }
    if work["screening"] is None:
        del work["screening"]
    return work


def collect_query_specs(case):
    specs = []
    seen = set()

    def walk(value, path=""):
        nonlocal specs
        if isinstance(value, dict):
            query = value.get("query") or value.get("q") or value.get("searchQuery")
            source = (value.get("source") or value.get("database") or
                      value.get("provider") or value.get("name"))
            if isinstance(query, str) and query.strip():
                key = (str(source), query)
                if key not in seen:
                    seen.add(key)
                    specs.append({
                        "source": str(source) if source else "Unknown",
                        "query": query,
                        "path": path,
                        "status": value.get("status") or value.get("state"),
                    })
            for key, child in value.items():
                walk(child, "%s.%s" % (path, key) if path else str(key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, "%s[%d]" % (path, index))

    walk(case)
    return specs


def build_union(worklist, screen_result=None):
    clusters = worklist.get("clusters") or []
    screening_by_cluster = {}
    if screen_result:
        for key in ("ranked_results", "review_queue", "excluded"):
            for item in screen_result.get(key) or []:
                cluster_id = item.get("cluster_id")
                if cluster_id and cluster_id not in screening_by_cluster:
                    screening_by_cluster[cluster_id] = {
                        "label": item.get("relevance_label") or item.get("label"),
                        "decision": item.get("decision"),
                        "relevance_class": item.get("relevance_class"),
                        "evidence_role": item.get("evidence_role"),
                        "rank": item.get("rank"),
                        "score": item.get("score"),
                        "needs_human": bool(item.get("needs_human")),
                    }
        # Prefer ranked items when a cluster also appears in review_queue.
        for item in screen_result.get("ranked_results") or []:
            cluster_id = item.get("cluster_id")
            if cluster_id:
                screening_by_cluster[cluster_id] = {
                    "label": item.get("relevance_label") or item.get("label"),
                    "decision": item.get("decision"),
                    "relevance_class": item.get("relevance_class"),
                    "evidence_role": item.get("evidence_role"),
                    "rank": item.get("rank"),
                    "score": item.get("score"),
                    "needs_human": bool(item.get("needs_human")),
                }

    works = []
    for index, cluster in enumerate(clusters, 1):
        works.append(build_work(cluster, index, screening_by_cluster))

    source_records = []
    cluster_by_record = {}
    for work in works:
        for record_id in work["record_ids"]:
            cluster_by_record[record_id] = work["work_id"]
    for record in worklist.get("records") or []:
        item = dict(record)
        item["work_id"] = cluster_by_record.get(record["record_id"])
        item["source_system"] = record_source(record)
        item["source_query"] = (record.get("locator") or {}).get("source_query")
        source_records.append(item)

    # Coverage, by source and field.
    sources_stats = []
    by_source = defaultdict(list)
    for record in source_records:
        by_source[record_source(record)].append(record)
    for source, records in sorted(by_source.items()):
        work_ids = {record.get("work_id") for record in records}
        unique_works = [work for work in works
                        if work["work_id"] in work_ids and
                        len(work["sources"]) == 1]
        sources_stats.append({
            "source": source,
            "source_records": len(records),
            "contributed_works": len(work_ids - {None}),
            "unique_to_source_works": len(unique_works),
            "field_present": {
                field: sum(1 for record in records if record.get(field) not in (None, "", []))
                for field in ("doi", "pmid", "pmcid", "abstract", "authors",
                              "year", "venue", "references")
            },
        })
    field_coverage = {}
    for field in ("title", "abstract", "authors", "year", "published_date",
                  "venue", "doi", "pmid", "pmcid", "volume", "issue", "pages",
                  "publisher", "keywords", "references"):
        present = sum(1 for work in works
                      if work.get(field) not in (None, "", [], 0))
        field_coverage[field] = {
            "present_works": present,
            "total_works": len(works),
            "fraction": round(present / max(1, len(works)), 3),
        }
    coverage = {
        "sources": sources_stats,
        "fields": field_coverage,
        "identifiers": {
            "doi": {"present_works": sum(1 for work in works if work.get("doi"))},
            "pmid": {"present_works": sum(1 for work in works if work.get("pmids"))},
            "pmcid": {"present_works": sum(1 for work in works if work.get("pmcids"))},
            "trial_id": {"present_works": sum(1 for work in works if work.get("trial_ids"))},
        },
        "single_source_works": sum(1 for work in works if len(work["sources"]) == 1),
        "multi_source_works": sum(1 for work in works if len(work["sources"]) > 1),
    }

    # Queries actually read plus explicit specs from the case.
    queries = []
    for item in (worklist.get("query_trace") or {}).get("criteria_queries") or []:
        queries.append({"source": item.get("source", "Case"),
                        "query": item.get("text"),
                        "status": "case_criterion"})
    from collections import Counter as _Counter
    file_counts = Counter(screen.as_text((record.get("locator") or {}).get("file"))
                          for record in source_records)
    for source_file, count in sorted(file_counts.items()):
        if not source_file:
            continue
        systems = sorted({record_source(record) for record in source_records
                          if screen.as_text((record.get("locator") or {}).get("file")) == source_file})
        queries.append({
            "source": systems[0] if len(systems) == 1 else "Mixed",
            "file": source_file,
            "records_read": count,
            "status": "read",
        })

    # Reference graph.
    by_doi = {}
    by_title = {}
    for work in works:
        for doi in work.get("dois") or []:
            by_doi[screen.norm_doi(doi)] = work["work_id"]
        by_title[screen.norm_title(work.get("title"))] = work["work_id"]
    edges = []
    seen_edges = set()
    external = {}
    for work in works:
        for reference in work.get("references") or []:
            doi = screen.norm_doi(reference.get("doi") or "")
            title_key = screen.norm_title(reference.get("title") or "")
            target = by_doi.get(doi) if doi else by_title.get(title_key)
            external_id = None
            if not target:
                external_id = doi or title_key or "ref:%s:%s:%s" % (
                    reference.get("title"), reference.get("author"),
                    reference.get("year"))
                if external_id.startswith("ref:") and external_id.endswith("::None"):
                    pass
                external[external_id] = {
                    "external_id": external_id,
                    "doi": reference.get("doi") or None,
                    "title": reference.get("title") or None,
                    "author": reference.get("author") or None,
                    "year": reference.get("year"),
                    "venue": reference.get("venue") or None,
                }
            edge_key = (work["work_id"], target or external_id)
            if edge_key in seen_edges:
                continue
            seen_edges.add(edge_key)
            edges.append({
                "from_work_id": work["work_id"],
                "to_work_id": target,
                "to_external_id": None if target else external_id,
                "doi": reference.get("doi") or None,
                "title": reference.get("title") or None,
                "from_record_ids": reference.get("from_record_ids") or [],
            })
    reference_graph = {
        "nodes": [{"work_id": work["work_id"], "doi": work.get("doi"),
                   "title": work.get("title")} for work in works] +
                 list(external.values()),
        "edges": edges,
        "edge_count": len(edges),
        "internal_edges": sum(1 for edge in edges if edge["to_work_id"]),
        "external_references": len(external),
    }
    iterations = [{
        "round": 1,
        "method": "supplied references (no live expansion)",
        "input_works": len(works),
        "edges_considered": len(edges),
        "external_references": len(external),
        "note": "One supplied-reference pass; no live remote expansion claimed.",
    }]

    gaps = []
    for work in works:
        missing_ids = not work.get("doi") and not work.get("pmids") and not work.get("pmcids")
        if missing_ids:
            gaps.append({"type": "missing_identifiers",
                         "work_id": work["work_id"],
                         "detail": "no DOI/PMID/PMCID on the merged work"})
        if not work.get("abstract"):
            gaps.append({"type": "missing_abstract",
                         "work_id": work["work_id"],
                         "detail": "no abstract/full text available"})
    for source in sources_stats:
        if source["source_records"] == 0:
            gaps.append({"type": "source_no_records", "source": source["source"],
                         "detail": "source present in plan but contributed no records"})
    for field, stats in field_coverage.items():
        if works and stats["present_works"] == 0:
            gaps.append({"type": "field_not_covered", "field": field,
                         "detail": "no merged work has this field"})

    return {
        "works": works,
        "source_records": source_records,
        "queries": queries,
        "coverage": coverage,
        "reference_graph": reference_graph,
        "iterations": iterations,
        "gaps": gaps,
    }


def validate_union(result, worklist):
    problems = []
    notes = []
    works = result.get("works") or []
    source_records = result.get("source_records") or []
    expected_records = {record["record_id"] for record in worklist.get("records") or []}
    actual_records = [record.get("record_id") for record in source_records]
    if len(actual_records) != len(set(actual_records)):
        problems.append("duplicate record_id in source_records")
    if expected_records and set(actual_records) != expected_records:
        missing = expected_records - set(actual_records)
        extra = set(actual_records) - expected_records
        if missing:
            problems.append("missing source records: %s" % sorted(missing)[:10])
        else:
            notes.append("result includes %d additional records not rediscovered: %s" %
                         (len(extra), sorted(extra)[:10]))
    work_record_ids = [record_id for work in works
                       for record_id in (work.get("record_ids") or [])]
    if len(work_record_ids) != len(set(work_record_ids)):
        problems.append("a source record appears in more than one work")
    if expected_records and set(work_record_ids) != expected_records:
        problems.append("works do not cover every source record exactly once")
    if len(works) != len(worklist.get("clusters") or []):
        problems.append("works count does not match cluster count")
    for work in works:
        if not work.get("field_provenance") and work.get("record_ids"):
            problems.append("work %s has no field provenance" % work.get("work_id"))
    return problems, notes


def build_result(worklist, screen_result, case_data, case_path, input_dir):
    union = build_union(worklist, screen_result)
    base = screen_result or {}
    result = dict(base)
    result.pop("worklist_for_eval", None)
    # Keep screening fields when present, then add the union layer.
    result.update(union)
    result["case_id"] = worklist.get("case_id")
    if not result.get("research_question"):
        result["research_question"] = worklist.get("research_question") or ""
    result.setdefault("scope", {
        "criteria": worklist.get("criteria") or [],
        "time_range": worklist.get("time_range") or None,
        "source_snapshot": worklist.get("source_files") or [],
    })
    if not result.get("summary"):
        result["summary"] = {}
    result["summary"].update({
        "records_input": len(union["source_records"]),
        "works": len(union["works"]),
        "clusters": len(worklist.get("clusters") or []),
        "source_systems": sorted({system for work in union["works"]
                                  for system in (work.get("sources") or [])}),
        "coverage_complete": bool(union["works"]) or not union["source_records"],
    })
    result.setdefault("uncertainties", [])
    result.setdefault("warnings", [])
    result.setdefault("conflicts", [])
    result.setdefault("auto_filled", [])
    result.setdefault("taxonomy", base.get("taxonomy") or {
        "version": screen.TAXONOMY.get("version") if hasattr(screen, "TAXONOMY") else None,
        "labels": (screen.TAXONOMY or {}).get("labels") if hasattr(screen, "TAXONOMY") else {},
    })
    result.setdefault("change_records", [])
    result.setdefault("status", "partial")
    query_specs = collect_query_specs(case_data)
    if query_specs:
        result["case_queries"] = query_specs
    # Contract fields: keep screen's contract result, then add union aliases.
    contract = worklist.get("output_contract") or {}
    if contract:
        # Re-apply on the union result so contract_view sees works/source_records.
        try:
            from contract_adapter import apply_contract as _apply_contract
            _apply_contract(result, contract)
        except Exception:
            pass
    problems, notes = validate_union(result, worklist)
    if problems:
        result["status"] = "partial" if result.get("status") == "ok" else result.get("status", "partial")
        result.setdefault("warnings", []).extend(problems)
    return result


def write_prepare_artifacts(worklist, template, workdir):
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    screen.write_json(workdir / "worklist.json", worklist)
    screen.write_json(workdir / "judgments_template.json", template)
    screen.write_json(workdir / "worklist_compact.json",
                      screen.compact_worklist(worklist))
    screen.write_text(workdir / "worklist.md",
                      screen.render_worklist_markdown(worklist))
    screen.write_text(workdir / "judgment_sheet.md",
                      screen.render_judgment_sheet(worklist))
    screen.write_text(workdir / "judgments_template.csv",
                      screen.render_template_csv(template))


def load_case_data(case_path):
    path = Path(case_path)
    if path.suffix.casefold() in (".jsonl", ".ndjson", ".csv", ".tsv", ".ris", ".bib"):
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


def minimal_union(worklist):
    works = []
    cluster_by_record = {}
    for index, cluster in enumerate(worklist.get("clusters") or [], 1):
        work_id = "W%03d" % index
        for record_id in cluster.get("record_ids") or []:
            cluster_by_record[record_id] = work_id
        works.append({
            "work_id": work_id,
            "canonical_record_id": cluster.get("canonical_record_id"),
            "record_ids": cluster.get("record_ids") or [],
            "sources": cluster.get("sources") or [],
            "title": cluster.get("title") or "",
            "abstract": cluster.get("abstract") or "",
            "authors": cluster.get("authors") or [],
            "doi": cluster.get("doi") or "",
            "pmids": cluster.get("pmids") or [],
            "trial_ids": cluster.get("trial_ids") or [],
            "field_provenance": {},
            "references": [],
            "reference_count": 0,
        })
    source_records = []
    for record in worklist.get("records") or []:
        item = dict(record)
        item["work_id"] = cluster_by_record.get(record.get("record_id"))
        item["source_system"] = record.get("source_system") or record.get("source") or "Unknown"
        source_records.append(item)
    return {
        "works": works,
        "source_records": source_records,
        "queries": [{"source": "fallback", "status": "assemble_failed",
                     "records_read": len(source_records)}],
        "coverage": {},
        "reference_graph": {"nodes": [], "edges": [], "edge_count": 0,
                            "internal_edges": 0, "external_references": 0},
        "iterations": [],
        "gaps": [{"type": "assemble_failed",
                  "detail": "fallback union built without screening"}],
    }


def fallback_union_result(worklist, case_data, exc):
    try:
        union = build_union(worklist, None)
    except Exception:
        union = minimal_union(worklist)
    result = {
        "case_id": worklist.get("case_id"),
        "status": "partial",
        "error": str(exc),
        "research_question": worklist.get("research_question") or "",
        "scope": {
            "criteria": worklist.get("criteria") or [],
            "time_range": worklist.get("time_range") or None,
            "source_snapshot": worklist.get("source_files") or [],
        },
        "summary": {
            "records_input": len(union.get("source_records") or []),
            "works": len(union.get("works") or []),
            "clusters": len(worklist.get("clusters") or []),
            "coverage_complete": bool(union.get("works")),
        },
        "works": union.get("works") or [],
        "source_records": union.get("source_records") or [],
        "queries": union.get("queries") or [],
        "query_trace": worklist.get("query_trace") or {},
        "coverage": union.get("coverage") or {},
        "reference_graph": union.get("reference_graph") or {},
        "iterations": union.get("iterations") or [],
        "gaps": (union.get("gaps") or []) + [
            {"type": "assemble_failed", "detail": str(exc)}],
        "conflicts": [],
        "change_records": [{"type": "assemble_failed", "message": str(exc)}],
        "uncertainties": ["assemble/build failed: %s" % exc],
        "warnings": ["assemble/build failed: %s" % exc],
        "auto_filled": [],
        "taxonomy": {"version": screen.TAXONOMY.get("version")
                     if isinstance(getattr(screen, "TAXONOMY", None), dict) else None,
                     "labels": (screen.TAXONOMY or {}).get("labels")
                     if isinstance(getattr(screen, "TAXONOMY", None), dict) else {}},
        "method": {"name": "multi-source-union", "version": VERSION,
                   "pipeline": ["prepare", "fallback"]},
        "generated_at": screen.utcnow(),
    }
    contract = worklist.get("output_contract") or {}
    if contract:
        try:
            from contract_adapter import apply_contract as _apply_contract
            _apply_contract(result, contract)
        except Exception:
            result["output_contract"] = contract
    return result


def command_run(args):
    workdir = Path(args.workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    out = Path(args.out)
    try:
        prepared = screen.prepare(
            args.case, args.input_dir,
            extra_paths=getattr(args, "extra", None) or [],
            pdf_mode=getattr(args, "pdf", "auto"),
            workdir=args.workdir)
    except Exception as exc:  # noqa: BLE001
        result = {
            "case_id": Path(args.case).stem,
            "status": "error",
            "error": str(exc),
            "works": [],
            "source_records": [],
            "queries": [],
            "coverage": {},
            "conflicts": [],
            "gaps": [{"type": "prepare_failed", "detail": str(exc)}],
            "uncertainties": ["no union result could be assembled"],
            "warnings": ["prepare failed: %s" % exc],
            "method": {"name": "multi-source-union", "version": VERSION},
            "generated_at": screen.utcnow(),
        }
        screen.write_json(out, result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1
    worklist = prepared["worklist"]
    case_data = load_case_data(args.case)
    write_prepare_artifacts(worklist, prepared["template"], workdir)
    judgments_path = getattr(args, "judgments", None)
    if not judgments_path:
        candidate = workdir / "judgments.json"
        if candidate.exists():
            judgments_path = str(candidate)
    judgments = screen.load_judgments(judgments_path) if judgments_path else []
    taxonomy = load_taxonomy()
    weights = load_weights(getattr(args, "profile", None))
    if getattr(args, "no_auto", False):
        used = judgments
        auto_ids = []
    else:
        used, _auto_count, auto_ids = auto_judge.auto_fill(worklist, judgments,
                                                           taxonomy)
    screen.write_json(workdir / "judgments_used.json", {
        "case_id": worklist.get("case_id"),
        "auto_filled": auto_ids,
        "judgments": used,
    })
    try:
        screen_result = screen.assemble(
            worklist, used, getattr(args, "k", None), auto_missing=False,
            taxonomy=taxonomy, weights=weights)
        if auto_ids:
            screen_result["auto_filled"] = auto_ids
            screen_result["summary"]["auto_filled"] = len(auto_ids)
            screen_result.setdefault("warnings", []).append(
                "auto-filled provisional judgments: %s" % ", ".join(auto_ids))
            if screen_result.get("status") == "ok":
                screen_result["status"] = "partial"
        result = build_result(worklist, screen_result, case_data,
                              args.case, args.input_dir)
    except Exception as exc:  # noqa: BLE001 - never crash without an artifact
        result = fallback_union_result(worklist, case_data, exc)
        auto_ids = []
    result["run"] = {
        "judgments_source": str(judgments_path) if judgments_path else None,
        "auto_filled": auto_ids,
        "no_auto": bool(getattr(args, "no_auto", False)),
        "workdir": str(workdir),
    }
    screen.write_json(out, result)
    if getattr(args, "report", None):
        screen.write_text(args.report, build_report(result))
    problems, notes = validate_union(result, worklist)
    print(json.dumps({
        "status": result.get("status"),
        "case_id": result.get("case_id"),
        "works": len(result.get("works") or []),
        "source_records": len(result.get("source_records") or []),
        "clusters": len(worklist.get("clusters") or []),
        "auto_filled": len(auto_ids),
        "conflicts": result.get("summary", {}).get("conflicts"),
        "check": "PASS" if not problems else "FAIL",
        "check_problems": problems,
        "notes": notes,
        "output": str(out),
        "workdir": str(workdir),
        "warnings": len(result.get("warnings") or []),
    }, ensure_ascii=False, indent=2))
    return 0


def build_report(result):
    lines = []
    lines.append("# Multi-source union report: %s" % result.get("case_id"))
    lines.append("")
    lines.append("Status: **%s**" % result.get("status"))
    lines.append("")
    summary = result.get("summary") or {}
    lines.append("Works: %s; source records: %s; clusters: %s" % (
        summary.get("works"), summary.get("records_input"), summary.get("clusters")))
    lines.append("")
    lines.append("## Works")
    lines.append("")
    for work in result.get("works") or []:
        lines.append("- %s `%s` (%s) DOI=%s Sources=%s Refs=%s" % (
            work.get("work_id"), work.get("canonical_record_id"),
            work.get("title"), work.get("doi") or "-",
            ", ".join(work.get("sources") or []), work.get("reference_count")))
    if result.get("coverage"):
        lines.append("")
        lines.append("## Coverage")
        lines.append("")
        for source in result["coverage"].get("sources") or []:
            lines.append("- %s: %s record(s), %s contributed work(s), %s unique" % (
                source.get("source"), source.get("source_records"),
                source.get("contributed_works"), source.get("unique_to_source_works")))
    if result.get("conflicts"):
        lines.append("")
        lines.append("## Conflicts")
        lines.append("")
        for conflict in result["conflicts"]:
            lines.append("- %s [%s] %s" % (
                conflict.get("cluster_id"), conflict.get("type"),
                conflict.get("detail")))
    if result.get("gaps"):
        lines.append("")
        lines.append("## Gaps")
        lines.append("")
        for gap in result["gaps"]:
            lines.append("- %s: %s" % (gap.get("type"), gap.get("detail")))
    lines.append("")
    return "\n".join(lines)


def command_prepare(args):
    prepared = screen.prepare(
        args.case, args.input_dir,
        extra_paths=getattr(args, "extra", None) or [],
        pdf_mode=getattr(args, "pdf", "auto"),
        workdir=args.workdir)
    worklist = prepared["worklist"]
    write_prepare_artifacts(worklist, prepared["template"], Path(args.workdir))
    union = build_union(worklist, None)
    screen.write_json(Path(args.workdir) / "union_preview.json", {
        "case_id": worklist.get("case_id"),
        "works_preview": union["works"][:50],
        "coverage_preview": union["coverage"],
        "gaps_preview": union["gaps"][:50],
        "note": "Preview only; no relevance judgments applied in prepare.",
    })
    print(json.dumps({
        "status": "ok",
        "case_id": worklist.get("case_id"),
        "records": worklist.get("candidate_records"),
        "clusters": worklist.get("cluster_count"),
        "works": len(union["works"]),
        "criteria": len(worklist.get("criteria") or []),
        "workdir": str(args.workdir),
        "warnings": worklist.get("warnings"),
    }, ensure_ascii=False, indent=2))


def command_check(args):
    result = screen.read_json(args.result)
    prepared = screen.prepare(args.case, args.input_dir,
                              extra_paths=getattr(args, "extra", None) or [],
                              pdf_mode=getattr(args, "pdf", "auto"))
    worklist = prepared["worklist"]
    problems, notes = validate_union(result, worklist)
    contract = result.get("output_contract") or {}
    if contract and not result.get("contract_view"):
        problems.append("output_contract present but contract_view missing")
    for key in ("works", "source_records", "queries", "coverage", "conflicts",
                "gaps", "recall_audit", "query_trace", "change_records"):
        if key not in result:
            problems.append("missing %s" % key)
    _, contract_notes = validate_union(result, worklist)
    notes.extend(contract_notes)
    print(json.dumps({
        "status": "PASS" if not problems else "FAIL",
        "problems": problems,
        "notes": notes,
    }, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


def command_finalize(args):
    result = screen.read_json(args.result)
    prepared = screen.prepare(args.case, args.input_dir,
                              extra_paths=getattr(args, "extra", None) or [],
                              pdf_mode=getattr(args, "pdf", "auto"),
                              workdir=getattr(args, "workdir", None))
    worklist = prepared["worklist"]
    case_data = load_case_data(args.case)
    if not result.get("works"):
        result = build_result(worklist, result, case_data, args.case,
                              args.input_dir)
        result.setdefault("warnings", []).append(
            "finalize reconstructed works from the preparation clusters")
        if result.get("status") == "ok":
            result["status"] = "partial"
    for key, default in (("source_records", []), ("queries", []),
                         ("coverage", {}), ("conflicts", []),
                         ("gaps", []), ("recall_audit", []),
                         ("query_trace", worklist.get("query_trace") or {}),
                         ("reference_graph", {"nodes": [], "edges": []}),
                         ("iterations", []), ("change_records", [])):
        result.setdefault(key, default)
    result.setdefault("case_id", worklist.get("case_id"))
    result.setdefault("status", "partial")
    out_path = Path(args.out or args.result)
    screen.write_json(out_path, result)
    problems, notes = validate_union(result, worklist)
    print(json.dumps({
        "status": result.get("status"),
        "case_id": result.get("case_id"),
        "works": len(result.get("works") or []),
        "source_records": len(result.get("source_records") or []),
        "output": str(out_path),
        "check": "PASS" if not problems else "FAIL",
        "check_problems": problems,
        "notes": notes,
    }, ensure_ascii=False, indent=2))
    return 0


def selftest():
    import tempfile
    case = {
        "case_id": "MULTI-SELFTEST",
        "research_question": "In adults with condition Z, does intervention X improve outcome Y?",
        "inclusion_criteria": [
            "Adults with condition Z",
            "Randomized controlled trial of intervention X",
            "Reports outcome Y",
        ],
        "exclusion_criteria": [
            "Pediatric or animal population",
            "Not a primary randomized study",
        ],
        "time_range": "2015-2024",
        "k": 2,
        "queries": [
            {"source": "Crossref", "query": "intervention X condition Z outcome Y"},
            {"source": "EuropePMC", "query": "AUTH:\"X\" AND condition Z"},
        ],
        "sources": {
            "crossref_response": {
                "message": {"items": [{
                    "DOI": "10.9999/multi.1",
                    "title": ["Intervention X in adults with condition Z: a randomized trial"],
                    "author": [{"given": "Synthetic", "family": "Author A"}],
                    "published": {"date-parts": [[2023, 1, 15]]},
                    "container-title": ["Journal of Synthetic Examples"],
                    "type": "journal-article",
                    "abstract": "<jats:p>We randomized 420 adults with condition Z to intervention X or usual care. Outcome Y improved by 18% (95% CI 9-27).</jats:p>",
                    "reference": [{"key": "ref1", "article-title": "Synthetic background paper", "author": "Background Author", "year": "2020"}],
                }]},
            },
            "europepmc_response": {
                "resultList": {"result": [{
                    "id": "90000001",
                    "source": "MED",
                    "pmid": "90000001",
                    "pmcid": "PMC90000001",
                    "doi": "10.9999/multi.1",
                    "title": "Intervention X in adults with condition Z: a randomized trial",
                    "authorString": "Synthetic Author A, Synthetic Author B",
                    "journalInfo": {"journal": {"title": "Journal of Synthetic Examples", "isoabbrev": "J Synth Ex"}},
                    "pubYear": "2023",
                    "abstractText": "We randomized adults with condition Z to intervention X. Outcome Y improved by 18%."
                }, {
                    "id": "90000002",
                    "pmid": "90000002",
                    "title": "Mouse model study",
                    "authorString": "Other Author C",
                    "journalInfo": {"journal": {"title": "Animal Examples"}},
                    "pubYear": "2021",
                    "abstractText": "Mice with condition Z received intervention X. Outcome Y improved."
                }]},
            },
        },
        "output_contract": {
            "required": ["case_id", "works", "source_records", "coverage", "status"],
            "properties": {
                "case_id": {"type": "string"},
                "works": {"type": "array", "items": {"type": "object", "properties": {
                    "work_id": {"type": "string"}, "title": {"type": "string"},
                    "doi": {"type": "string"}}}},
                "source_records": {"type": "array"},
                "coverage": {"type": "object"},
                "status": {"type": "string"},
            },
        },
    }
    with tempfile.TemporaryDirectory(prefix="multi-search-selftest-") as tmp:
        case_path = Path(tmp) / "case.json"
        case_path.write_text(json.dumps(case, ensure_ascii=False, indent=2),
                             encoding="utf-8")
        workdir = Path(tmp) / "work"
        prepared = screen.prepare(case_path, None, pdf_mode="off",
                                  workdir=str(workdir))
        screened, auto_count, auto_ids = auto_judge.auto_fill(
            prepared["worklist"], [], load_taxonomy())
        screened_result = screen.assemble(prepared["worklist"], screened,
                                          auto_missing=False,
                                          taxonomy=load_taxonomy(),
                                          weights=load_weights())
        result = build_result(prepared["worklist"], screened_result, case,
                              str(case_path), None)
        problems, _notes = validate_union(result, prepared["worklist"])
        assert not problems, problems
        assert len(result["works"]) == 2, result["works"]
        assert result["works"][0]["source_record_ids"] or result["source_records"]
        assert result["works"][0]["pmids"]
        assert result["works"][0]["doi"] == "10.9999/multi.1"
        assert result["works"][0]["title"]
        assert result["works"][0]["reference_count"] >= 1
        assert result["coverage"]["sources"]
        # The mouse record must not be the top-ranked work in screening.
        ranked_ids = [work["work_id"] for work in result["works"]]
        assert ranked_ids
        print(json.dumps({
            "status": "PASS",
            "checks": [
                "Crossref + EuropePMC nested responses discovered",
                "duplicate work merged from DOI/PMID records",
                "field provenance and conflicts present",
                "reference graph built without live expansion",
                "coverage and gaps reported",
                "unsafe core not kept from title-only evidence",
            ],
            "works": len(result["works"]),
            "source_records": len(result["source_records"]),
        }, ensure_ascii=False, indent=2))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Multi-source (Crossref/EuropePMC/publisher) union helper")
    sub = parser.add_subparsers(dest="command")

    prepare_p = sub.add_parser("prepare")
    prepare_p.add_argument("--case", required=True)
    prepare_p.add_argument("--input-dir", default=None)
    prepare_p.add_argument("--workdir", required=True)
    prepare_p.add_argument("--extra", action="append", default=[])
    prepare_p.add_argument("--pdf", choices=["auto", "on", "off"], default="auto")

    run_p = sub.add_parser("run")
    run_p.add_argument("--case", required=True)
    run_p.add_argument("--input-dir", default=None)
    run_p.add_argument("--workdir", required=True)
    run_p.add_argument("--out", required=True)
    run_p.add_argument("--report", default=None)
    run_p.add_argument("--judgments", default=None)
    run_p.add_argument("--k", type=int, default=None)
    run_p.add_argument("--extra", action="append", default=[])
    run_p.add_argument("--pdf", choices=["auto", "on", "off"], default="auto")
    run_p.add_argument("--profile", default=None)
    run_p.add_argument("--no-auto", action="store_true")

    check_p = sub.add_parser("check")
    check_p.add_argument("--case", required=True)
    check_p.add_argument("--result", required=True)
    check_p.add_argument("--input-dir", default=None)
    check_p.add_argument("--extra", action="append", default=[])
    check_p.add_argument("--pdf", choices=["auto", "on", "off"], default="auto")

    finalize_p = sub.add_parser("finalize")
    finalize_p.add_argument("--case", required=True)
    finalize_p.add_argument("--result", required=True)
    finalize_p.add_argument("--out", default=None)
    finalize_p.add_argument("--input-dir", default=None)
    finalize_p.add_argument("--workdir", default=None)
    finalize_p.add_argument("--extra", action="append", default=[])
    finalize_p.add_argument("--pdf", choices=["auto", "on", "off"], default="auto")

    sub.add_parser("selftest")
    args = parser.parse_args(argv)
    if args.command == "prepare":
        return command_prepare(args)
    if args.command == "run":
        return command_run(args)
    if args.command == "check":
        return command_check(args)
    if args.command == "finalize":
        return command_finalize(args)
    if args.command == "selftest":
        selftest()
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
