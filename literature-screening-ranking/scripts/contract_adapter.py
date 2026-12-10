#!/usr/bin/env python3
"""Best-effort adapter for a case's `output_contract`.

The case owns the contract shape. This module maps the canonical screening
result into that shape (including nested arrays/objects and local `$ref`s),
copies the required names to the top level for compatibility, and reports
missing or null required fields instead of silently inventing values.
"""

from __future__ import annotations

import re

IGNORED_KEYS = {
    "description", "version", "notes", "note", "schema", "examples",
    "example", "type", "title", "properties", "required",
    "additionalproperties", "$schema", "definitions", "$defs", "items",
    "enum", "format", "default", "minimum", "maximum", "minitems",
    "maxitems", "pattern", "uniqueitems",
}

TOP_LEVEL_SYNONYMS = {
    "caseid": "case_id", "id": "case_id",
    "query": "research_question", "question": "research_question",
    "researchquestion": "research_question",
    "results": "ranked_results", "ranked": "ranked_results",
    "rankedresults": "ranked_results", "ranking": "ranked_results",
    "rankedpapers": "ranked_results", "screeningresults": "ranked_results",
    "screenedpapers": "ranked_results", "papers": "ranked_results",
    "selected": "ranked_results", "selectedpapers": "ranked_results",
    "relevantpapers": "ranked_results", "included": "ranked_results",
    "includedpapers": "ranked_results", "retained": "ranked_results",
    "candidates": "candidates", "allcandidates": "candidates",
    "records": "candidates", "screened": "candidates",
    "decisions": "candidates", "annotations": "candidates",
    "evidence": "evidence_log", "evidencelog": "evidence_log",
    "sources": "evidence_log", "evidencerecords": "evidence_log",
    "sourcerecords": "evidence_log",
    "status": "status",
    "summary": "summary", "counts": "summary", "statistics": "summary",
    "excluded": "excluded", "exclusions": "excluded",
    "excludedpapers": "excluded",
    "pending": "review_queue", "pendingpapers": "review_queue",
    "review": "review_queue", "reviewqueue": "review_queue",
    "uncertain": "review_queue", "uncertainpapers": "review_queue",
    "duplicates": "duplicate_clusters",
    "duplicateclusters": "duplicate_clusters",
    "dedup": "duplicate_clusters",
    "method": "method", "methods": "method", "audit": "method",
    "trace": "method", "provenance": "candidates",
    "limitations": "uncertainties", "uncertainty": "uncertainties",
    "uncertainties": "uncertainties", "warnings": "warnings",
    "k": "k", "topk": "top_k",
}

ITEM_SYNONYMS = {
    "id": ["paper_id", "id", "record_id", "cluster_id"],
    "paperid": ["paper_id", "id", "record_id", "cluster_id"],
    "recordid": ["record_id", "paper_id", "id", "cluster_id"],
    "clusterid": ["cluster_id", "paper_id", "id"],
    "title": ["title"],
    "authors": ["authors", "first_author"],
    "year": ["year"],
    "venue": ["venue"],
    "journal": ["venue"],
    "doi": ["doi"],
    "source": ["sources", "venue"],
    "sources": ["sources"],
    "rank": ["rank"],
    "score": ["score"],
    "relevance": ["relevance_label", "label", "relevance_class"],
    "relevancelabel": ["relevance_label", "label", "relevance_class"],
    "label": ["label", "relevance_label"],
    "relevanceclass": ["relevance_class", "label"],
    "decision": ["decision"],
    "evidencerole": ["evidence_role"],
    "reason": ["reason", "rationale"],
    "rationale": ["rationale", "reason"],
    "evidence": ["evidence", "evidence_quotes"],
    "evidencequotes": ["evidence", "evidence_quotes"],
    "matchedcriteria": ["matched_criteria"],
    "violatedcriteria": ["violated_criteria"],
    "confidence": ["confidence"],
    "needshuman": ["needs_human"],
    "duplicatenote": ["duplicate_note"],
    "relatedreport": ["related_report"],
    "conflictnote": ["conflict_note"],
    "provenance": ["provenance"],
    "locator": ["provenance", "locator"],
    "versionstatus": ["version_status"],
    "missingfields": ["missing_fields"],
}


def norm_key(value):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(value).lower())


def schema_type(schema):
    if not isinstance(schema, dict):
        return None
    value = schema.get("type")
    if isinstance(value, list):
        for item in value:
            if item != "null":
                return item
        return value[0] if value else None
    return value


def resolve_ref(schema, root, depth=0):
    if depth > 6 or not isinstance(schema, dict):
        return schema
    ref = schema.get("$ref")
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return schema
    node = root
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return schema
    return resolve_ref(node, root, depth + 1)


def canonical_value(name, result):
    key = norm_key(name)
    alias = TOP_LEVEL_SYNONYMS.get(key)
    if alias and alias in result:
        return result[alias]
    if name in result:
        return result[name]
    # Case/status fallbacks.
    if key in ("caseid", "id"):
        return result.get("case_id")
    return None


def item_value(name, item):
    key = norm_key(name)
    for candidate in ITEM_SYNONYMS.get(key, [key]):
        if candidate in item and item[candidate] is not None:
            return item[candidate]
    # Try a normalized lookup.
    for candidate_key, value in item.items():
        if norm_key(candidate_key) == key and value is not None:
            return value
    return None


def map_item(item, schema, root):
    schema = resolve_ref(schema, root)
    if not isinstance(schema, dict):
        return item
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return item
    mapped = {}
    for name, subschema in properties.items():
        sub = resolve_ref(subschema, root)
        if isinstance(sub, dict) and sub.get("type") == "array":
            # Nested arrays inside item schemas are uncommon; pass through.
            mapped[name] = item_value(name, item)
        elif isinstance(sub, dict) and sub.get("type") == "object" and \
                isinstance(sub.get("properties"), dict):
            nested_source = item_value(name, item)
            mapped[name] = map_item(nested_source if isinstance(nested_source, dict)
                                    else {}, sub, root)
        else:
            mapped[name] = item_value(name, item)
    return mapped


def source_list_for(name, result):
    key = norm_key(name)
    alias = TOP_LEVEL_SYNONYMS.get(key, key)
    if alias == "excluded":
        return result.get("excluded") or []
    if alias == "review_queue":
        return result.get("review_queue") or []
    if alias == "candidates":
        return result.get("candidates") or []
    if alias == "evidence_log":
        return result.get("evidence_log") or []
    if alias == "duplicate_clusters":
        return result.get("duplicate_clusters") or []
    if alias in ("top_k",):
        return result.get("top_k") or []
    return result.get("ranked_results") or []


def build_value(name, schema, result, root):
    schema = resolve_ref(schema, root)
    stype = schema_type(schema)
    if stype == "array":
        items_schema = resolve_ref(schema.get("items") or {}, root)
        source = source_list_for(name, result)
        mapped = []
        for item in source:
            if isinstance(item, dict):
                mapped.append(map_item(item, items_schema, root))
            else:
                mapped.append(item)
        return mapped
    if stype == "object" and isinstance(schema.get("properties"), dict):
        value = canonical_value(name, result)
        if isinstance(value, dict):
            return map_item(value, schema, root)
        return map_item(result, schema, root)
    return canonical_value(name, result)


def contract_field_names(contract):
    if isinstance(contract, list):
        return [str(item) for item in contract if str(item).strip()]
    if isinstance(contract, dict):
        names = []
        for key in ("required_fields", "requiredFields", "fields"):
            if isinstance(contract.get(key), list):
                names.extend(str(item) for item in contract[key]
                             if str(item).strip())
        properties = contract.get("properties")
        if isinstance(properties, dict):
            names.extend(str(key) for key in properties.keys())
        if isinstance(contract.get("required"), list):
            names.extend(str(item) for item in contract["required"]
                         if str(item).strip())
        if names:
            seen = set()
            return [name for name in names
                    if not (name in seen or seen.add(name))]
        return [str(key) for key in contract.keys()
                if norm_key(key) not in IGNORED_KEYS]
    return []


def build_contract_view(result, contract):
    if not contract:
        return {}
    view = {}
    if isinstance(contract, list):
        for name in contract:
            name = str(name)
            view[name] = canonical_value(name, result)
        return view
    if not isinstance(contract, dict):
        return {}
    properties = contract.get("properties")
    if isinstance(properties, dict):
        for name, schema in properties.items():
            view[name] = build_value(name, schema, result, contract)
        return view
    # A plain template/example object: extract its keys.
    for name in contract_field_names(contract):
        view[name] = canonical_value(name, result)
    return view


def validate_schema_value(value, schema, root, path, problems, notes):
    schema = resolve_ref(schema, root)
    if not isinstance(schema, dict):
        return
    stype = schema_type(schema)
    if stype == "object":
        if not isinstance(value, dict):
            problems.append("contract path %s should be an object" % path)
            return
        for name in schema.get("required") or []:
            if value.get(name) is None:
                problems.append("required contract path %s.%s is null" %
                                (path, name))
        properties = schema.get("properties")
        if isinstance(properties, dict):
            for name, subschema in properties.items():
                if name in value:
                    validate_schema_value(value.get(name), subschema, root,
                                          "%s.%s" % (path, name),
                                          problems, notes)
    elif stype == "array":
        if not isinstance(value, list):
            problems.append("contract path %s should be an array" % path)
            return
        items_schema = schema.get("items")
        if isinstance(items_schema, dict):
            for index, item in enumerate(value):
                validate_schema_value(item, items_schema, root,
                                      "%s[%d]" % (path, index),
                                      problems, notes)
    elif stype in ("string", "integer", "number", "boolean"):
        expected = {"string": str, "integer": int, "number": (int, float),
                    "boolean": bool}[stype]
        if isinstance(value, bool) and stype in ("integer", "number"):
            problems.append("contract path %s has wrong type" % path)
        elif not isinstance(value, expected):
            problems.append("contract path %s has wrong type (expected %s)" %
                            (path, stype))


def validate_view(view, contract):
    problems = []
    notes = []
    if not contract:
        return problems, notes
    required = set()
    if isinstance(contract, dict):
        if isinstance(contract.get("required"), list):
            required.update(str(item) for item in contract["required"])
        if isinstance(contract.get("required_fields"), list):
            required.update(str(item) for item in contract["required_fields"])
    for name in contract_field_names(contract):
        if name not in view:
            problems.append("contract field %r missing" % name)
        elif view[name] is None:
            if name in required:
                problems.append("required contract field %r is null" % name)
            else:
                notes.append("contract field %r is null" % name)
    if isinstance(contract, dict) and isinstance(contract.get("properties"), dict):
        for name, schema in contract["properties"].items():
            if name in view:
                validate_schema_value(view[name], schema, contract, name,
                                      problems, notes)
    return problems, notes


def apply_contract(result, contract):
    """Attach contract_view and top-level fields; return warnings."""
    warnings = []
    if not contract:
        return warnings
    result["output_contract"] = contract
    view = build_contract_view(result, contract)
    result["contract_view"] = view
    result["output_contract_resolved"] = all(value is not None
                                             for value in view.values()) \
        if view else False
    for name, value in view.items():
        if name in result and result[name] is not None and result[name] != value:
            # Keep the canonical rich field but expose the contract value under
            # an explicit alias so no information is lost.
            if name not in ("case_id", "status"):
                result.setdefault("contract_fields", {})[name] = value
                continue
        result[name] = value
    problems, notes = validate_view(view, contract)
    if problems:
        warnings.extend(problems)
        result["status"] = "partial" if result.get("status") != "empty" else "empty"
    if notes:
        result.setdefault("contract_notes", []).extend(notes)
    return warnings


def check_contract(result):
    contract = result.get("output_contract")
    if not contract:
        return [], []
    view = result.get("contract_view")
    if not isinstance(view, dict):
        return ["output_contract present but contract_view missing"], []
    return validate_view(view, contract)
