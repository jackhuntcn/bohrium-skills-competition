#!/usr/bin/env python3
"""Conservative, transparent fallback judgments for a screening case.

The official Agent should make the semantic judgments. This module exists so a
run never collapses to "everything is pending" when the model runs out of
budget or forgets to fill a cluster. Every fallback is marked
`auto_generated: true` and `provisional: true`, and the result status becomes
`partial` so the output stays honest.

The heuristic is deliberately conservative:
- matches criteria only from abstract/full-text terms, not title alone;
- detects common keyword traps (animal/child population, review/design
  mismatch, missing outcome, out-of-window year);
- cites verbatim sentences from the supplied text;
- keeps ambiguous records in the review queue instead of forcing a label.
"""

from __future__ import annotations

import math
import re
from collections import Counter

EFFECT_RE = re.compile(
    r"\d+(\.\d+)?\s*%|95\s*%?\s*ci|p\s*[<=]\s*0?\.\d|"
    r"hazard ratio|odds ratio|risk ratio|relative risk|\brr\b|\bor\b|\bhr\b|"
    r"mean difference|effect size|reduced|increased|improved|decreased|"
    r"lower|higher|significant", re.I)
DESIGN_RE = re.compile(
    r"randomi[sz]ed|randomi[sz]ation|rct|controlled trial|trial|"
    r"cohort|case-control|cross-sectional|systematic review|meta-analysis|"
    r"prospective|retrospective|longitudinal", re.I)
ANIMAL_RE = re.compile(
    r"\bmouse\b|\bmice\b|\brat\b|\brats\b|murine|animal|canine|\bdog\b|"
    r"\bpig\b|zebrafish|in vitro|cell line|xenograft", re.I)
CHILD_RE = re.compile(
    r"\bchild\b|\bchildren\b|pediatric|paediatric|\binfant\b|\bneonat\b|"
    r"\badolescent\b", re.I)
REVIEW_RE = re.compile(
    r"systematic review|systematically reviewed|meta-analysis|"
    r"scoping review|narrative review|literature review|review of|"
    r"we reviewed|this review", re.I)
NON_PRIMARY_RE = re.compile(
    r"\bprotocol\b|editorial|comment|letter to the editor|case report|"
    r"conference abstract|study protocol", re.I)
RETRACTED_RE = re.compile(r"\bretracted\b|\bretraction\b|"
                          r"this article has been retracted", re.I)
GENERIC_CRITERION_TERMS = {
    "intervention", "treatment", "care", "usual", "condition", "disease",
    "disorder", "health", "risk", "effect", "group", "groups", "outcome",
    "outcomes", "report", "reports", "reported", "study", "studies",
    "participant", "participants", "patient", "patients", "population",
    "people", "person", "result", "results", "measure", "measures",
    "measured", "data", "paper", "papers", "article", "articles",
}

GENERIC_EXCLUSION_STOP = {
    "not", "no", "non", "none", "primary", "study", "studies", "paper",
    "papers", "research", "article", "articles", "report", "reports",
    "population", "participant", "participants", "patient", "patients",
    "adult", "adults", "child", "children", "randomized", "randomised",
    "trial", "trials", "controlled", "review", "meta", "analysis", "protocol",
    "editorial", "comment", "letter", "case", "abstract", "conference",
    "publication", "published", "language", "english", "human", "humans",
}

STOP = {
    "the", "and", "for", "with", "from", "that", "this", "these", "those",
    "into", "among", "between", "after", "before", "during", "using", "used",
    "study", "studies", "paper", "papers", "article", "articles", "result",
    "results", "method", "methods", "background", "conclusion", "conclusions",
    "aim", "aims", "purpose", "research", "question", "review", "analysis",
    "data", "were", "was", "are", "is", "has", "have", "had", "not", "but",
    "all", "any", "can", "may", "might", "should", "would", "could", "than",
    "then", "they", "their", "there", "which", "who", "whom", "whose", "what",
    "when", "where", "why", "how", "also", "more", "most", "less", "least",
    "such", "only", "other", "some", "each", "both", "either", "neither",
    "per", "via", "versus", "vs", "including", "include", "includes",
    "included", "exclude", "excludes", "excluded", "inclusion", "exclusion",
    "criteria", "criterion", "eligible", "eligibility", "must", "required",
    "require", "requires", "based", "across", "within", "without", "whether",
    "however", "therefore", "thus", "eg", "ie", "al", "doi", "pmid",
}


def norm_space(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def split_sentences(text):
    text = norm_space(text)
    if not text:
        return []
    parts = re.split(r"(?<=[.!?。！？;；])\s+", text)
    return [part.strip() for part in parts if len(part.strip()) >= 20]


def term_hit(term, text):
    term = str(term or "").strip().lower()
    if not term:
        return False
    text_lower = text.lower()
    if re.fullmatch(r"[a-z0-9\-]+", term):
        return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])",
                         text_lower) is not None
    return term in text_lower


def criterion_hits(criterion, title, abstract, full_text):
    terms = [term for term in (criterion.get("keywords") or []) if term]
    title_hits = sum(1 for term in terms if term_hit(term, title))
    body = (abstract or "") + " " + (full_text or "")
    body_hits = sum(1 for term in terms if term_hit(term, body))
    return title_hits, body_hits


def criterion_match(criterion, title, abstract, full_text):
    """Conservative inclusion match: require a distinctive anchor term.

    Generic words such as "intervention" or "outcome" alone do not satisfy a
    criterion; the text must contain a specific anchor (e.g. "randomized",
    "adults") or enough non-generic hits.
    """
    terms = [term for term in (criterion.get("keywords") or []) if term]
    body = (abstract or "") + " " + (full_text or "")
    anchors = [term for term in terms
               if term not in GENERIC_CRITERION_TERMS and len(term) >= 3]
    body_hits = sum(1 for term in terms if term_hit(term, body))
    anchor_hits = sum(1 for term in anchors if term_hit(term, body))
    criterion_text = (criterion.get("text") or "").casefold()
    if re.search(r"outcome", criterion_text):
        if re.search(r"outcome[^.]{0,100}(?:was|were)?\s*not\s+"
                     r"(?:measured|reported|assessed)|did\s+not\s+"
                     r"(?:measure|report|assess)[^.]{0,80}outcome", body, re.I):
            return "violated"
    if anchors:
        return "matched" if anchor_hits >= 1 and body_hits >= 1 else "unknown"
    return "matched" if body_hits >= 1 else "unknown"


def has_any(pattern, text):
    return bool(pattern.search(text or ""))


def design_fit(criteria, cluster):
    text = " ".join([cluster.get("title") or "",
                     cluster.get("abstract") or "",
                     cluster.get("full_text") or "",
                     " ".join(cluster.get("publication_types") or [])])
    criteria_text = " ".join(criterion.get("text") or "" for criterion in criteria)
    wants_rct = bool(re.search(r"randomi[sz]ed|rct|controlled trial", criteria_text,
                               re.I))
    wants_review = bool(re.search(r"systematic review|meta-analysis", criteria_text,
                                  re.I))
    text_design = DESIGN_RE.search(text)
    if wants_rct:
        if has_any(ANIMAL_RE, text) or has_any(NON_PRIMARY_RE, text):
            return "mismatch"
        if has_any(REVIEW_RE, text) or re.search(
                r"\breview\b|meta-analysis|protocol", text, re.I):
            return "mismatch"
        if re.search(r"randomi[sz]ed|randomi[sz]ation|rct|controlled trial", text,
                     re.I):
            return "match"
        if text_design:
            return "weaker"
        return "unclear"
    if wants_review:
        if REVIEW_RE.search(text):
            return "match"
        if text_design:
            return "acceptable"
        return "unclear"
    if has_any(ANIMAL_RE, text) or has_any(NON_PRIMARY_RE, text):
        return "weaker"
    if text_design:
        return "acceptable"
    return "unclear"


def within_time_range(cluster, time_range):
    if not time_range:
        return None
    years = [int(year) for year in re.findall(r"(?:18|19|20|21)\d{2}",
                                              str(time_range))]
    year = cluster.get("year")
    if len(years) >= 2 and year:
        return min(years) <= year <= max(years)
    if len(years) == 1 and year:
        return year >= years[0]
    return None


def select_evidence(cluster, criteria, max_items=3):
    abstract = cluster.get("abstract") or ""
    full_text = cluster.get("full_text") or ""
    sentences = split_sentences(abstract)
    if len(sentences) < 3 and full_text:
        sentences.extend(split_sentences(full_text[:6000]))
    field = "abstract" if abstract else "full_text"
    record_id = cluster.get("canonical_record_id")
    if not sentences:
        title = cluster.get("title") or ""
        return ([{"field": "title", "quote": title, "record_id": record_id}]
                if title else [])
    essential = [criterion for criterion in criteria
                 if criterion.get("essential", True)]
    limit = max(max_items, len(essential))
    scored = []
    for sentence in sentences:
        base = 0
        for term in [term for criterion in criteria
                     for term in (criterion.get("keywords") or [])]:
            if term_hit(term, sentence):
                base += 2
        if EFFECT_RE.search(sentence):
            base += 4
        if DESIGN_RE.search(sentence):
            base += 2
        if ANIMAL_RE.search(sentence) or CHILD_RE.search(sentence):
            base += 2  # useful trap evidence
        base -= min(2, max(0, len(sentence) - 600) // 200)
        scored.append((base, len(sentence), sentence))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    chosen = []
    seen = set()

    def sentence_score(sentence, criterion):
        score = 0
        for term in criterion.get("keywords") or []:
            if term_hit(term, sentence):
                score += 4
        if EFFECT_RE.search(sentence):
            score += 2
        if DESIGN_RE.search(sentence):
            score += 1
        return score

    # First reserve a best sentence for each criterion when one exists.
    for criterion in criteria:
        candidates = [(sentence_score(sentence, criterion), len(sentence),
                       sentence) for sentence in sentences]
        candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
        if not candidates or candidates[0][0] <= 0:
            continue
        sentence = candidates[0][2]
        key = sentence.casefold()
        if key in seen:
            continue
        seen.add(key)
        chosen.append({
            "field": field,
            "quote": sentence,
            "record_id": record_id,
            "criterion_id": criterion["id"],
            "supports": [criterion["id"]],
        })
        if len(chosen) >= limit:
            break
    # Fill remaining slots with the best overall sentences.
    if len(chosen) < limit:
        for _, _, sentence in scored:
            key = sentence.casefold()
            if key in seen:
                continue
            seen.add(key)
            chosen.append({
                "field": field,
                "quote": sentence,
                "record_id": record_id,
            })
            if len(chosen) >= limit:
                break
    return chosen


def judge_cluster(cluster, criteria, question="", time_range="", taxonomy=None):
    title = cluster.get("title") or ""
    abstract = cluster.get("abstract") or ""
    full_text = cluster.get("full_text") or ""
    body = (abstract + " " + full_text).strip()
    has_text = bool(body)
    essential_inclusion = [criterion for criterion in criteria
                           if criterion.get("type") == "inclusion"
                           and criterion.get("essential", True)]
    essential_exclusion = [criterion for criterion in criteria
                           if criterion.get("type") == "exclusion"
                           and criterion.get("essential", True)]
    status = {}
    matched, violated, unknown = [], [], []
    trap_notes = []
    inclusion_terms = set()
    for criterion in criteria:
        if criterion.get("type") != "exclusion":
            inclusion_terms.update(criterion.get("keywords") or [])

    for criterion in criteria:
        title_hits, body_hits = criterion_hits(criterion, title, abstract,
                                               full_text)
        ctype = criterion.get("type")
        if ctype == "exclusion":
            criterion_text = (criterion.get("text") or "").casefold()
            effective_terms = [
                term for term in (criterion.get("keywords") or [])
                if term not in inclusion_terms and
                term not in GENERIC_EXCLUSION_STOP]
            effective_hits = sum(1 for term in effective_terms
                                 if term_hit(term, body or title))
            trap = False
            if re.search(r"animal|mouse|mice|rat|in vitro|cell line", criterion_text):
                trap = trap or has_any(ANIMAL_RE, body or title)
            if re.search(r"child|pediatric|paediatric|infant|adolescent", criterion_text):
                trap = trap or has_any(CHILD_RE, body or title)
            if re.search(r"review|meta-analysis", criterion_text):
                trap = trap or has_any(REVIEW_RE, body or title)
            if re.search(r"protocol|editorial|comment|letter|case report|"
                         r"not a primary|non-primary|not primary", criterion_text):
                trap = trap or has_any(NON_PRIMARY_RE, body or title)
                if re.search(r"not a primary|non-primary|not primary", criterion_text):
                    trap = trap or has_any(REVIEW_RE, body or title)
            years = [int(year) for year in re.findall(
                r"(?:18|19|20|21)\d{2}", criterion_text)]
            if len(years) >= 2 and cluster.get("year"):
                if not (min(years) <= cluster["year"] <= max(years)):
                    trap = True
            if trap or effective_hits >= 2:
                status[criterion["id"]] = "violated"
                violated.append(criterion["id"])
            else:
                status[criterion["id"]] = "clear"
        else:
            match = criterion_match(criterion, title, abstract, full_text)
            if match == "matched":
                status[criterion["id"]] = "matched"
                matched.append(criterion["id"])
            elif match == "violated":
                status[criterion["id"]] = "violated"
                violated.append(criterion["id"])
            else:
                status[criterion["id"]] = "unknown"
                unknown.append(criterion["id"])

    # Population traps: animal/child text when the criteria require humans/adults.
    criteria_text = " ".join(criterion.get("text") or "" for criterion in criteria)
    if re.search(r"adult|human|patient", criteria_text, re.I):
        if has_any(ANIMAL_RE, body or title):
            trap_notes.append("animal study text under a human/adult criterion")
            for criterion in essential_inclusion:
                if re.search(r"adult|human|patient|popul", criterion.get("text", ""),
                             re.I) and status.get(criterion["id"]) != "violated":
                    status[criterion["id"]] = "violated"
                    if criterion["id"] not in violated:
                        violated.append(criterion["id"])
                    if criterion["id"] in matched:
                        matched.remove(criterion["id"])
                    if criterion["id"] in unknown:
                        unknown.remove(criterion["id"])
        if has_any(CHILD_RE, body or title):
            trap_notes.append("pediatric text under an adult criterion")

    # Design traps.
    design = design_fit(criteria, cluster)
    if design == "mismatch":
        trap_notes.append("design does not match the requested study type")
    if has_any(RETRACTED_RE, body or title):
        trap_notes.append("retracted article text detected")
        for criterion in criteria:
            if criterion.get("type") != "exclusion":
                continue
            if re.search(r"retract", criterion.get("text", ""), re.I):
                status[criterion["id"]] = "violated"
                if criterion["id"] not in violated:
                    violated.append(criterion["id"])

    violated_essential = [cid for cid in violated
                          if cid in {c["id"] for c in essential_exclusion} |
                          {c["id"] for c in essential_inclusion}]
    matched_essential = [cid for cid in matched
                         if cid in {c["id"] for c in essential_inclusion}]
    unknown_essential = [cid for cid in unknown
                         if cid in {c["id"] for c in essential_inclusion}]

    if violated_essential:
        if has_text:
            label = "exclude"
        else:
            label = "pending"
    elif not has_text:
        label = "pending"
    elif not essential_inclusion:
        # No explicit essential inclusion criteria: use keyword coverage against
        # the research question as a weak scope signal.
        question_terms = [term for term in re.findall(
            r"[a-z][a-z0-9\-]{2,}", question.lower()) if term not in STOP][:10]
        question_hits = sum(1 for term in question_terms if term_hit(term, body))
        label = "partial" if question_hits >= 2 else "background"
    elif len(matched_essential) == len(essential_inclusion):
        if design == "mismatch":
            label = "pending"
        elif EFFECT_RE.search(body) and design in ("match", "acceptable"):
            label = "core"
        elif design == "match":
            label = "direct"
        else:
            label = "partial"
    elif matched_essential:
        label = "partial"
    elif has_any(REVIEW_RE, body):
        label = "background"
    else:
        label = "exclude" if not body_hits_any(criteria, title, body) else "pending"

    evidence = select_evidence(cluster, criteria, max_items=max(3, len(criteria)))
    strength = "none"
    joined = " ".join(item.get("quote", "") for item in evidence)
    if EFFECT_RE.search(joined):
        strength = "effect"
    elif DESIGN_RE.search(joined) and len(joined) >= 40:
        strength = "method"
    elif joined:
        strength = "population"
    if not has_text:
        strength = "title_only"

    confidence = 0.45
    if label in ("core", "direct"):
        confidence = 0.55
        if strength == "effect" and design == "match":
            confidence = 0.62
    elif label == "partial":
        confidence = 0.42
    elif label == "background":
        confidence = 0.38
    elif label == "pending":
        confidence = 0.25
    elif label == "exclude":
        confidence = 0.5 if violated_essential else 0.35
    if unknown_essential:
        confidence = min(confidence, 0.45)
    if trap_notes:
        confidence = min(confidence, 0.5)

    reasons = []
    if matched:
        reasons.append("matched %s" % ",".join(matched))
    if violated:
        reasons.append("violated/triggered %s" % ",".join(violated))
    if unknown:
        reasons.append("unknown %s" % ",".join(unknown))
    if not has_text:
        reasons.append("no abstract/full text supplied")
    reasons.extend(trap_notes)
    rationale = ("Auto provisional: " + "; ".join(reasons) +
                 ". Human verification is required before treating this as a "
                 "gold label.")
    needs_human = label == "pending" or bool(trap_notes) or bool(unknown_essential)
    duplicate_note = ""
    if cluster.get("dedup_reasons"):
        duplicate_note = "merged: " + ", ".join(cluster["dedup_reasons"])
    related = cluster.get("possible_related_clusters") or []
    return {
        "cluster_id": cluster["cluster_id"],
        "label": label,
        "matched_criteria": matched,
        "violated_criteria": violated,
        "unknown_criteria": unknown,
        "criterion_status": status,
        "evidence": evidence,
        "evidence_strength": strength,
        "design_fit": design,
        "within_time_range": within_time_range(cluster, time_range),
        "rationale": rationale,
        "confidence": round(confidence, 2),
        "needs_human": needs_human,
        "duplicate_note": duplicate_note,
        "related_report": ", ".join(related) if related else "",
        "conflict_note": "",
        "auto_generated": True,
        "provisional": True,
    }


def body_hits_any(criteria, title, body):
    for criterion in criteria:
        for term in criterion.get("keywords") or []:
            if term_hit(term, body) or term_hit(term, title):
                return True
    return False


def auto_fill(worklist, judgments, taxonomy=None):
    """Return (judgments_with_fallback, auto_count, auto_ids)."""
    clusters = worklist.get("clusters") or []
    criteria = worklist.get("criteria") or []
    question = worklist.get("research_question") or ""
    time_range = worklist.get("time_range") or ""
    by_id = {}
    passthrough = []
    for raw in judgments or []:
        cluster_id = str(raw.get("cluster_id") or raw.get("id") or "")
        if cluster_id:
            by_id[cluster_id] = raw
        else:
            passthrough.append(raw)
    filled = []
    auto_count = 0
    auto_ids = []
    for cluster in clusters:
        raw = by_id.get(cluster["cluster_id"])
        if raw and raw.get("label"):
            filled.append(raw)
            continue
        judgment = judge_cluster(cluster, criteria, question, time_range, taxonomy)
        if raw:
            # Preserve any explicit fields the caller did supply.
            for key, value in raw.items():
                if value not in (None, "", [], {}) and key not in judgment:
                    judgment[key] = value
        filled.append(judgment)
        auto_count += 1
        auto_ids.append(cluster["cluster_id"])
    filled.extend(passthrough)
    return filled, auto_count, auto_ids
