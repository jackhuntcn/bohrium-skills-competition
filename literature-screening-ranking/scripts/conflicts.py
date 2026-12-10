#!/usr/bin/env python3
"""Automatic conflict detection and label-consistency enforcement."""

from __future__ import annotations

import re


def norm_text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def tokens(value):
    return set(re.findall(r"[a-z0-9][a-z0-9\-]{2,}", norm_text(value)))


def jaccard(left, right):
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def cluster_metadata_conflicts(cluster):
    conflicts = []
    members = cluster.get("records") or []
    years = sorted({record.get("year") for record in members
                    if record.get("year")})
    venues = sorted({record.get("venue") for record in members
                     if record.get("venue")})
    authors = sorted({(record.get("first_author") or "").casefold()
                      for record in members
                      if record.get("first_author")})
    dois = sorted({record.get("doi") for record in members
                   if record.get("doi")})
    abstracts = [record.get("abstract") for record in members
                 if record.get("abstract")]
    if len(years) > 1 and years[-1] - years[0] > 1:
        conflicts.append({
            "type": "year_conflict",
            "severity": "medium",
            "detail": "cluster members disagree on publication year: %s" %
                      ", ".join(str(year) for year in years),
            "review_question": "Which year is correct for this study, and do "
                               "the versions represent the same report?",
        })
    published_venues = [venue for venue in venues]
    if len(published_venues) > 1 and not cluster.get("is_preprint_only"):
        conflicts.append({
            "type": "venue_conflict",
            "severity": "low",
            "detail": "multiple venues in one cluster: %s" %
                      ", ".join(published_venues),
            "review_question": "Is this a preprint/published version or two "
                               "different papers with the same title?",
        })
    if len(authors) > 1 and cluster.get("dedup_reasons"):
        conflicts.append({
            "type": "author_conflict",
            "severity": "medium",
            "detail": "cluster members have different first authors",
            "review_question": "Do the members share the same study/cohort, or "
                               "were two different papers merged?",
        })
    if len(abstracts) >= 2:
        scores = []
        for index in range(len(abstracts)):
            for other in range(index + 1, len(abstracts)):
                scores.append(jaccard(tokens(abstracts[index]),
                                      tokens(abstracts[other])))
        if scores and min(scores) < 0.4:
            conflicts.append({
                "type": "abstract_conflict",
                "severity": "high",
                "detail": "cluster members have materially different abstracts",
                "review_question": "Do the versions report the same study and "
                                   "outcomes? Keep only the canonical text if so.",
            })
    if len(dois) > 1:
        conflicts.append({
            "type": "doi_conflict",
            "severity": "low",
            "detail": "multiple DOIs in one cluster: %s" % ", ".join(dois),
            "review_question": "Confirm the DOI mapping and prefer the published "
                               "DOI as canonical.",
        })
    if cluster.get("version_status") == "preprint_and_published":
        conflicts.append({
            "type": "version_conflict",
            "severity": "info",
            "detail": "preprint and published version are merged",
            "review_question": "Use the published version as canonical; check "
                               "whether population/outcome changed.",
        })
    return conflicts


def judgment_conflicts(judgment, cluster, criteria, taxonomy=None):
    conflicts = []
    label = judgment.get("label")
    essential = {criterion["id"] for criterion in criteria
                 if criterion.get("essential", True)}
    essential_inclusion = {criterion["id"] for criterion in criteria
                           if criterion.get("type") == "inclusion" and
                           criterion.get("essential", True)}
    essential_exclusion = {criterion["id"] for criterion in criteria
                           if criterion.get("type") == "exclusion" and
                           criterion.get("essential", True)}
    violated_exclusion = set(judgment.get("violated_criteria") or []) & \
        essential_exclusion
    violated_essential = set(judgment.get("violated_criteria") or []) & essential
    matched_essential = set(judgment.get("matched_criteria") or []) & essential
    matched_inclusion = set(judgment.get("matched_criteria") or []) & \
        essential_inclusion
    violated_inclusion = set(judgment.get("violated_criteria") or []) & \
        essential_inclusion
    unknown_essential = (
        set(judgment.get("unknown_criteria") or []) & essential) | \
        (essential_inclusion - matched_inclusion - violated_inclusion)
    combined = set(judgment.get("matched_criteria") or []) & \
        set(judgment.get("violated_criteria") or [])
    if label in ("core", "direct") and violated_essential:
        conflicts.append({
            "type": "label_violates_essential",
            "severity": "high",
            "detail": "%s label with violated essential criteria: %s" %
                      (label, ", ".join(sorted(violated_essential))),
            "review_question": "Can the record be retained when an essential "
                               "criterion is violated?",
        })
    if (label == "exclude" and matched_inclusion and
            matched_inclusion == essential_inclusion and
            not violated_exclusion):
        conflicts.append({
            "type": "exclude_matches_essential",
            "severity": "high",
            "detail": "exclude label but all essential inclusion criteria match: %s" %
                      ", ".join(sorted(matched_inclusion)),
            "review_question": "Which evidence justifies excluding a record that "
                               "matches every essential inclusion criterion?",
        })
    if combined:
        conflicts.append({
            "type": "criterion_both_matched_and_violated",
            "severity": "high",
            "detail": "criteria marked both matched and violated: %s" %
                      ", ".join(sorted(combined)),
            "review_question": "Resolve the contradictory criterion evidence.",
        })
    if label in ("core", "direct") and not (cluster.get("abstract") or
                                            cluster.get("full_text")):
        conflicts.append({
            "type": "ranked_without_abstract",
            "severity": "medium",
            "detail": "retained as %s without abstract/full text" % label,
            "review_question": "Is the title alone sufficient for a direct "
                               "relevance judgment?",
        })
    if unknown_essential and label in ("core", "direct"):
        conflicts.append({
            "type": "unknown_essential",
            "severity": "medium",
            "detail": "retained with unresolved essential criteria: %s" %
                      ", ".join(sorted(unknown_essential)),
            "review_question": "Obtain the missing metadata before retaining "
                               "this record as direct evidence.",
        })
    return conflicts




def _term_matches(term, quote):
    term = str(term or "").casefold().strip()
    if not term:
        return False
    if re.fullmatch(r"[a-z0-9][a-z0-9\-]*", term):
        return re.search(r"(?<![a-z0-9])" + re.escape(term) +
                         r"(?![a-z0-9])", quote) is not None
    return term in quote


def evidence_supports_criterion(evidence, criterion):
    criterion_id = criterion.get("id")
    explicit = set()
    if evidence.get("criterion_id"):
        explicit.add(str(evidence["criterion_id"]))
    for key in ("criterion_ids", "supports", "supports_criteria", "condition",
                "criterion"):
        value = evidence.get(key)
        if isinstance(value, list):
            explicit.update(str(item) for item in value)
        elif value:
            explicit.add(str(value))
    if criterion_id and str(criterion_id) in explicit:
        return True
    quote = (evidence.get("quote") or evidence.get("text") or "").casefold()
    if not quote:
        return False
    criterion_text = (criterion.get("text") or "").casefold()
    terms = [str(term).casefold() for term in (criterion.get("keywords") or [])
             if str(term).strip()]
    terms.extend(re.findall(r"[a-z][a-z0-9\-]{3,}", criterion_text))
    terms.extend(re.findall(r"(?<![a-z])[a-z](?![a-z])", criterion_text))
    terms.extend(re.findall(r"\d+(?:\.\d+)?", criterion_text))
    return any(_term_matches(term, quote) for term in terms)


def criterion_evidence_audit(judgment, cluster, criteria):
    evidence = list(judgment.get("evidence") or [])
    criterion_map = {criterion["id"]: criterion for criterion in criteria}
    matched = [criterion_id for criterion_id in (judgment.get("matched_criteria") or [])
               if criterion_id in criterion_map]
    criterion_evidence = []
    for criterion_id in matched:
        criterion = criterion_map[criterion_id]
        supporting = [item for item in evidence
                      if evidence_supports_criterion(item, criterion)]
        criterion_evidence.append({
            "criterion_id": criterion_id,
            "supported": bool(supporting),
            "evidence": supporting,
        })
    supported_ids = {item["criterion_id"] for item in criterion_evidence
                     if item["supported"]}
    unsupported = [criterion_id for criterion_id in matched
                   if criterion_id not in supported_ids]
    return criterion_evidence, unsupported


def enforce_label_consistency(judgment, cluster, criteria, taxonomy=None):
    """Downgrade labels that contradict evidence; enforce hard eligibility.

    Returns (judgment, conflicts). The judgment is a shallow copy.
    """
    judgment = dict(judgment)
    rules = (taxonomy or {}).get("review_rules", {}) if taxonomy else {}
    original_label = judgment.get("label")
    label = original_label
    essential = {criterion["id"] for criterion in criteria
                 if criterion.get("essential", True)}
    essential_inclusion = {criterion["id"] for criterion in criteria
                           if criterion.get("type") == "inclusion" and
                           criterion.get("essential", True)}
    essential_exclusion = {criterion["id"] for criterion in criteria
                           if criterion.get("type") == "exclusion" and
                           criterion.get("essential", True)}
    violated_exclusion = set(judgment.get("violated_criteria") or []) & \
        essential_exclusion
    violated_inclusion = set(judgment.get("violated_criteria") or []) & \
        essential_inclusion
    violated_essential = set(judgment.get("violated_criteria") or []) & essential
    matched_inclusion = set(judgment.get("matched_criteria") or []) & \
        essential_inclusion
    unresolved_essential_inclusion = (
        essential_inclusion - matched_inclusion - violated_inclusion)
    unknown_essential_inclusion = (
        set(judgment.get("unknown_criteria") or []) & essential_inclusion) | \
        unresolved_essential_inclusion
    degraded = False

    if label in ("core", "direct"):
        if violated_essential:
            judgment["label"] = "exclude"
            judgment["needs_human"] = True
            degraded = True
        elif unknown_essential_inclusion:
            judgment["label"] = "pending"
            judgment["needs_human"] = True
            degraded = True
        elif essential_inclusion and matched_inclusion != essential_inclusion:
            if matched_inclusion:
                judgment["label"] = "partial"
            else:
                judgment["label"] = "pending"
            judgment["needs_human"] = True
            degraded = True
    label = judgment.get("label")

    # Per-criterion verified evidence audit.
    criterion_evidence, unsupported_criteria = criterion_evidence_audit(
        judgment, cluster, criteria)
    judgment["criterion_evidence"] = criterion_evidence
    judgment["unsupported_criteria"] = unsupported_criteria
    unsupported_essential = set(unsupported_criteria) & essential_inclusion
    if label in ("core", "direct") and unsupported_essential and \
            rules.get("require_per_criterion_evidence", True):
        if matched_inclusion - unsupported_essential:
            judgment["label"] = "partial"
        else:
            judgment["label"] = "pending"
        judgment["needs_human"] = True
        degraded = True
    label = judgment.get("label")

    if label == "exclude" and matched_inclusion and \
            matched_inclusion == essential_inclusion and \
            not violated_exclusion and \
            rules.get("downgrade_exclude_on_matched_essential", True):
        judgment["label"] = "pending"
        judgment["needs_human"] = True
        degraded = True
    threshold = rules.get("always_review_if_confidence_below", 0.5)
    if label in ("core", "direct") and judgment.get("confidence") is not None \
            and judgment["confidence"] < threshold:
        judgment["label"] = "pending"
        judgment["needs_human"] = True
        degraded = True
    if label in ("core", "direct") and rules.get("require_text_for_core", True) \
            and not (cluster.get("abstract") or cluster.get("full_text")):
        judgment["label"] = "pending"
        judgment["needs_human"] = True
        degraded = True

    conflicts = judgment_conflicts(judgment, cluster, criteria, taxonomy)
    if unsupported_essential:
        conflicts.append({
            "cluster_id": cluster["cluster_id"],
            "type": "unsupported_per_criterion_evidence",
            "severity": "medium",
            "detail": "matched essential criteria lack per-criterion verified "
                      "evidence: %s" % ", ".join(sorted(unsupported_essential)),
            "review_question": "Attach a verbatim evidence span and set "
                               "criterion_id/supports for each essential "
                               "criterion.",
        })
    if degraded:
        judgment["auto_degraded"] = True
        existing = judgment.get("rationale") or ""
        judgment["rationale"] = (existing + " [Auto-downgraded: label/evidence "
                                 "conflict or insufficient per-criterion "
                                 "evidence.]").strip()
    flags = sorted({conflict["type"] for conflict in conflicts})
    if degraded:
        flags.append("auto_downgraded")
    judgment["conflict_flags"] = sorted(set(flags))
    judgment["review_questions"] = [conflict.get("review_question")
                                    for conflict in conflicts
                                    if conflict.get("review_question")]
    return judgment, conflicts

def normalized_title(text):
    import unicodedata
    text = unicodedata.normalize("NFKC", str(text or "")).casefold()
    text = re.sub(r"[^\w\u4e00-\u9fff]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def title_collision_conflicts(clusters):
    conflicts = []
    for index, left in enumerate(clusters):
        left_title = normalized_title(left.get("title"))
        if not left_title:
            continue
        for right in clusters[index + 1:]:
            right_title = normalized_title(right.get("title"))
            if not right_title or left_title != right_title:
                continue
            for cluster, other in ((left, right), (right, left)):
                conflicts.append({
                    "cluster_id": cluster["cluster_id"],
                    "type": "same_title_different_study",
                    "severity": "high",
                    "detail": "same normalized title but separate cluster %s" %
                              other["cluster_id"],
                    "review_question": "Are these two papers versions of one "
                                       "study (merge) or different studies with "
                                       "the same title (keep separate)?",
                })
    return conflicts


def detect_conflicts(clusters, judgments, criteria, taxonomy=None):
    cluster_map = {cluster["cluster_id"]: cluster for cluster in clusters}
    all_conflicts = []
    for cluster in clusters:
        for conflict in cluster_metadata_conflicts(cluster):
            all_conflicts.append(dict(conflict, cluster_id=cluster["cluster_id"]))
    all_conflicts.extend(title_collision_conflicts(clusters))
    for judgment in judgments:
        cluster = cluster_map.get(judgment.get("cluster_id"))
        if not cluster:
            continue
        for conflict in judgment_conflicts(judgment, cluster, criteria, taxonomy):
            all_conflicts.append(dict(conflict,
                                      cluster_id=cluster["cluster_id"]))
    return all_conflicts


def apply_conflicts(result, conflicts):
    result["conflicts"] = conflicts
    by_cluster = {}
    for conflict in conflicts:
        by_cluster.setdefault(conflict.get("cluster_id"), []).append(conflict)
    for key in ("ranked_results", "review_queue", "excluded"):
        for item in result.get(key) or []:
            cluster_conflicts = by_cluster.get(item.get("cluster_id")) or []
            if not cluster_conflicts:
                continue
            item["conflict_flags"] = sorted(
                {flag for flag in (item.get("conflict_flags") or [])
                 if flag} | {conflict["type"] for conflict in cluster_conflicts})
            material = [conflict for conflict in cluster_conflicts
                        if conflict.get("severity") in ("high", "medium")]
            item["review_questions"] = sorted(
                {question for question in (item.get("review_questions") or [])
                 if question} | {conflict.get("review_question")
                                 for conflict in material
                                 if conflict.get("review_question")})
            if item.get("decision") == "keep" and material:
                item["needs_human"] = True
                review_reasons = list(item.get("review_reasons") or [])
                for conflict in material:
                    reason = "conflict: %s" % conflict.get("type")
                    if reason not in review_reasons:
                        review_reasons.append(reason)
                item["review_reasons"] = review_reasons
    return result
