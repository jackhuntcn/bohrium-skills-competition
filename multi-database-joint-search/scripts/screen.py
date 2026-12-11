#!/usr/bin/env python3
"""Evidence-grounded literature screening and ranking helper.

Pure Python 3.8+ standard library. No network, no third-party packages.

Commands
--------
prepare : read a case (JSON/JSONL/CSV/TSV, plus referenced exports), normalize
          records, cluster duplicates/versions, and write a worklist plus a
          judgments template.
assemble: read the worklist and the agent's judgments, verify evidence quotes,
          compute transparent scores, rank deterministically, enforce record
          coverage, and write result.json (honoring output_contract fields).
check   : validate an assembled result against the case and print PASS/FAIL.
selftest: run the bundled synthetic example and edge-case assertions.

The script never invents papers, metadata, quotes, or human decisions. Missing
judgments become `pending` with an explicit warning, not a guessed label.
"""

from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
import json
import math
import os
import re
import sys
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

try:
    from skill_config import (
        all_labels as config_all_labels,
        label_info,
        label_tier,
        load_taxonomy,
        load_weights,
        normalize_label as config_normalize_label,
        ranked_labels,
        review_rules,
    )
    from auto_judge import auto_fill, judge_cluster
    from contract_adapter import apply_contract, check_contract
    from conflicts import (
        apply_conflicts,
        detect_conflicts,
        enforce_label_consistency,
    )
    from pdf_ingest import ingest_pdfs
    MODULES_AVAILABLE = True
except ImportError as _IMPORT_ERROR:  # pragma: no cover - defensive only
    MODULES_AVAILABLE = False
    _IMPORT_MESSAGE = str(_IMPORT_ERROR)

VERSION = "1.0.0"
TAXONOMY = load_taxonomy() if MODULES_AVAILABLE else {}
WEIGHTS = load_weights() if MODULES_AVAILABLE else {}
RANKED_TIERS = tuple(ranked_labels(TAXONOMY)) if MODULES_AVAILABLE else \
    ("core", "direct", "partial", "background")
ALL_LABELS = tuple(config_all_labels(TAXONOMY)) if MODULES_AVAILABLE else \
    ("core", "direct", "partial", "background", "pending", "exclude")
TIER_RANK = {label: label_tier(label, TAXONOMY) if MODULES_AVAILABLE else index
             for index, label in enumerate(ALL_LABELS)}
TIER_POINTS = (WEIGHTS.get("tier_points") if MODULES_AVAILABLE else None) or {
    "core": 45, "direct": 38, "partial": 24, "background": 10,
    "pending": 0, "exclude": 0}
EVIDENCE_RANK = {"effect": 0, "method": 1, "population": 2,
                 "title_only": 3, "none": 4}
EVIDENCE_POINTS = (WEIGHTS.get("evidence_points") if MODULES_AVAILABLE else None) or {
    "effect": 12, "method": 8, "population": 6, "title_only": 2, "none": 0}
DESIGN_RANK = {"match": 0, "acceptable": 1, "weaker": 2, "unclear": 3,
               "mismatch": 4}
DESIGN_POINTS = (WEIGHTS.get("design_points") if MODULES_AVAILABLE else None) or {
    "match": 12, "acceptable": 8, "weaker": 4, "unclear": 2, "mismatch": 0}

STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "these", "those",
    "into", "among", "between", "after", "before", "during", "using", "used",
    "study", "studies", "paper", "papers", "article", "articles", "result",
    "results", "method", "methods", "objective", "objectives", "background",
    "conclusion", "conclusions", "aim", "aims", "purpose", "research",
    "question", "review", "analysis", "data", "were", "was", "are", "is",
    "has", "have", "had", "not", "but", "all", "any", "can", "may", "might",
    "should", "would", "could", "than", "then", "they", "their", "there",
    "which", "who", "whom", "whose", "what", "when", "where", "why", "how",
    "also", "more", "most", "less", "least", "such", "only", "other", "some",
    "each", "both", "either", "neither", "per", "via", "versus", "vs",
    "including", "include", "includes", "included", "exclude", "excludes",
    "excluded", "inclusion", "exclusion", "criteria", "criterion", "eligible",
    "eligibility", "must", "required", "require", "requires", "based",
    "across", "within", "without", "whether", "however", "therefore", "thus",
    "e.g", "i.e", "eg", "ie", "et", "al", "doi", "pmid", "pubmed",
}
CJK_STOP = {"的", "了", "与", "和", "及", "在", "对", "中", "为", "是", "有",
            "研究", "方法", "结果", "文献", "论文", "本文", "我们", "以及",
            "一个", "通过", "进行", "分析", "相关", "基于", "使用", "采用"}

TITLE_KEYS = ("title", "article_title", "articletitle", "document_title",
              "documenttitle", "paper_title", "papertitle", "题名", "标题",
              "name")
ABSTRACT_KEYS = ("abstract", "abstract_text", "abstracttext", "summary",
                 "snippet", "摘要")
FULLTEXT_KEYS = ("full_text", "fulltext", "body_text", "bodytext",
                 "pdf_text", "pdftext", "content")
ID_KEYS = ("record_id", "recordid", "candidate_id", "candidateid", "paper_id",
           "paperid", "article_id", "articleid", "id", "pmid", "pubmed_id",
           "pubmedid", "uid", "key")
DOI_KEYS = ("doi", "DOI")
YEAR_KEYS = ("year", "publication_year", "publicationyear", "pub_year",
             "pubyear", "published", "publishedprint", "publishedonline",
             "publishedother", "issued", "firstpublicationdate",
             "firstpublicationyear", "printpublicationdate",
             "onlinepublicationdate", "datepublished", "date",
             "publication_date", "publicationdate", "年份", "发表年份")
AUTHOR_KEYS = ("authors", "author", "author_fullnames", "authorfullnames",
               "author_names", "authornames", "authorstring", "authorlist",
               "creators", "contributors", "recordauthors", "作者")
VENUE_KEYS = ("venue", "journal", "journalinfo", "journaltitle",
              "journaltitles", "source_title", "sourcetitle", "container",
              "container_title", "containertitle", "publication",
              "publication_name", "publicationname", "期刊", "来源")
SOURCE_KEYS = ("source", "database", "provider", "export_source",
               "exportsource", "来源")
TYPE_KEYS = ("publication_type", "publicationtype", "article_type",
             "articletype", "document_type", "documenttype", "study_design",
             "studydesign", "type")
VERSION_KEYS = ("version", "version_type", "versiontype", "status",
                "publication_status", "publicationstatus", "preprint")

CRITERIA_CONTAINER_KEYS = {
    "candidates", "candidate", "records", "record", "papers", "paper",
    "items", "item", "results", "documents", "document", "hits", "hit",
    "corpus", "search_results", "searchresults", "exports", "articles",
}
INCLUSION_KEYS = {
    "inclusioncriteria", "inclusioncriterion", "inclusion", "include",
    "includes", "eligibility", "eligibilitycriteria", "selectioncriteria",
    "inclusioncriterialist", "纳入标准", "纳入条件",
}
EXCLUSION_KEYS = {
    "exclusioncriteria", "exclusioncriterion", "exclusion", "exclude",
    "excludes", "exclusioncriterialist", "排除标准", "排除条件",
}
QUESTION_KEYS = {
    "researchquestion", "research_question", "question", "query", "objective",
    "aim", "purpose", "研究问题", "检索问题", "问题",
}
SCOPE_KEYS = {
    "scope", "constraints", "constraint", "timerange", "timerange",
    "daterange", "publicationyears", "publicationyear", "population",
    "participants", "intervention", "exposure", "comparator", "comparison",
    "outcomes", "outcome", "studydesign", "studydesigns", "studytypes",
    "publicationtypes", "languages", "language", "geography", "setting",
    "时间范围", "研究对象", "人群", "干预", "结局", "研究设计",
}
K_KEYS = ("k", "top_k", "topk", "required_k", "requiredk", "cutoff")
TIME_KEYS = ("time_range", "timerange", "date_range", "daterange",
             "publication_years", "publicationyears", "year_range",
             "yearrange", "时间范围", "年份范围")


# ---------------------------------------------------------------------------
# small utilities
# ---------------------------------------------------------------------------

def eprint(*args):
    print(*args, file=sys.stderr)


def utcnow():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_text(path):
    return Path(path).read_text(encoding="utf-8-sig")


def read_json(path):
    with open(path, "r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(obj, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp, str(path))
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def norm_key(value):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(value).lower())


def as_text(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "; ".join(as_text(v) for v in value if as_text(v))
    if isinstance(value, dict):
        for key in ("text", "name", "value", "title", "description"):
            if key in value and value[key]:
                return as_text(value[key])
        return json.dumps(value, ensure_ascii=False)
    return str(value).strip()


def norm_space(text):
    text = unicodedata.normalize("NFKC", as_text(text))
    return re.sub(r"\s+", " ", text).strip()


VERSION_PREFIX_RE = re.compile(
    r"^\s*[\[\(]?\s*(?:preprint|medrxiv|biorxiv|research\s+square|ssrn|"
    r"arxiv|chemrxiv|osf\s+preprints|accepted\s+manuscript|"
    r"author\s+manuscript|early\s+view|online\s+ahead\s+of\s+print|"
    r"uncorrected\s+proof)\s*[\]\)]?\s*[:：.\-–]?\s*", re.I)
VERSION_SUFFIX_RE = re.compile(
    r"\s*[\[\(]?\s*(?:preprint|accepted\s+manuscript|author\s+manuscript|"
    r"early\s+view|online\s+ahead\s+of\s+print)\s*[\]\)]?\s*$", re.I)
VERSION_MARK_RE = re.compile(r"\b(?:version|ver\.?|v)\s*\d+(?:\.\d+)*\b", re.I)


def norm_title(text):
    text = unicodedata.normalize("NFKC", as_text(text)).casefold()
    text = VERSION_PREFIX_RE.sub(" ", text)
    text = VERSION_SUFFIX_RE.sub(" ", text)
    text = VERSION_MARK_RE.sub(" ", text)
    text = re.sub(r"[^\w\u4e00-\u9fff]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


TRIAL_ID_RE = re.compile(
    r"\b(?:NCT\d{8}|ISRCTN\d{6,}|ChiCTR[\-\w]+|ACTRN\d{10,}|"
    r"EudraCT\s*\d{4}\-\d{6}\-\d{2}|DRKS\d{8}|UMIN\d{9})\b", re.I)


def record_pmids(record):
    values = set()
    for key in ("pmid", "pubmed_id", "pmcid"):
        raw = record.get(key)
        if raw:
            for value in re.split(r"[,;\s]+", as_text(raw)):
                value = value.strip().lower()
                if value and value != "0":
                    values.add(value)
    return values


def record_trial_ids(record):
    text = " ".join([record.get("title") or "",
                     record.get("abstract") or "",
                     record.get("full_text") or ""])
    return {match.group(0).upper().replace(" ", "")
            for match in TRIAL_ID_RE.finditer(text)}


def norm_doi(text):
    value = as_text(text).strip().lower()
    value = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", value)
    return value.strip().rstrip(".")


def parse_year(value):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        year = int(value)
        return year if 1800 <= year <= 2200 else None
    match = re.search(r"(1[89]\d{2}|20\d{2}|21\d{2})", str(value))
    return int(match.group(1)) if match else None


def clean_markup(value):
    """Strip Crossref/EuropePMC/publisher XML/HTML markup from text fields."""
    text = as_text(value)
    text = re.sub(r"<[^>]+>", " ", text)
    replacements = {"&amp;": "&", "&lt;": "<", "&gt;": ">",
                    "&quot;": '"', "&#39;": "'", "&apos;": "'",
                    "&nbsp;": " ", "&ndash;": "-", "&mdash;": "-"}
    for marker, replacement in replacements.items():
        text = text.replace(marker, replacement)
        text = text.replace(marker.title(), replacement)
    return norm_space(text)


def extract_date(value):
    """Return a compact date string (YYYY, YYYY-MM or YYYY-MM-DD)."""
    if isinstance(value, dict):
        for key in ("date-parts", "date_parts"):
            if value.get(key):
                return extract_date(value.get(key))
        for key in ("iso", "value", "date", "published", "issued"):
            if value.get(key):
                return extract_date(value.get(key))
        text = as_text(value)
    elif isinstance(value, list):
        if not value:
            return ""
        return extract_date(value[0])
    else:
        text = as_text(value)
    match = re.search(r"(1[89]\d{2}|20\d{2}|21\d{2})"
                      r"(?:[-/](0?[1-9]|1[0-2]))?(?:[-/](0?[1-9]|[12]\d|3[01]))?",
                      text)
    if not match:
        return ""
    year = match.group(1)
    month = match.group(2)
    day = match.group(3)
    if month:
        month = month.zfill(2)
        if day:
            return "%s-%s-%s" % (year, month, day.zfill(2))
        return "%s-%s" % (year, month)
    return year


def deep_value(container, names, depth=0):
    if depth > 4 or container is None:
        return None
    if isinstance(container, dict):
        lowered = {norm_key(key): value for key, value in container.items()}
        for name in names:
            key = norm_key(name)
            if key in lowered and lowered[key] not in (None, "", []):
                return lowered[key]
        for value in container.values():
            found = deep_value(value, names, depth + 1)
            if found is not None:
                return found
    elif isinstance(container, list):
        for value in container:
            found = deep_value(value, names, depth + 1)
            if found is not None:
                return found
    return None


def extract_venue_value(value):
    if isinstance(value, dict):
        found = deep_value(value, ("title", "journal", "name", "isoabbrev"))
        return norm_space(found) if found is not None else norm_space(value)
    if isinstance(value, list):
        for item in value:
            text = extract_venue_value(item)
            if text:
                return text
        return ""
    return norm_space(value)


def parse_authors_text(text):
    """Split EuropePMC authorString and similar comma/initial forms safely."""
    text = norm_space(text)
    if not text:
        return []
    if ";" in text or "|" in text:
        return [part.strip() for part in re.split(r"\s*;\s*|\s*\|\s*", text)
                if part.strip()]
    parts = [part.strip() for part in text.split(", ") if part.strip()]
    if len(parts) >= 2:
        def looks(author):
            return bool(re.fullmatch(
                r"[A-Z][A-Za-z'’.-]+(?:\s+(?:[-'][A-Z]\.?|[A-Z]\.?(?:\s*[-'][A-Z]\.?)?))+$",
                author))
        if sum(1 for part in parts if looks(part)) >= max(1, len(parts) - 1):
            return parts
    return [text]


def parse_references(raw):
    references = []
    candidates = []
    if isinstance(raw, dict):
        for key in ("reference", "references", "referenceList", "referencelist",
                    "cited_by", "citedBy"):
            value = raw.get(key)
            if value is not None:
                candidates.append(value)
        # EuropePMC style: {referenceList: {reference: [...]}}
        for key in ("referenceList", "referencelist"):
            nested = deep_value(raw, (key,))
            if nested is None:
                continue
            inner = deep_value(nested, ("reference", "references"))
            if inner is not None:
                candidates.append(inner)
    for candidate in candidates:
        if isinstance(candidate, dict):
            candidate = candidate.get("reference") or candidate.get("references") or []
        if not isinstance(candidate, list):
            continue
        for item in candidate:
            if isinstance(item, str):
                references.append({"raw": item})
            elif isinstance(item, dict):
                references.append({
                    "raw_key": as_text(item.get("key") or item.get("id")),
                    "doi": norm_doi(item.get("doi") or item.get("DOI") or ""),
                    "title": clean_markup(deep_value(
                        item, ("article-title", "articletitle", "title"))),
                    "author": as_text(deep_value(
                        item, ("authorstring", "author", "authors"))),
                    "year": parse_year(deep_value(
                        item, ("year", "pubYear", "published"))),
                    "venue": clean_markup(deep_value(
                        item, ("journal-title", "journaltitle", "journal"))),
                })
        if references:
            break
    return references


def infer_source_system(normalized, locator, record):
    haystack = " ".join([
        str(locator.get("file") or ""), str(locator.get("path") or ""),
        record.get("source") or "", record.get("source_label") or "",
        str(normalized.get("type") or ""),
    ]).casefold()
    if "crossref" in haystack or "message.items" in haystack or             any(key in normalized for key in (
                "containertitle", "publishedprint", "publishedonline", "indexed")):
        return "Crossref"
    if "europepmc" in haystack or "resultlist" in haystack or             any(key in normalized for key in (
                "authorstring", "pmcid", "inepmc", "fulltexturllist")):
        return "EuropePMC"
    if "pubmed" in haystack or "pmid://" in haystack:
        return "PubMed"
    if str(locator.get("file") or "").lower().endswith((".ris", ".bib", ".bibtex")):
        return "LocalImport"
    if "publisher" in haystack or str(locator.get("file") or "").lower().endswith(".pdf"):
        return "Publisher"
    if any(key in normalized for key in ("collections", "tags", "librarycatalog",
                                         "dateadded", "key")) and \
            normalized.get("source") in ("", None):
        return "LocalImport"
    if record.get("source"):
        return record.get("source")
    return "Unknown"


def token_set(text):
    text = unicodedata.normalize("NFKC", as_text(text)).casefold()
    tokens = set()
    for word in re.findall(r"[a-z0-9][a-z0-9\-]+", text):
        if len(word) >= 3 and word not in STOPWORDS and not word.isdigit():
            tokens.add(word)
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        for i in range(len(run) - 1):
            bigram = run[i:i + 2]
            if bigram not in CJK_STOP:
                tokens.add(bigram)
    return tokens


def jaccard(left, right):
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def title_similarity(left, right):
    a, b = norm_title(left), norm_title(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    token_score = jaccard(token_set(a), token_set(b))
    ratio = difflib.SequenceMatcher(None, a, b).ratio()
    return max(token_score, ratio)


def first_author_name(authors):
    if isinstance(authors, list) and authors:
        first = authors[0]
        if isinstance(first, dict):
            family = as_text(first.get("family") or first.get("last") or
                             first.get("name"))
            return family
        return as_text(first)
    text = as_text(authors)
    if not text:
        return ""
    return re.split(r"[;,]", text)[0].strip()


def first_author_key(authors):
    name = first_author_name(authors).casefold()
    name = re.sub(r"[^\w\u4e00-\u9fff]+", " ", name)
    return re.sub(r"\s+", " ", name).strip()


def authors_list(value):
    if isinstance(value, list):
        result = []
        for item in value:
            if isinstance(item, dict):
                name = as_text(item.get("name") or
                               " ".join(filter(None, [
                                   as_text(item.get("given")),
                                   as_text(item.get("family"))])))
                if name:
                    result.append(name)
            else:
                name = as_text(item)
                if name:
                    result.append(name)
        return result
    text = as_text(value)
    if not text:
        return []
    return parse_authors_text(text)


def stable_hash(*parts):
    joined = "\x1f".join(as_text(part) for part in parts)
    return hashlib.sha1(joined.encode("utf-8")).hexdigest()[:12]


def unique_id(base, used):
    base = base or "record"
    candidate = base
    index = 2
    while candidate in used:
        candidate = "%s-%d" % (base, index)
        index += 1
    used.add(candidate)
    return candidate


def is_preprint(record):
    doi = record.get("doi", "")
    venue = (record.get("venue") or "").casefold()
    source = (record.get("source") or "").casefold()
    version = (record.get("version") or "").casefold()
    ptype = (record.get("publication_type") or "").casefold()
    haystack = " ".join([venue, source, version, ptype])
    if doi.startswith(("10.48550/", "10.1101/", "10.21203/", "10.31219/",
                       "10.20944/", "10.31234/", "10.26434/")):
        return True
    return bool(re.search(
        r"preprint|arxiv|biorxiv|medrxiv|research square|researchsquare|"
        r"ssrn|chemrxiv|osf|preprints\.org", haystack))


def is_published(record):
    if is_preprint(record):
        return False
    venue = (record.get("venue") or "").casefold()
    ptype = (record.get("publication_type") or "").casefold()
    if re.search(r"journal|article|proceedings|conference", ptype) and venue:
        return True
    return bool(venue) and not re.search(r"dataset|thesis|report", ptype)


# ---------------------------------------------------------------------------
# discovery and normalization
# ---------------------------------------------------------------------------

def looks_like_candidate(value):
    if not isinstance(value, dict):
        return False
    keys = {norm_key(k) for k in value.keys()}
    has_specific_title = any(norm_key(k) in keys for k in TITLE_KEYS
                             if norm_key(k) != "name")
    has_name_title = "name" in keys
    has_body = any(norm_key(k) in keys for k in ABSTRACT_KEYS + DOI_KEYS + ID_KEYS)
    has_year = any(norm_key(k) in keys for k in YEAR_KEYS)
    if has_specific_title and (has_body or has_year):
        return True
    if has_name_title and (any(norm_key(k) in keys for k in ABSTRACT_KEYS + DOI_KEYS)
                           or has_year):
        return True
    return False


def is_candidate_list(value):
    if not isinstance(value, list) or not value:
        return False
    dicts = [item for item in value if isinstance(item, dict)]
    if not dicts:
        return False
    hits = sum(1 for item in dicts if looks_like_candidate(item))
    return hits >= max(1, int(len(dicts) * 0.6))


def discover_lists(obj, path="", out=None, skip_ids=None):
    if out is None:
        out = []
    if skip_ids is None:
        skip_ids = set()
    if isinstance(obj, str):
        stripped = obj.strip()
        if stripped.startswith("{") or stripped.startswith("["):
            try:
                parsed = json.loads(stripped)
            except Exception:
                return out
            if parsed is not obj:
                return discover_lists(parsed, path, out, skip_ids)
        return out
    if isinstance(obj, dict):
        record_values = [(key, value) for key, value in obj.items()
                         if isinstance(value, dict) and looks_like_candidate(value)]
        if ((len(record_values) >= 2 and
             len(record_values) >= int(len(obj) * 0.6)) or
                (len(record_values) == 1 and len(obj) == 1)) \
                and not looks_like_candidate(obj):
            records = []
            for key, value in record_values:
                item = dict(value)
                if not any(norm_key(alias) in {norm_key(k) for k in item}
                           for alias in ID_KEYS):
                    item["record_id"] = str(key)
                records.append(item)
            out.append((path or "$", records))
            return out
        for key, value in obj.items():
            child_path = "%s.%s" % (path, key) if path else str(key)
            if norm_key(key) in CRITERIA_CONTAINER_KEYS:
                if is_candidate_list(value):
                    out.append((child_path, value))
                    continue
            discover_lists(value, child_path, out, skip_ids)
    elif isinstance(obj, list):
        if id(obj) in skip_ids:
            return out
        if is_candidate_list(obj):
            out.append((path or "$", obj))
            skip_ids.add(id(obj))
            return out
        for index, value in enumerate(obj):
            discover_lists(value, "%s[%d]" % (path, index), out, skip_ids)
    return out


def candidate_records_from_rows(rows, locator_prefix):
    found = []
    for index, row in enumerate(rows):
        if isinstance(row, dict):
            if looks_like_candidate(row):
                found.append((row, "%s[%d]" % (locator_prefix, index)))
            else:
                nested = discover_lists(row, "%s[%d]" % (locator_prefix, index))
                for path, records in nested:
                    for inner_index, record in enumerate(records):
                        found.append((record, "%s[%d]" % (path, inner_index)))
    return found


def parse_ris_records(path):
    records = []
    current = {}
    current_lines = []
    for line in read_text(path).splitlines():
        match = re.match(r"^([A-Z0-9]{2})\s+-\s*(.*)$", line.strip())
        if not match:
            continue
        tag, value = match.group(1), match.group(2).strip()
        if tag == "TY":
            current = {"type": value}
        elif tag == "ER":
            if current:
                records.append(current)
            current = {}
        elif tag in ("TI", "T1"):
            current["title"] = value
        elif tag in ("AU", "A1"):
            current.setdefault("authors", []).append(value)
        elif tag in ("Y1", "PY"):
            current["year"] = value
        elif tag in ("DO", "DI"):
            current["doi"] = value
        elif tag == "AB":
            current["abstract"] = value
        elif tag in ("JO", "JF", "BT"):
            current["journal"] = value
        elif tag in ("VL", "IS", "SP", "EP", "PB", "SN"):
            field = {"VL": "volume", "IS": "issue", "SP": "start_page",
                     "EP": "end_page", "PB": "publisher", "SN": "issn"}[tag]
            current[field] = value
        elif tag == "KW":
            current.setdefault("keywords", []).append(value)
        elif tag == "ID":
            current["record_id"] = value
    if current:
        records.append(current)
    return [(record, {"file": str(path), "path": "ris[%d]" % index})
            for index, record in enumerate(records) if record.get("title")]


def parse_bibtex_value(raw):
    raw = raw.strip()
    if raw.startswith("{") and raw.endswith("}"):
        raw = raw[1:-1]
    raw = re.sub(r"\{([^{}]*)\}", r"\1", raw)
    return clean_markup(raw)


def parse_bibtex_records(path):
    records = []
    text = read_text(path)
    for match in re.finditer(r"@\w+\s*\{\s*([^,\s]+)\s*,(.*?)(?=\n\s*@|\Z)",
                             text, re.S):
        key = match.group(1).strip()
        body = match.group(2)
        entry = {"record_id": key}
        for field_match in re.finditer(
                r"(author|title|journal|year|doi|abstract|volume|issue|"
                r'pages|publisher|url|month)\s*=\s*(\{[^}]*\}|"[^"]*"|[^,\n]+)',
                body, re.I):
            field = field_match.group(1).casefold()
            value = parse_bibtex_value(field_match.group(2))
            if field == "author":
                entry["authors"] = [part.strip() for part in
                                      re.split(r"\s+and\s+", value) if part.strip()]
            else:
                entry[field] = value
        if entry.get("title"):
            records.append(entry)
    return [(record, {"file": str(path), "path": "bibtex[%d]" % index})
            for index, record in enumerate(records)]


def load_records_from_file(path, base_dir):
    path = Path(path)
    if not path.exists():
        return []
    suffix = path.suffix.lower()
    records = []
    try:
        if suffix == ".json":
            data = read_json(path)
            for list_path, values in discover_lists(data):
                for index, record in enumerate(values):
                    records.append((record, {"file": str(path),
                                             "path": "%s[%d]" % (list_path, index)}))
        elif suffix in (".jsonl", ".ndjson"):
            rows = []
            for line_number, line in enumerate(read_text(path).splitlines(), 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append((line_number, json.loads(line)))
                except json.JSONDecodeError:
                    continue
            for line_number, row in rows:
                if isinstance(row, dict) and looks_like_candidate(row):
                    records.append((row, {"file": str(path),
                                          "path": "line %d" % line_number}))
                else:
                    for list_path, values in discover_lists(row, "line %d" % line_number):
                        for index, record in enumerate(values):
                            records.append((record, {"file": str(path),
                                                     "path": "%s[%d]" % (list_path, index)}))
        elif suffix == ".ris":
            records.extend(parse_ris_records(path))
        elif suffix in (".bib", ".bibtex"):
            records.extend(parse_bibtex_records(path))
        elif suffix in (".csv", ".tsv"):
            delimiter = "\t" if suffix == ".tsv" else ","
            with open(path, "r", encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle, delimiter=delimiter)
                for row_number, row in enumerate(reader, 2):
                    normalized = {str(k): v for k, v in row.items() if k is not None}
                    keys = {norm_key(k) for k in normalized.keys()}
                    if any(norm_key(k) in keys for k in TITLE_KEYS):
                        records.append((normalized, {"file": str(path),
                                                     "path": "row %d" % row_number}))
    except Exception as exc:  # noqa: BLE001 - keep discovery resilient
        eprint("warning: could not parse %s: %s" % (path, exc))
    return records


def referenced_paths(obj, base_dir):
    paths = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            lowered = norm_key(key)
            if lowered in ("path", "file", "filename", "localpath") and isinstance(value, str):
                candidate = Path(value)
                if not candidate.is_absolute():
                    candidate = Path(base_dir) / candidate
                if candidate.exists():
                    paths.append(candidate)
            else:
                paths.extend(referenced_paths(value, base_dir))
    elif isinstance(obj, list):
        for value in obj:
            paths.extend(referenced_paths(value, base_dir))
    return paths


def discover_records(case, case_path, input_dir):
    """Return (records, source_files, warnings). Each record is (raw, locator)."""
    warnings = []
    records = []
    seen_files = set()
    if case_path:
        seen_files.add(str(Path(case_path).resolve()))

    if case_path and Path(case_path).suffix.lower() in (".jsonl", ".ndjson", ".csv", ".tsv", ".ris", ".bib", ".bibtex"):
        for record, locator in load_records_from_file(case_path, Path(case_path).parent):
            records.append((record, locator))
    elif isinstance(case, dict):
        for path, values in discover_lists(case):
            for index, record in enumerate(values):
                records.append((record, {"file": str(case_path or "case.json"),
                                         "path": "%s[%d]" % (path, index)}))
        for referenced in referenced_paths(case, Path(case_path).parent if case_path else "."):
            resolved = str(referenced.resolve())
            if resolved in seen_files:
                continue
            seen_files.add(resolved)
            loaded = load_records_from_file(referenced, Path(case_path).parent)
            if loaded:
                warnings.append("read referenced export: %s (%d record(s))"
                                % (referenced, len(loaded)))
                records.extend(loaded)

    input_path = Path(input_dir) if input_dir else None
    if input_path and input_path.is_dir():
        skip_names = {
            "worklist.json", "judgments.json", "judgments_template.json",
            "result.json", "report.md", "submission.md", "skill.md",
            "readme.md", "github_url.txt", "manifest.json",
        }
        for path in sorted(input_path.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix.lower() not in (".json", ".jsonl", ".ndjson", ".csv", ".tsv", ".ris", ".bib", ".bibtex"):
                continue
            if path.name.casefold() in skip_names:
                continue
            resolved = str(path.resolve())
            if resolved in seen_files:
                continue
            seen_files.add(resolved)
            loaded = load_records_from_file(path, input_path)
            if loaded:
                warnings.append("read input file: %s (%d record(s))"
                                % (path, len(loaded)))
                records.extend(loaded)

    if not records:
        warnings.append("no candidate records discovered")
    return records, sorted(seen_files), warnings


def pick_field(normalized, aliases):
    for alias in aliases:
        key = norm_key(alias)
        if key in normalized:
            value = normalized[key]
            if value not in (None, "", []):
                return value
    return None



def parse_list_value(value):
    if value in (None, ""):
        return []
    if isinstance(value, list):
        return [clean_markup(item) for item in value if clean_markup(item)]
    text = clean_markup(value)
    return [part.strip() for part in re.split(r"\s*;\s*|\s*\|\s*", text) if part.strip()]


def canonicalize_records(raw_records):
    used_ids = set()
    records = []
    for index, (raw, locator) in enumerate(raw_records):
        if not isinstance(raw, dict):
            continue
        normalized = {norm_key(k): v for k, v in raw.items() if isinstance(k, str)}
        title = norm_space(clean_markup(pick_field(normalized, TITLE_KEYS)))
        if not title:
            title = "(untitled record)"
        abstract = norm_space(clean_markup(pick_field(normalized, ABSTRACT_KEYS)))
        full_text = norm_space(clean_markup(pick_field(normalized, FULLTEXT_KEYS)))
        raw_id = pick_field(normalized, ID_KEYS)
        doi = norm_doi(pick_field(normalized, DOI_KEYS))
        if raw_id in (None, ""):
            if doi:
                base_id = "doi:" + doi
            else:
                base_id = "rec:" + stable_hash(title, pick_field(normalized, YEAR_KEYS),
                                               first_author_name(pick_field(normalized,
                                                                            AUTHOR_KEYS)))
        else:
            base_id = as_text(raw_id)
        record_id = unique_id(base_id, used_ids)
        authors = authors_list(pick_field(normalized, AUTHOR_KEYS))
        published_date = extract_date(pick_field(normalized, YEAR_KEYS))
        year = parse_year(published_date or pick_field(normalized, YEAR_KEYS))
        venue = norm_space(clean_markup(extract_venue_value(
            pick_field(normalized, VENUE_KEYS))))
        source = norm_space(pick_field(normalized, SOURCE_KEYS))
        publication_type = norm_space(pick_field(normalized, TYPE_KEYS))
        version = norm_space(pick_field(normalized, VERSION_KEYS))
        pmid = as_text(normalized.get("pmid") or normalized.get("pubmedid") or "")
        pubmed_id = as_text(normalized.get("pubmedid") or pmid)
        pmcid = as_text(normalized.get("pmcid") or "")
        record = {
            "record_id": record_id,
            "title": title,
            "abstract": abstract,
            "full_text": full_text,
            "authors": authors,
            "first_author": first_author_name(authors),
            "year": year,
            "venue": venue,
            "doi": doi,
            "source": source,
            "publication_type": publication_type,
            "version": version,
            "pmid": pmid,
            "pubmed_id": pubmed_id,
            "pmcid": pmcid,
            "published_date": published_date,
            "volume": norm_space(pick_field(normalized, ("volume", "vol"))),
            "issue": norm_space(pick_field(normalized, ("issue", "number", "no"))),
            "pages": norm_space(pick_field(normalized, ("pages", "page", "pagestart", "pageend"))),
            "publisher": norm_space(clean_markup(deep_value(raw, ("publisher",)))),
            "journal_abbr": norm_space(clean_markup(deep_value(
                raw, ("isoabbrev", "shortcontainertitle", "journalAbbreviation")))),
            "language": norm_space(pick_field(normalized, ("language", "lang"))),
            "keywords": parse_list_value(pick_field(normalized, ("keywords", "keyword", "keywords_list", "mesh_terms"))),
            "orcids": sorted({match.group(0)
                               for match in re.finditer(r"\d{4}-\d{4}-\d{4}-\d{3}[0-9X]", as_text(raw))}) if re.search(r"\d{4}-\d{4}-\d{4}-\d{3}[0-9X]", as_text(raw)) else [],
            "references": parse_references(raw),
            "source_label": locator.get("source_label") if isinstance(locator, dict) else "",
            "locator": locator,
            "raw": raw,
        }
        record["source_system"] = infer_source_system(normalized, locator, record)
        record["is_preprint"] = is_preprint(record)
        record["is_published"] = is_published(record)
        record["trial_ids"] = sorted(record_trial_ids(record))
        record["missing_fields"] = [
            field for field in ("year", "venue", "doi", "first_author")
            if not record.get(field)
        ]
        if not record.get("abstract") and not record.get("full_text"):
            record["missing_fields"].insert(0, "abstract")
        records.append(record)
    return records


# ---------------------------------------------------------------------------
# duplicate / version clustering
# ---------------------------------------------------------------------------

class DSU:
    def __init__(self, size):
        self.parent = list(range(size))

    def find(self, item):
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, left, right):
        left_root, right_root = self.find(left), self.find(right)
        if left_root != right_root:
            self.parent[right_root] = left_root


def title_numbers(text):
    return {int(value) for value in re.findall(r"\d+", norm_title(text))}


def should_merge(left, right):
    left_doi, right_doi = left.get("doi"), right.get("doi")
    if left_doi and right_doi and left_doi == right_doi:
        return True, "shared DOI"
    if record_pmids(left) & record_pmids(right):
        return True, "shared PMID/PMCID"
    if set(left.get("trial_ids") or []) & set(right.get("trial_ids") or []):
        return True, "shared trial/registry ID"
    sim = title_similarity(left.get("title"), right.get("title"))
    if sim <= 0:
        return False, ""
    same_author = bool(first_author_key(left.get("authors"))) and \
        first_author_key(left.get("authors")) == \
        first_author_key(right.get("authors"))
    left_year, right_year = left.get("year"), right.get("year")
    year_diff = abs(left_year - right_year) if left_year and right_year else None
    left_abs, right_abs = left.get("abstract"), right.get("abstract")
    abstract_sim = (jaccard(token_set(left_abs), token_set(right_abs))
                    if left_abs and right_abs else None)
    version_pair = ((left.get("is_preprint") and right.get("is_published")) or
                    (right.get("is_preprint") and left.get("is_published")))
    exact_title = norm_title(left.get("title")) == norm_title(right.get("title"))
    numbers_differ = title_numbers(left.get("title")) != title_numbers(right.get("title"))
    # Different study numbers/cohort years in otherwise similar titles are usually
    # different papers, not versions. Require near-identical abstracts to override.
    if numbers_differ and not version_pair and             (abstract_sim is None or abstract_sim < 0.95):
        return False, ""
    if version_pair and not exact_title and sim >= 0.75 and             (year_diff is None or year_diff <= 3) and             (same_author or (abstract_sim or 0) >= 0.6) and             (abstract_sim or 0) >= 0.45:
        return True, "preprint/published version title changed"
    if exact_title:
        if (same_author and (year_diff is None or year_diff <= 2) and
                (abstract_sim is None or abstract_sim >= 0.6)):
            return True, "same title + author/year support"
        if abstract_sim is not None and abstract_sim >= 0.9:
            return True, "same title + near-identical abstract"
        if (version_pair and (year_diff is None or year_diff <= 2) and
                (abstract_sim is None or abstract_sim >= 0.5)):
            return True, "preprint/published version"
        return False, ""
    if (sim >= 0.97 and same_author and (year_diff is None or year_diff <= 1)
            and abstract_sim is not None and abstract_sim >= 0.85):
        return True, "near-identical title + abstract/author support"
    if (sim >= 0.92 and same_author and year_diff is not None and year_diff <= 1
            and abstract_sim is not None and abstract_sim >= 0.9):
        return True, "near-identical title + abstract support"
    return False, ""


def build_clusters(records):
    dsu = DSU(len(records))
    merge_reasons = []
    for left in range(len(records)):
        for right in range(left + 1, len(records)):
            merge, reason = should_merge(records[left], records[right])
            if merge:
                dsu.union(left, right)
                merge_reasons.append((left, right, reason))
    groups = {}
    for index in range(len(records)):
        groups.setdefault(dsu.find(index), []).append(index)

    clusters = []
    for number, indices in enumerate(sorted(groups.values(),
                                            key=lambda group: min(group)), 1):
        members = [records[index] for index in indices]
        index_set = set(indices)
        cluster_reasons = [(records[left]["record_id"], records[right]["record_id"],
                            reason)
                           for left, right, reason in merge_reasons
                           if left in index_set and right in index_set]
        clusters.append(make_cluster(number, members, cluster_reasons))
    attach_related_reports(clusters)
    return clusters


def attach_related_reports(clusters):
    """Link plausible same-study reports that were kept separate.

    We do not merge these automatically: a shared author/year and partially
    overlapping abstracts can also be different papers. The link triggers a
    review question instead.
    """
    for cluster in clusters:
        cluster["possible_related_clusters"] = []
    for left_index, left in enumerate(clusters):
        for right in clusters[left_index + 1:]:
            left_author = (left.get("first_author") or "").casefold()
            right_author = (right.get("first_author") or "").casefold()
            same_author = bool(left_author) and left_author == right_author
            shared_trials = (set(left.get("trial_ids") or []) &
                             set(right.get("trial_ids") or []))
            left_year, right_year = left.get("year"), right.get("year")
            year_near = (left_year and right_year and
                         abs(left_year - right_year) <= 2)
            left_abs, right_abs = left.get("abstract"), right.get("abstract")
            abstract_sim = (jaccard(token_set(left_abs), token_set(right_abs))
                            if left_abs and right_abs else 0.0)
            title_sim = title_similarity(left.get("title"), right.get("title"))
            related = False
            if shared_trials:
                related = True
            elif (same_author and year_near and abstract_sim >= 0.55 and
                  title_sim < 0.92):
                related = True
            if related:
                left.setdefault("possible_related_clusters", []).append(
                    right["cluster_id"])
                right.setdefault("possible_related_clusters", []).append(
                    left["cluster_id"])
    for cluster in clusters:
        cluster["possible_related_clusters"] = sorted(
            set(cluster.get("possible_related_clusters") or []))[:5]


def record_quality(record):
    score = 0
    if record.get("is_published") and not record.get("is_preprint"):
        score += 6
    if record.get("abstract"):
        score += 4
    if record.get("full_text"):
        score += 1
    if record.get("doi"):
        score += 2
    if record.get("pmid"):
        score += 1
    if record.get("year"):
        score += 1
    if record.get("authors"):
        score += 1
    if record.get("venue"):
        score += 1
    text = ((record.get("title") or "") + " " + (record.get("abstract") or "")
            ).casefold()
    if not re.search(r"\bretracted\b|\bretraction\b", text):
        score += 3
    return (score, record.get("year") or 0)


def field_values_for(members, field, canonical, normalizer=None):
    values = []
    for member in members:
        value = member.get(field)
        if value in (None, "", []):
            continue
        if isinstance(value, list):
            display = "; ".join(str(item) for item in value)
        else:
            display = str(value)
        key = (normalizer(display) if normalizer else display.casefold().strip())
        if key in {item[0] for item in values}:
            continue
        values.append((key, display))
    return [display for _, display in values]


def abstracts_diverge(abstracts):
    if len(abstracts) < 2:
        return False
    scores = []
    for index in range(len(abstracts)):
        for other in range(index + 1, len(abstracts)):
            scores.append(jaccard(token_set(abstracts[index]),
                                  token_set(abstracts[other])))
    return bool(scores) and min(scores) < 0.4


def enrich_cluster_conflicts(cluster, members, canonical):
    fields = ["title", "year", "venue", "doi", "first_author", "pubmed_id",
              "publication_type", "version"]
    all_values = {field: field_values_for(members, field, canonical)
                  for field in fields}
    canonical_value = {field: canonical.get(field) for field in fields}
    conflicting = [field for field, values in all_values.items() if len(values) > 1]
    abstracts = [member.get("abstract") for member in members
                 if member.get("abstract")]
    if abstracts_diverge(abstracts):
        conflicting.append("abstract")
        all_values["abstract"] = abstracts
    if len(all_values.get("doi") or []) > 1:
        conflicting.append("doi")
    if cluster.get("version_status") == "preprint_and_published":
        conflicting.append("version_status")
    cluster["all_values"] = all_values
    cluster["canonical_value"] = canonical_value
    cluster["conflicting_fields"] = sorted(set(conflicting))
    cluster["variants"] = [
        {
            "record_id": member["record_id"],
            "title": member.get("title"),
            "year": member.get("year"),
            "venue": member.get("venue"),
            "doi": member.get("doi"),
            "pmid": member.get("pmid"),
            "version": member.get("version"),
            "is_preprint": member.get("is_preprint"),
            "is_published": member.get("is_published"),
            "source": member.get("source") or member.get("source_label"),
        }
        for member in members
    ]
    if len(members) <= 1:
        cluster["duplicate_type"] = "single"
    elif cluster.get("version_status") == "preprint_and_published":
        cluster["duplicate_type"] = "preprint_published"
    elif any(reason == "shared DOI" for reason in cluster.get("dedup_reasons") or []):
        cluster["duplicate_type"] = "duplicate_export"
    elif any(reason == "shared PMID/PMCID"
             for reason in cluster.get("dedup_reasons") or []):
        cluster["duplicate_type"] = "duplicate_export"
    elif any(reason == "shared trial/registry ID"
             for reason in cluster.get("dedup_reasons") or []):
        cluster["duplicate_type"] = "multi_report_or_duplicate"
    elif any("near-identical title" in reason
             for reason in cluster.get("dedup_reasons") or []):
        cluster["duplicate_type"] = "title_duplicate"
    else:
        cluster["duplicate_type"] = "duplicate_export"
    cluster["review_question"] = (
        "Resolve conflicting field(s): %s" % ", ".join(cluster["conflicting_fields"])
        if cluster["conflicting_fields"] else None)
    return cluster


def make_cluster(number, members, merge_reasons):
    canonical = max(members, key=lambda record: (record_quality(record),
                                                 record.get("record_id")))
    abstract = canonical.get("abstract")
    abstract_source = canonical["record_id"] if abstract else None
    if not abstract:
        for member in sorted(members, key=lambda r: len(r.get("abstract") or ""),
                             reverse=True):
            if member.get("abstract"):
                abstract = member["abstract"]
                abstract_source = member["record_id"]
                break
    full_text = canonical.get("full_text")
    full_text_source = canonical["record_id"] if full_text else None
    if not full_text:
        for member in sorted(members, key=lambda r: len(r.get("full_text") or ""),
                             reverse=True):
            if member.get("full_text"):
                full_text = member["full_text"]
                full_text_source = member["record_id"]
                break
    titles = {norm_title(member.get("title")) for member in members if member.get("title")}
    dois = {member.get("doi") for member in members if member.get("doi")}
    reasons = {reason for _, _, reason in merge_reasons}
    if len(dois) < sum(1 for member in members if member.get("doi")):
        reasons.add("shared DOI")
    if len(titles) < sum(1 for member in members if member.get("title")):
        reasons.add("same normalized title")
    preprint_members = [member for member in members if member.get("is_preprint")]
    published_members = [member for member in members
                         if member.get("is_published")]
    if preprint_members and published_members:
        reasons.add("preprint/published version")
    if len(members) > 1:
        source_labels = {member.get("source") or member.get("source_label")
                         for member in members}
        if len(source_labels) > 1:
            reasons.add("duplicate export or multiple sources")
    missing = [field for field in ("year", "venue", "doi", "first_author")
               if not canonical.get(field) and
               not any(member.get(field) for member in members)]
    if not any(member.get("abstract") or member.get("full_text")
               for member in members):
        missing.insert(0, "abstract")
    if preprint_members and published_members:
        version_status = "preprint_and_published"
    elif preprint_members:
        version_status = "preprint"
    elif published_members:
        version_status = "published"
    else:
        version_status = "unknown"
    cluster = {
        "cluster_id": "C%03d" % number,
        "record_ids": [member["record_id"] for member in members],
        "canonical_record_id": canonical["record_id"],
        "title": canonical.get("title") or "",
        "abstract": abstract or "",
        "abstract_source": abstract_source,
        "full_text": full_text or "",
        "full_text_source": full_text_source,
        "authors": canonical.get("authors") or [],
        "first_author": canonical.get("first_author") or "",
        "year": canonical.get("year"),
        "venue": canonical.get("venue") or "",
        "doi": canonical.get("doi") or "",
        "doi_list": sorted(dois),
        "pmids": sorted({pmid for member in members
                         for pmid in record_pmids(member)}),
        "trial_ids": sorted({trial for member in members
                             for trial in (member.get("trial_ids") or [])}),
        "possible_related_clusters": [],
        "sources": sorted({member.get("source") or member.get("source_label")
                           for member in members
                           if member.get("source") or member.get("source_label")}),
        "source_labels": sorted({member.get("source_label") for member in members
                                 if member.get("source_label")}),
        "publication_types": sorted({member.get("publication_type") for member in members
                                     if member.get("publication_type")}),
        "version_status": version_status,
        "is_preprint_only": bool(preprint_members) and not published_members,
        "dedup_reasons": sorted(reasons),
        "missing_fields": missing,
        "records": members,
    }
    return enrich_cluster_conflicts(cluster, members, canonical)


# ---------------------------------------------------------------------------
# criteria / lexical hints
# ---------------------------------------------------------------------------

def add_criterion(items, text, ctype, provided_id=None, essential=True,
                  path="", keywords=None):
    text = norm_space(text)
    if not text:
        return
    for item in items:
        if item["text"] == text:
            return
    prefix = {"inclusion": "I", "exclusion": "E", "scope": "S"}.get(ctype, "S")
    count = sum(1 for item in items if item["type"] == ctype) + 1
    if ctype == "scope":
        essential = False
    items.append({
        "id": as_text(provided_id) if provided_id else "%s%d" % (prefix, count),
        "type": ctype,
        "text": text,
        "essential": bool(essential),
        "source_path": path,
        "keywords": keywords or extract_terms(text, limit=8),
    })


def extract_terms(text, limit=10):
    terms = []
    seen = set()
    for word in re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", as_text(text)):
        lowered = word.lower()
        if lowered in STOPWORDS or lowered in seen:
            continue
        seen.add(lowered)
        terms.append(lowered)
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", as_text(text)):
        for i in range(len(run) - 1):
            bigram = run[i:i + 2]
            if bigram in CJK_STOP or bigram in seen:
                continue
            seen.add(bigram)
            terms.append(bigram)
    return terms[:limit]


def criteria_value_to_items(value, ctype, path, items):
    if isinstance(value, str):
        for piece in re.split(r"[\n\r]+|(?<=[;；])\s*", value):
            piece = piece.strip(" -•*\t;；")
            if piece:
                add_criterion(items, piece, ctype, path=path)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            if isinstance(item, dict):
                provided_id = item.get("id") or item.get("criterion_id")
                text = (item.get("text") or item.get("criterion") or
                        item.get("description") or item.get("name") or
                        item.get("value"))
                essential = item.get("essential", item.get("required", True))
                if text:
                    add_criterion(items, text, ctype, provided_id,
                                  essential, "%s[%d]" % (path, index))
                else:
                    for key, nested in item.items():
                        if isinstance(nested, (str, list)):
                            criteria_value_to_items(
                                nested, ctype,
                                "%s[%d].%s" % (path, index, key), items)
            else:
                add_criterion(items, as_text(item), ctype,
                              path="%s[%d]" % (path, index))
    elif isinstance(value, dict):
        provided_id = value.get("id") or value.get("criterion_id")
        text = (value.get("text") or value.get("criterion") or
                value.get("description") or value.get("name") or
                value.get("value"))
        if text and not isinstance(text, (dict, list)):
            add_criterion(items, text, ctype, provided_id,
                          value.get("essential", value.get("required", True)), path)
        else:
            for key, nested in value.items():
                if isinstance(nested, (str, list, dict)):
                    sub_type = ctype
                    lowered = norm_key(key)
                    if lowered in INCLUSION_KEYS:
                        sub_type = "inclusion"
                    elif lowered in EXCLUSION_KEYS:
                        sub_type = "exclusion"
                    criteria_value_to_items(nested, sub_type,
                                            "%s.%s" % (path, key), items)


def criteria_from_task_text(text):
    items = []
    if not text:
        return items
    section = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        heading = re.sub(r"^#{1,6}\s*", "", stripped)
        heading = re.sub(r"^[-*+]\s+", "", heading).strip()
        lowered = heading.casefold()
        if re.search(r"纳入标准|纳入条件|inclusion criteria|eligibility criteria", lowered):
            section = "inclusion"
            remainder = re.split(r"[:：]", heading, maxsplit=1)
            if len(remainder) == 2 and remainder[1].strip():
                for piece in re.split(r"[;；]", remainder[1]):
                    add_criterion(items, piece, "inclusion", path="task.md")
            continue
        if re.search(r"排除标准|排除条件|exclusion criteria", lowered):
            section = "exclusion"
            remainder = re.split(r"[:：]", heading, maxsplit=1)
            if len(remainder) == 2 and remainder[1].strip():
                for piece in re.split(r"[;；]", remainder[1]):
                    add_criterion(items, piece, "exclusion", path="task.md")
            continue
        if re.match(r"^(纳入|inclusion)\b", lowered):
            section = "inclusion"
            remainder = re.split(r"[:：]", heading, maxsplit=1)
            if len(remainder) == 2 and remainder[1].strip():
                for piece in re.split(r"[;；]", remainder[1]):
                    add_criterion(items, piece, "inclusion", path="task.md")
            continue
        if re.match(r"^(排除|exclusion)\b", lowered):
            section = "exclusion"
            remainder = re.split(r"[:：]", heading, maxsplit=1)
            if len(remainder) == 2 and remainder[1].strip():
                for piece in re.split(r"[;；]", remainder[1]):
                    add_criterion(items, piece, "exclusion", path="task.md")
            continue
        is_bullet = bool(re.match(r"^([-*+]|\d+[.)])\s+", stripped))
        if section and is_bullet:
            add_criterion(items, heading, section, path="task.md")
        elif not is_bullet and len(heading) < 120 and heading.endswith((":", "：")) \
                and not re.search(r"纳入|排除|inclusion|exclusion", lowered):
            section = None
    return items


def collect_criteria(case):
    items = []
    question = ""
    time_range = ""
    if not isinstance(case, dict):
        return items, question, time_range

    def walk(obj, path, depth):
        nonlocal question, time_range
        if depth > 6:
            return
        if isinstance(obj, dict):
            for key, value in obj.items():
                lowered = norm_key(key)
                child_path = "%s.%s" % (path, key) if path else str(key)
                if lowered in CRITERIA_CONTAINER_KEYS and is_candidate_list(value):
                    continue
                if lowered in INCLUSION_KEYS and not isinstance(value, dict):
                    criteria_value_to_items(value, "inclusion", child_path, items)
                elif lowered in EXCLUSION_KEYS and not isinstance(value, dict):
                    criteria_value_to_items(value, "exclusion", child_path, items)
                elif lowered in INCLUSION_KEYS:
                    criteria_value_to_items(value, "inclusion", child_path, items)
                elif lowered in EXCLUSION_KEYS:
                    criteria_value_to_items(value, "exclusion", child_path, items)
                elif lowered in QUESTION_KEYS and isinstance(value, str):
                    if not question:
                        question = norm_space(value)
                elif lowered in SCOPE_KEYS:
                    criteria_value_to_items(value, "scope", child_path, items)
                    if lowered in {norm_key(k) for k in TIME_KEYS}:
                        time_range = norm_space(value)
                else:
                    walk(value, child_path, depth + 1)
        elif isinstance(obj, list):
            for index, value in enumerate(obj):
                walk(value, "%s[%d]" % (path, index), depth + 1)

    walk(case, "", 0)
    for key in ("research_question", "researchQuestion", "question", "query",
                "objective", "aim", "purpose"):
        if not question:
            for candidate_key, value in case.items():
                if norm_key(candidate_key) == norm_key(key) and isinstance(value, str):
                    question = norm_space(value)
                    break
    if not question:
        for key, value in case.items():
            if norm_key(key) == "title" and isinstance(value, str):
                question = norm_space(value)
                break
    if not time_range:
        for key, value in case.items():
            if norm_key(key) in {norm_key(k) for k in TIME_KEYS}:
                time_range = norm_space(value)
                break
    return items, question, time_range


def walk_metadata(obj, key_names, depth=0):
    if depth > 6:
        return None
    if isinstance(obj, dict):
        for key, value in obj.items():
            if norm_key(key) in key_names:
                return value
        for key, value in obj.items():
            if norm_key(key) in CRITERIA_CONTAINER_KEYS and is_candidate_list(value):
                continue
            found = walk_metadata(value, key_names, depth + 1)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for value in obj[:50]:
            found = walk_metadata(value, key_names, depth + 1)
            if found is not None:
                return found
    return None


def extract_k(case, worklist=None):
    sources = []
    if isinstance(worklist, dict):
        sources.append(worklist)
    if isinstance(case, dict):
        sources.append(case)
    key_names = {norm_key(k) for k in K_KEYS}
    for source in sources:
        value = walk_metadata(source, key_names)
        if value is not None:
            try:
                number = int(value)
                if number > 0:
                    return number
            except (TypeError, ValueError):
                pass
    return 10


def extract_output_contract(case):
    if not isinstance(case, dict):
        return {}
    key_names = {norm_key(k) for k in (
        "outputcontract", "outputschema", "outputformat", "requiredoutput",
        "expectedoutput")}
    value = walk_metadata(case, key_names)
    return value if value is not None else {}


def lexical_hint(cluster, criteria):
    title = cluster.get("title") or ""
    abstract = cluster.get("abstract") or ""
    title_terms = token_set(title)
    abstract_terms = token_set(abstract)
    matched = []
    title_only = []
    exclusion_hits = []
    for criterion in criteria:
        terms = set(criterion.get("keywords") or [])
        if not terms:
            continue
        in_title = bool(terms & title_terms)
        in_abstract = bool(terms & abstract_terms)
        if in_abstract or in_title:
            matched.append(criterion["id"])
        if in_title and not in_abstract:
            title_only.append(criterion["id"])
        if criterion["type"] == "exclusion" and (in_title or in_abstract):
            exclusion_hits.append(criterion["id"])
    warnings = []
    if title_only:
        warnings.append("title-only match for %s; verify the abstract, not the "
                        "title keyword" % ", ".join(title_only))
    if not abstract and not cluster.get("is_preprint_only"):
        warnings.append("abstract missing; eligibility may need review")
    if cluster.get("version_status") == "preprint_and_published":
        warnings.append("preprint and published version merged; use the "
                        "published record as canonical")
    return {
        "matched_criteria_by_keywords": sorted(set(matched)),
        "title_only_criteria": sorted(set(title_only)),
        "exclusion_keyword_hits": sorted(set(exclusion_hits)),
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# prepare
# ---------------------------------------------------------------------------

def bm25_score(query_terms, document_tokens, corpus_tokens, k1=1.5, b=0.75):
    """Small deterministic BM25 score for recall hints; never drops records."""
    if not query_terms or not document_tokens or not corpus_tokens:
        return 0.0
    document_frequencies = {}
    for tokens in corpus_tokens:
        for term in set(tokens):
            document_frequencies[term] = document_frequencies.get(term, 0) + 1
    total_docs = len(corpus_tokens)
    average_length = sum(len(tokens) for tokens in corpus_tokens) / max(1, total_docs)
    length = len(document_tokens)
    score = 0.0
    counts = {}
    for term in document_tokens:
        counts[term] = counts.get(term, 0) + 1
    for term in query_terms:
        term = str(term).casefold()
        if term not in counts:
            continue
        doc_freq = document_frequencies.get(term, 0)
        idf = math.log(1 + (total_docs - doc_freq + 0.5) / (doc_freq + 0.5))
        tf = counts[term]
        denominator = tf + k1 * (1 - b + b * length / max(1e-9, average_length))
        score += idf * (tf * (k1 + 1)) / max(1e-9, denominator)
    return score


def query_variants(text, limit=12):
    variants = [norm_space(text)] if norm_space(text) else []
    for term in extract_terms(text, limit=limit):
        variants.append(term)
        if "-" in term:
            variants.append(term.replace("-", " "))
    seen = set()
    result = []
    for value in variants:
        key = value.casefold().strip()
        if key and key not in seen:
            seen.add(key)
            result.append(value)
    return result


def build_recall_audit(worklist, normalized):
    clusters = worklist.get("clusters") or []
    criteria = worklist.get("criteria") or []
    question = worklist.get("research_question") or ""
    query_terms = sorted({str(term).casefold()
                          for criterion in criteria
                          for term in (criterion.get("keywords") or [])})
    query_terms.extend(term for term in extract_terms(question, limit=12)
                       if term not in query_terms)
    title_corpus = [token_set(cluster.get("title") or "") for cluster in clusters]
    abstract_corpus = [token_set(cluster.get("abstract") or "")
                       for cluster in clusters]
    full_corpus = [token_set((cluster.get("abstract") or "") + " " +
                             (cluster.get("full_text") or ""))
                   for cluster in clusters]
    judgment_map = {judgment["cluster_id"]: judgment for judgment, _ in normalized}
    audit = []
    for cluster in clusters:
        lexical = cluster.get("lexical") or {}
        judgment = judgment_map.get(cluster["cluster_id"], {})
        label = judgment.get("label")
        keyword_match_but_rejected = bool(
            lexical.get("matched_criteria_by_keywords")) and label == "exclude"
        keyword_match_and_pending = bool(
            lexical.get("matched_criteria_by_keywords")) and label == "pending"
        missed_by_keyword_but_retained = bool(
            label in RANKED_TIERS and
            not lexical.get("matched_criteria_by_keywords"))
        keyword_trap = bool(lexical.get("title_only_criteria") or
                            lexical.get("warnings"))
        audit.append({
            "cluster_id": cluster["cluster_id"],
            "label": label,
            "lexical_criteria_matched": lexical.get("matched_criteria_by_keywords")
            or [],
            "title_only_criteria": lexical.get("title_only_criteria") or [],
            "keyword_trap_warnings": lexical.get("warnings") or [],
            "keyword_match_but_rejected": keyword_match_but_rejected,
            "keyword_match_and_pending": keyword_match_and_pending,
            "missed_by_keyword_but_retained": missed_by_keyword_but_retained,
            "keyword_trap": keyword_trap,
            "bm25_title": round(bm25_score(query_terms, token_set(
                cluster.get("title") or ""), title_corpus), 4),
            "bm25_abstract": round(bm25_score(query_terms, token_set(
                cluster.get("abstract") or ""), abstract_corpus), 4),
            "bm25_fulltext": round(bm25_score(query_terms, token_set(
                (cluster.get("abstract") or "") + " " +
                (cluster.get("full_text") or "")), full_corpus), 4),
            "matching_channels": [
                channel for channel in ("title", "abstract", "full_text")
                if term_set_match(query_terms, cluster, channel)
            ],
            "no_hard_prefilter": True,
        })
    return audit


def term_set_match(query_terms, cluster, channel):
    if channel == "title":
        text = cluster.get("title") or ""
    elif channel == "abstract":
        text = cluster.get("abstract") or ""
    else:
        text = (cluster.get("abstract") or "") + " " + (cluster.get("full_text") or "")
    haystack = token_set(text)
    return any(str(term).casefold() in haystack for term in query_terms)


def find_task_text(case_path, input_dir):
    candidates = []
    if input_dir:
        candidates.append(Path(input_dir) / "task.md")
    if case_path:
        candidates.append(Path(case_path).parent / "task.md")
    seen = set()
    for path in candidates:
        resolved = str(path.resolve()) if path.exists() else str(path)
        if resolved in seen:
            continue
        seen.add(resolved)
        if path.exists():
            try:
                return path, read_text(path)
            except Exception:  # noqa: BLE001
                continue
    return None, ""


def question_from_task(text):
    if not text:
        return ""
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        stripped = re.sub(r"^#{1,6}\s*", "", stripped)
        stripped = re.sub(r"^[-*+]\s+", "", stripped)
        if not stripped or stripped.startswith("|"):
            continue
        lines.append(stripped)
    preferred = [line for line in lines
                 if re.search(r"研究问题|research question|检索问题|objective|"
                              r"question", line, re.I)]
    if preferred:
        return norm_space(preferred[0])[:500]
    for line in lines:
        if 20 <= len(line) <= 500:
            return norm_space(line)[:500]
    return norm_space(lines[0])[:500] if lines else ""


def prepare(case_path, input_dir=None, extra_paths=None, pdf_mode="auto",
            workdir=None):
    case_path = str(case_path) if case_path else ""
    case = {}
    warnings = []
    if case_path:
        try:
            if Path(case_path).suffix.lower() in (".jsonl", ".ndjson", ".csv", ".tsv", ".ris", ".bib", ".bibtex"):
                case = {}
            else:
                case = read_json(case_path)
        except Exception as exc:  # noqa: BLE001
            warnings.append("could not read case file: %s" % exc)
            case = {}
    try:
        raw_records, source_files, discovery_warnings = discover_records(
            case, case_path, input_dir)
    except Exception as exc:  # noqa: BLE001 - discovery must not crash the run
        raw_records, source_files = [], []
        discovery_warnings = ["discovery failed: %s" % exc]
    warnings.extend(discovery_warnings)
    pdf_info = None
    if MODULES_AVAILABLE and pdf_mode in ("on", "auto") and input_dir and \
            Path(input_dir).is_dir():
        pdfs = list(Path(input_dir).rglob("*.pdf"))
        if pdfs and (pdf_mode == "on" or not raw_records):
            pdf_workdir = Path(workdir) if workdir else \
                Path(tempfile.gettempdir()) / "weekly-skill-pdf"
            pdf_info = ingest_pdfs(input_dir, pdf_workdir)
            warnings.extend(pdf_info.get("warnings") or [])
            if pdf_info.get("record_count"):
                for index, record in enumerate(read_json(pdf_info["path"])):
                    raw_records.append((record, {
                        "file": pdf_info["path"], "path": "pdf_records[%d]" % index}))
                source_files.append(pdf_info["path"])
    for extra in extra_paths or []:
        extra = str(extra)
        if not Path(extra).exists():
            warnings.append("extra records file not found: %s" % extra)
            continue
        loaded = load_records_from_file(extra, Path(extra).parent)
        for record, locator in loaded:
            raw_records.append((record, locator))
        if loaded:
            source_files.append(str(Path(extra).resolve()))
            warnings.append("read extra records: %s (%d record(s))" %
                            (extra, len(loaded)))
    if raw_records:
        warnings = [warning for warning in warnings
                    if warning != "no candidate records discovered"]
    records = canonicalize_records(raw_records)
    clusters = build_clusters(records)
    criteria, question, time_range = collect_criteria(case)
    task_path, task_text = find_task_text(case_path, input_dir)
    task_excerpt = norm_space(task_text)[:4000] if task_text else ""
    if not question and task_text:
        question = question_from_task(task_text)
    if not criteria and task_text:
        criteria = criteria_from_task_text(task_text)
    if task_path:
        source_files.append(str(task_path.resolve()))
    k = extract_k(case)
    contract = extract_output_contract(case)
    case_id = ""
    for key, value in (case.items() if isinstance(case, dict) else []):
        if norm_key(key) in ("caseid", "id", "challengeid") and isinstance(value, str):
            case_id = value
            break
    if not case_id:
        case_id = Path(case_path).stem if case_path else "unknown-case"

    for cluster in clusters:
        cluster["lexical"] = lexical_hint(cluster, criteria)
        cluster["judgment_hint"] = (
            "Judge as a study cluster. Check object/population, design, outcome, "
            "time range, and duplicate/version status before choosing a label.")
    record_map = {record["record_id"]: record for record in records}
    for cluster in clusters:
        cluster["records"] = [
            {
                "record_id": member["record_id"],
                "title": member["title"],
                "abstract": member.get("abstract"),
                "full_text": member.get("full_text"),
                "authors": member.get("authors") or [],
                "first_author": member.get("first_author") or "",
                "year": member["year"],
                "venue": member["venue"],
                "doi": member["doi"],
                "pmid": member.get("pmid"),
                "pubmed_id": member.get("pubmed_id"),
                "pmcid": member.get("pmcid"),
                "published_date": member.get("published_date"),
                "volume": member.get("volume"),
                "issue": member.get("issue"),
                "pages": member.get("pages"),
                "publisher": member.get("publisher"),
                "journal_abbr": member.get("journal_abbr"),
                "language": member.get("language"),
                "keywords": member.get("keywords") or [],
                "orcids": member.get("orcids") or [],
                "references": member.get("references") or [],
                "source_system": member.get("source_system"),
                "source": member.get("source"),
                "source_label": member.get("source_label"),
                "publication_type": member.get("publication_type"),
                "version": member.get("version"),
                "is_preprint": member.get("is_preprint"),
                "is_published": member.get("is_published"),
                "missing_fields": member.get("missing_fields"),
                "locator": member.get("locator"),
            }
            for member in cluster["records"]
        ]
    record_audit = [
        {
            "record_id": record["record_id"],
            "title": record["title"],
            "abstract": record["abstract"],
            "full_text": record.get("full_text"),
            "authors": record["authors"],
            "first_author": record["first_author"],
            "year": record["year"],
            "venue": record["venue"],
            "doi": record["doi"],
            "pmid": record.get("pmid"),
            "pubmed_id": record.get("pubmed_id"),
            "pmcid": record.get("pmcid"),
            "published_date": record.get("published_date"),
            "volume": record.get("volume"),
            "issue": record.get("issue"),
            "pages": record.get("pages"),
            "publisher": record.get("publisher"),
            "journal_abbr": record.get("journal_abbr"),
            "language": record.get("language"),
            "keywords": record.get("keywords") or [],
            "orcids": record.get("orcids") or [],
            "references": record.get("references") or [],
            "source_system": record.get("source_system"),
            "source": record.get("source"),
            "source_label": record.get("source_label"),
            "publication_type": record.get("publication_type"),
            "version": record.get("version"),
            "is_preprint": record.get("is_preprint"),
            "is_published": record.get("is_published"),
            "missing_fields": record.get("missing_fields"),
            "locator": record.get("locator"),
        }
        for record in records
    ]
    worklist = {
        "skill": "weekly-skill",
        "version": VERSION,
        "generated_at": utcnow(),
        "case_id": case_id,
        "case_file": str(Path(case_path).resolve()) if case_path else None,
        "task_md": str(task_path.resolve()) if task_path else None,
        "task_excerpt": task_excerpt,
        "source_files": source_files,
        "research_question": question,
        "time_range": time_range,
        "criteria": criteria,
        "query_trace": {
            "research_question": question,
            "criteria_queries": [
                {"criterion_id": criterion["id"],
                 "type": criterion.get("type"),
                 "text": criterion.get("text"),
                 "keywords": criterion.get("keywords") or []}
                for criterion in criteria
            ],
            "query_variants": query_variants(
                question + " " + " ".join(criterion.get("text") or ""
                                          for criterion in criteria)),
            "matching_channels": ["title", "abstract", "full_text", "metadata"],
            "hard_prefilter": False,
            "recall_rule": "screen every supplied record; lexical/BM25 hints "
                           "never remove candidates",
        },
        "k": k,
        "output_contract": contract,
        "candidate_records": len(records),
        "cluster_count": len(clusters),
        "clusters": clusters,
        "records": record_audit,
        "warnings": warnings,
        "pdf_ingest": pdf_info,
        "taxonomy": TAXONOMY if MODULES_AVAILABLE else {},
        "weights": WEIGHTS if MODULES_AVAILABLE else {},
        "judgment_schema": {
            "cluster_id": "string",
            "label": "core | direct | partial | background | pending | exclude",
            "matched_criteria": ["I1"],
            "violated_criteria": ["E1"],
            "unknown_criteria": ["I2"],
            "criterion_status": {"I1": "matched|violated|unknown|clear"},
            "evidence": [{"field": "title|abstract|full_text",
                          "quote": "verbatim span", "record_id": "optional"}],
            "evidence_strength": "effect | method | population | title_only | none",
            "design_fit": "match | acceptable | weaker | unclear | mismatch",
            "within_time_range": "true | false | null",
            "rationale": "why this label; include keyword-trap checks",
            "confidence": "0.0-1.0",
            "needs_human": "boolean",
            "duplicate_note": "optional",
            "related_report": "optional: other record/cluster IDs for the same study",
            "conflict_note": "optional: conflicting labels, metadata, or criteria",
        },
    }
    template = {
        "case_id": case_id,
        "judgments": [
            {
                "cluster_id": cluster["cluster_id"],
                "label": None,
                "matched_criteria": [],
                "violated_criteria": [],
                "unknown_criteria": [],
                "criterion_status": {},
                "evidence": [],
                "evidence_strength": None,
                "design_fit": None,
                "within_time_range": None,
                "rationale": "",
                "confidence": None,
                "needs_human": None,
                "duplicate_note": "",
                "related_report": "",
                "conflict_note": "",
                "provisional": False,
                "auto_generated": False,
            }
            for cluster in clusters
        ],
        "global_notes": "",
    }
    return {
        "case": case,
        "case_id": case_id,
        "worklist": worklist,
        "template": template,
    }


def render_worklist_markdown(worklist):
    lines = []
    lines.append("# Screening worklist: %s" % worklist["case_id"])
    lines.append("")
    if worklist.get("research_question"):
        lines.append("**Research question:** %s" % worklist["research_question"])
        lines.append("")
    if worklist.get("time_range"):
        lines.append("**Time range:** %s" % worklist["time_range"])
        lines.append("")
    lines.append("## Criteria")
    lines.append("")
    if worklist["criteria"]:
        lines.append("| ID | Type | Essential | Text |")
        lines.append("|---|---|---|---|")
        for criterion in worklist["criteria"]:
            lines.append("| %s | %s | %s | %s |" % (
                criterion["id"], criterion["type"],
                "yes" if criterion["essential"] else "no",
                criterion["text"].replace("|", "\\|")[:240]))
    else:
        lines.append("No explicit criteria found; derive them from the research "
                     "question and record the derived criterion IDs in judgments.")
    lines.append("")
    lines.append("## Clusters (%d records -> %d clusters)" % (
        worklist["candidate_records"], worklist["cluster_count"]))
    lines.append("")
    lines.append("| Cluster | Canonical ID | Year | Title | Sources | Missing | Flags |")
    lines.append("|---|---|---|---|---|---|---|")
    for cluster in worklist["clusters"]:
        flags = ", ".join(cluster.get("dedup_reasons") or [])
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            cluster["cluster_id"], cluster["canonical_record_id"],
            cluster.get("year") or "?", (cluster.get("title") or "")[:160].replace("|", "\\|"),
            ", ".join(cluster.get("sources") or []) or "?",
            ", ".join(cluster.get("missing_fields") or []) or "-",
            flags.replace("|", "\\|") or "-"))
    lines.append("")
    lines.append("## Next step")
    lines.append("")
    lines.append("Fill `judgments_template.json` (one judgment per cluster) and "
                 "run `screen.py assemble`. Every evidence quote must be a "
                 "verbatim span of the supplied title or abstract.")
    lines.append("")
    return "\n".join(lines)


def render_judgment_sheet(worklist, abstract_limit=3000):
    lines = []
    lines.append("# Judgment sheet: %s" % worklist.get("case_id"))
    lines.append("")
    lines.append("One block per study cluster. Mark each essential criterion as "
                 "`matched`, `violated` or `unknown`, then choose a label. Every "
                 "quote must be copied verbatim from the title/abstract/full text.")
    lines.append("")
    criteria = worklist.get("criteria") or []
    if criteria:
        lines.append("## Criteria")
        lines.append("")
        for criterion in criteria:
            lines.append("- **%s** [%s, %s] %s" % (
                criterion.get("id"), criterion.get("type"),
                "essential" if criterion.get("essential") else "desirable",
                criterion.get("text")))
        lines.append("")
    for cluster in worklist.get("clusters") or []:
        lines.append("## %s — %s" % (cluster["cluster_id"],
                                     cluster.get("title") or "(untitled)"))
        lines.append("")
        lines.append("- Canonical record: `%s`" % cluster.get("canonical_record_id"))
        lines.append("- Record IDs: %s" % ", ".join(cluster.get("record_ids") or []))
        lines.append("- Year: %s | Venue: %s | DOI: %s" % (
            cluster.get("year") or "?",
            cluster.get("venue") or "?",
            cluster.get("doi") or "?"))
        lines.append("- Sources: %s" % (", ".join(cluster.get("sources") or []) or "?"))
        lines.append("- Version status: %s | Missing: %s" % (
            cluster.get("version_status") or "?",
            ", ".join(cluster.get("missing_fields") or []) or "-"))
        if cluster.get("dedup_reasons"):
            lines.append("- Merge reasons: %s" %
                         ", ".join(cluster.get("dedup_reasons") or []))
        if cluster.get("possible_related_clusters"):
            lines.append("- Possible related reports: %s" %
                         ", ".join(cluster.get("possible_related_clusters") or []))
        lines.append("")
        abstract = (cluster.get("abstract") or "").strip()
        if abstract:
            lines.append("**Abstract:** %s" % abstract[:abstract_limit])
        elif cluster.get("full_text"):
            lines.append("**Full text (excerpt):** %s" %
                         cluster["full_text"][:abstract_limit])
        else:
            lines.append("**Abstract:** (missing; title-only evidence)")
        lines.append("")
        lines.append("**Criterion checklist:**")
        lines.append("")
        for criterion in criteria:
            lines.append("- [ ] %s (%s): matched / violated / unknown" % (
                criterion.get("id"), criterion.get("text")))
        lines.append("")
        lines.append("**Keyword-trap checks:**")
        lines.append("")
        lines.append("- [ ] Same object/population (not animal/child/other disease)?")
        lines.append("- [ ] Eligible design (not review/protocol/comment)?")
        lines.append("- [ ] Outcome is the one the question asks about?")
        lines.append("- [ ] Inside the time window?")
        lines.append("- [ ] Version/duplicate handled, not double-counted?")
        lines.append("")
        evidence = select_sheet_evidence(cluster)
        if evidence:
            lines.append("**Candidate evidence sentences (verify verbatim):**")
            lines.append("")
            for sentence in evidence:
                lines.append("- \"%s\"" % sentence)
            lines.append("")
        lines.append("**Judgment:** label=___ | matched=___ | violated=___ | "
                     "unknown=___ | strength=___ | design=___ | confidence=___")
        lines.append("")
    lines.append("## Next step")
    lines.append("")
    lines.append("Copy `judgments_template.json` to `judgments.json`, fill one "
                 "entry per cluster, then run `screen.py assemble` (or "
                 "`screen.py run` to auto-fill anything you leave blank).")
    lines.append("")
    return "\n".join(lines)


def select_sheet_evidence(cluster, limit=5):
    text = cluster.get("abstract") or cluster.get("full_text") or ""
    sentences = re.split(r"(?<=[.!?。！？;；])\s+", text)
    scored = []
    for sentence in sentences:
        sentence = sentence.strip()
        if len(sentence) < 20:
            continue
        score = 0
        if re.search(r"\d+(\.\d+)?\s*%|95\s*%?\s*ci|p\s*[<=]\s*0?\.\d|"
                     r"reduced|increased|improved|hazard ratio|odds ratio",
                     sentence, re.I):
            score += 3
        if re.search(r"randomi[sz]ed|trial|cohort|participants|patients|"
                     r"adults|children", sentence, re.I):
            score += 2
        scored.append((score, len(sentence), sentence))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    result = []
    for _, _, sentence in scored:
        if sentence not in result:
            result.append(sentence)
        if len(result) >= limit:
            break
    return result


def render_template_csv(template):
    rows = ["cluster_id,label,matched_criteria,violated_criteria,unknown_criteria,"
            "criterion_status,evidence,evidence_strength,design_fit,"
            "within_time_range,rationale,confidence,needs_human,duplicate_note,"
            "related_report,conflict_note"]
    for item in template.get("judgments") or []:
        rows.append("%s,,,,,,,,,,,,,,,," % item.get("cluster_id"))
    return "\n".join(rows) + "\n"


def compact_worklist(worklist, limit=1200):
    compact = {
        "case_id": worklist.get("case_id"),
        "research_question": worklist.get("research_question"),
        "time_range": worklist.get("time_range"),
        "criteria": worklist.get("criteria"),
        "k": worklist.get("k"),
        "output_contract": worklist.get("output_contract"),
        "candidate_records": worklist.get("candidate_records"),
        "cluster_count": worklist.get("cluster_count"),
        "clusters": [],
        "warnings": worklist.get("warnings"),
    }
    for cluster in worklist.get("clusters") or []:
        item = dict(cluster)
        item["abstract"] = (cluster.get("abstract") or "")[:limit]
        item["full_text"] = (cluster.get("full_text") or "")[:limit]
        item["records"] = [
            dict(record,
                 abstract=(record.get("abstract") or "")[:limit],
                 full_text=(record.get("full_text") or "")[:limit])
            for record in cluster.get("records") or []
        ]
        compact["clusters"].append(item)
    return compact


def command_prepare(args):
    extra = getattr(args, "extra", None) or []
    result = prepare(args.case, args.input_dir, extra_paths=extra,
                     pdf_mode=getattr(args, "pdf", "auto"),
                     workdir=args.workdir)
    workdir = Path(args.workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    worklist_path = workdir / "worklist.json"
    template_path = workdir / "judgments_template.json"
    markdown_path = workdir / "worklist.md"
    sheet_path = workdir / "judgment_sheet.md"
    csv_path = workdir / "judgments_template.csv"
    compact_path = workdir / "worklist_compact.json"
    write_json(worklist_path, result["worklist"])
    write_json(template_path, result["template"])
    write_json(compact_path, compact_worklist(result["worklist"]))
    write_text(markdown_path, render_worklist_markdown(result["worklist"]))
    write_text(sheet_path, render_judgment_sheet(result["worklist"]))
    write_text(csv_path, render_template_csv(result["template"]))
    print(json.dumps({
        "status": "ok",
        "case_id": result["case_id"],
        "records": result["worklist"]["candidate_records"],
        "clusters": result["worklist"]["cluster_count"],
        "criteria": len(result["worklist"]["criteria"]),
        "pdf_ingest": result["worklist"].get("pdf_ingest"),
        "worklist": str(worklist_path),
        "worklist_compact": str(compact_path),
        "worklist_markdown": str(markdown_path),
        "judgment_sheet": str(sheet_path),
        "judgments_template": str(template_path),
        "judgments_template_csv": str(csv_path),
        "warnings": result["worklist"]["warnings"],
    }, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------------------
# assemble
# ---------------------------------------------------------------------------

LABEL_ALIASES = {
    "core": "core", "关键": "core", "核心": "core", "核心证据": "core",
    "direct": "direct", "直接相关": "direct", "relevant": "direct",
    "include": "direct", "retain": "direct", "keep": "direct",
    "保留": "direct",
    "partial": "partial", "间接相关": "partial", "indirect": "partial",
    "部分相关": "partial",
    "background": "background", "背景": "background", "背景资料": "background",
    "method": "background", "方法参考": "background",
    "pending": "pending", "review": "pending", "待定": "pending",
    "待复核": "pending", "maybe": "pending",
    "uncertain": "pending", "needs_review": "pending",
    "exclude": "exclude", "excluded": "exclude", "排除": "exclude",
    "irrelevant": "exclude", "不相关": "exclude", "reject": "exclude",
}
STRENGTH_ALIASES = {
    "effect": "effect", "outcome": "effect", "result": "effect",
    "method": "method", "design": "method",
    "population": "population", "object": "population", "participant": "population",
    "title_only": "title_only", "title": "title_only", "weak": "title_only",
    "none": "none", "na": "none",
}
DESIGN_ALIASES = {
    "match": "match", "strong": "match", "eligible": "match",
    "acceptable": "acceptable", "ok": "acceptable",
    "weaker": "weaker", "weak": "weaker",
    "unclear": "unclear", "unknown": "unclear", "na": "unclear",
    "mismatch": "mismatch", "wrong": "mismatch", "ineligible": "mismatch",
}


def normalize_label(value):
    if value is None:
        return None
    if MODULES_AVAILABLE:
        label = config_normalize_label(value, TAXONOMY)
        if label:
            return label
    key = norm_key(value)
    return LABEL_ALIASES.get(key, LABEL_ALIASES.get(as_text(value).strip().lower()))


def parse_bool(value):
    if isinstance(value, bool):
        return value
    lowered = str(value or "").strip().casefold()
    if lowered in ("true", "yes", "1", "y"):
        return True
    if lowered in ("false", "no", "0", "n"):
        return False
    return None


def parse_list(value):
    if isinstance(value, list):
        return value
    if not value:
        return []
    return [part.strip() for part in re.split(r"[,;，；|]+", str(value))
            if part.strip()]


def load_judgments(path):
    if str(path).lower().endswith(".csv"):
        rows = []
        with open(path, "r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                if not row.get("cluster_id"):
                    continue
                evidence = row.get("evidence") or ""
                evidence_items = []
                for piece in re.split(r"\s*\|\|\s*|\s*;\s*", evidence):
                    piece = piece.strip().strip('"')
                    if piece:
                        evidence_items.append({"field": "abstract",
                                               "quote": piece})
                criterion_status = {}
                raw_status = (row.get("criterion_status") or "").strip()
                if raw_status.startswith("{"):
                    try:
                        criterion_status = json.loads(raw_status)
                    except ValueError:
                        criterion_status = {}
                rows.append({
                    "cluster_id": row.get("cluster_id"),
                    "label": row.get("label") or None,
                    "matched_criteria": parse_list(row.get("matched_criteria")),
                    "violated_criteria": parse_list(row.get("violated_criteria")),
                    "unknown_criteria": parse_list(row.get("unknown_criteria")),
                    "criterion_status": criterion_status,
                    "evidence": evidence_items,
                    "evidence_strength": row.get("evidence_strength") or None,
                    "design_fit": row.get("design_fit") or None,
                    "within_time_range": parse_bool(row.get("within_time_range")),
                    "rationale": row.get("rationale") or "",
                    "confidence": row.get("confidence") or None,
                    "needs_human": parse_bool(row.get("needs_human")),
                    "duplicate_note": row.get("duplicate_note") or "",
                    "related_report": row.get("related_report") or "",
                    "conflict_note": row.get("conflict_note") or "",
                })
        return rows
    data = read_json(path)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("judgments", "results", "decisions", "labels"):
            if isinstance(data.get(key), list):
                return data[key]
        if all(isinstance(value, dict) for value in data.values()):
            return [dict(value, cluster_id=value.get("cluster_id", key))
                    for key, value in data.items()]
    raise ValueError("judgments file must be a list or contain a judgments list")


def verify_quote(quote, cluster, preferred_field=None):
    quote = norm_space(quote)
    if not quote:
        return None
    candidates = []
    fields = ([preferred_field] if preferred_field
              else ["abstract", "full_text", "title"])
    for fallback in ("title", "abstract", "full_text"):
        if fallback not in fields:
            fields.append(fallback)
    for field in fields:
        if not field:
            continue
        for member in [{"record_id": cluster["canonical_record_id"],
                        "title": cluster.get("title", ""),
                        "abstract": cluster.get("abstract", ""),
                        "full_text": cluster.get("full_text", "")}] + \
                [{"record_id": record["record_id"],
                  "title": record.get("title", ""),
                  "abstract": record.get("abstract", ""),
                  "full_text": record.get("full_text", "")}
                 for record in cluster.get("records", [])]:
            text = norm_space(member.get(field) or "")
            if not text:
                continue
            candidates.append((field, member["record_id"], text))
    lowered_quote = quote.casefold()
    for field, record_id, text in candidates:
        if lowered_quote in text.casefold():
            return {"field": field, "quote": quote, "record_id": record_id,
                    "verified": True, "match": "exact"}
    for field, record_id, text in candidates:
        sentences = [part.strip() for part in re.split(
            r"(?<=[.!?。！？;；])\s+", text) if part.strip()]
        best = None
        best_score = 0.0
        for sentence in sentences:
            score = difflib.SequenceMatcher(
                None, lowered_quote, sentence.casefold()).ratio()
            if score > best_score:
                best, best_score = sentence, score
        if best and best_score >= 0.86:
            return {"field": field, "quote": best, "record_id": record_id,
                    "verified": True, "match": "fuzzy_corrected"}
    return {"field": preferred_field, "quote": quote, "record_id": None,
            "verified": False, "match": "unverified"}


def infer_strength(judgment, evidence, cluster):
    provided = judgment.get("evidence_strength")
    if provided:
        key = norm_key(provided)
        if key in STRENGTH_ALIASES:
            return STRENGTH_ALIASES[key]
    joined = " ".join(item.get("quote", "") for item in evidence).casefold()
    if re.search(r"\d+(\.\d+)?\s*%|95\s*%?\s*ci|p\s*[<=]\s*0?\.\d|"
                 r"hazard ratio|odds ratio|risk ratio|\brr\b|\bor\b|\bhr\b|"
                 r"mean difference|effect size|reduced|increased|improved",
                 joined):
        return "effect"
    if re.search(r"randomi[sz]ed|trial|cohort|case-control|cross-sectional|"
                 r"systematic review|meta-analysis|participants|patients|"
                 r"we (?:sampled|recruited|enrolled)", joined):
        return "method"
    if joined:
        return "population"
    if cluster.get("abstract"):
        return "none"
    return "none"


def infer_design_fit(judgment, cluster):
    provided = judgment.get("design_fit")
    if provided:
        key = norm_key(provided)
        if key in DESIGN_ALIASES:
            return DESIGN_ALIASES[key]
    return "unclear"


def infer_time_fit(judgment, cluster, time_range):
    provided = judgment.get("within_time_range")
    if isinstance(provided, bool):
        return provided
    if isinstance(provided, str):
        lowered = provided.strip().lower()
        if lowered in ("true", "yes", "1"):
            return True
        if lowered in ("false", "no", "0"):
            return False
    if not time_range:
        return None
    years = [int(year) for year in re.findall(r"(?:18|19|20|21)\d{2}", time_range)]
    year = cluster.get("year")
    if len(years) >= 2 and year:
        low, high = min(years), max(years)
        return low <= year <= high
    if len(years) == 1 and year:
        return year >= years[0]
    return None


def completeness_score(cluster, weights=None):
    weights = weights or WEIGHTS or {}
    fields = weights.get("completeness_fields") or [
        "doi", "year", "venue", "abstract", "first_author"]
    cap = int(weights.get("completeness_cap", 5))
    return min(cap, sum(1 for field in fields if cluster.get(field)))


def infer_relevance_vector(judgment, cluster, criteria, strength, design,
                           within_time):
    provided = judgment.get("relevance_vector") or {}
    if not isinstance(provided, dict):
        provided = {}
    vector = {}
    for field in ("population_match", "object_match", "intervention_match",
                  "primary_outcome_match", "design_match", "time_match",
                  "conflict_free", "version_status", "evidence_directness",
                  "sample_size"):
        if field in provided:
            vector[field] = provided[field]
        else:
            vector[field] = None
    vector["design_match"] = provided.get("design_match",
                                          True if design == "match" else
                                          False if design == "mismatch" else None)
    vector["time_match"] = provided.get("time_match", within_time)
    vector["confidence"] = judgment.get("confidence")
    vector["evidence_directness"] = provided.get(
        "evidence_directness",
        "direct" if strength == "effect" else
        "method" if strength == "method" else
        "population" if strength == "population" else "unknown")
    vector["conflict_free"] = provided.get(
        "conflict_free", not (judgment.get("conflict_flags") or []))
    vector["version_status"] = provided.get("version_status",
                                            cluster.get("version_status"))
    return vector


def vector_adjustment(vector, weights):
    configured = weights.get("vector_weights") or {}
    adjustment = 0
    for field, default_weight in (("population_match", 3),
                                  ("object_match", 2),
                                  ("intervention_match", 3),
                                  ("primary_outcome_match", 4)):
        value = vector.get(field)
        weight = int(configured.get(field, default_weight))
        if value is True:
            adjustment += weight
        elif value is False:
            adjustment -= int(configured.get(field + "_penalty", 1))
    if vector.get("evidence_directness") == "direct":
        adjustment += int(configured.get("evidence_directness_direct", 1))
    elif vector.get("evidence_directness") == "indirect":
        adjustment -= int(configured.get("evidence_directness_indirect", 1))
    if vector.get("conflict_free") is True:
        adjustment += int(configured.get("conflict_free", 0))
    elif vector.get("conflict_free") is False:
        adjustment -= int(configured.get("conflict_free_penalty", 1))
    return max(-8, min(12, adjustment))


def score_cluster(judgment, cluster, criteria, time_range, weights=None):
    weights = weights or WEIGHTS or {}
    label = judgment["label"]
    matched = judgment.get("matched_criteria") or []
    criterion_map = {item["id"]: item for item in criteria}
    essential_matched = [cid for cid in matched
                         if criterion_map.get(cid, {}).get("essential", False)]
    essential_inclusion = {item["id"] for item in criteria
                           if item.get("type") == "inclusion" and
                           item.get("essential", True)}
    essential_exclusion = {item["id"] for item in criteria
                           if item.get("type") == "exclusion" and
                           item.get("essential", True)}
    matched_inclusion = set(matched) & essential_inclusion
    violated = set(judgment.get("violated_criteria") or [])
    unknown = set(judgment.get("unknown_criteria") or [])
    evidence = judgment.get("evidence") or []
    strength = infer_strength(judgment, evidence, cluster)
    design = infer_design_fit(judgment, cluster)
    if isinstance(judgment.get("design_fit"), str):
        key = judgment["design_fit"].strip().casefold()
        design = DESIGN_ALIASES.get(key, design)
    if isinstance(judgment.get("evidence_strength"), str):
        key = judgment["evidence_strength"].strip().casefold()
        strength = STRENGTH_ALIASES.get(key, strength)
    within_time = infer_time_fit(judgment, cluster, time_range)
    per_match = int(weights.get("criteria_per_essential_match", 4))
    criteria_cap = int(weights.get("criteria_cap", 20))
    recency_points = weights.get("recency_points") or {
        "inside": 6, "unknown": 2, "outside": 0, "no_range": 6}
    if not time_range:
        recency = int(recency_points.get("no_range", 6))
    elif within_time is True:
        recency = int(recency_points.get("inside", 6))
    elif within_time is False:
        recency = int(recency_points.get("outside", 0))
    else:
        recency = int(recency_points.get("unknown", 2))
    breakdown = {
        "tier": int((weights.get("tier_points") or TIER_POINTS).get(label, 0)),
        "criteria": min(criteria_cap, per_match * len(essential_matched)),
        "evidence": int((weights.get("evidence_points") or EVIDENCE_POINTS)
                        .get(strength, 0)),
        "design": int((weights.get("design_points") or DESIGN_POINTS)
                      .get(design, 0)),
        "recency": recency,
        "completeness": completeness_score(cluster, weights),
    }
    base_score = sum(breakdown.values())

    vector = infer_relevance_vector(judgment, cluster, criteria, strength,
                                    design, within_time)
    vector_adj = vector_adjustment(vector, weights)
    key_paper = (
        label in ("core", "direct")
        and bool(essential_inclusion)
        and essential_inclusion.issubset(matched_inclusion)
        and not ((violated | unknown) & essential_inclusion)
        and not (violated & essential_exclusion)
        and strength == "effect"
        and design == "match"
        and within_time is not False
        and cluster.get("version_status") != "preprint"  # prefer formal but do not require
        and not judgment.get("material_conflict")
    )
    key_paper_bonus = int(weights.get("key_paper_bonus", 4)) if key_paper else 0
    breakdown["vector"] = vector_adj
    breakdown["key_paper"] = key_paper_bonus
    score = max(0, min(100, base_score + vector_adj + key_paper_bonus))
    return {
        "score": score,
        "raw_score": base_score,
        "score_breakdown": breakdown,
        "essential_matched": essential_matched,
        "evidence_strength": strength,
        "design_fit": design,
        "within_time_range": within_time,
        "relevance_vector": vector,
        "key_paper": key_paper,
    }


def normalize_judgment(raw, cluster, criteria=None):
    label = normalize_label(raw.get("label"))
    matched = raw.get("matched_criteria") or []
    violated = raw.get("violated_criteria") or []
    unknown = raw.get("unknown_criteria") or []
    if isinstance(matched, str):
        matched = [part.strip() for part in re.split(r"[,;，；\s]+", matched) if part.strip()]
    if isinstance(violated, str):
        violated = [part.strip() for part in re.split(r"[,;，；\s]+", violated) if part.strip()]
    if isinstance(unknown, str):
        unknown = [part.strip() for part in re.split(r"[,;，；\s]+", unknown) if part.strip()]
    criterion_status = raw.get("criterion_status") or {}
    if isinstance(criterion_status, dict):
        criterion_types = {item["id"]: item.get("type", "scope")
                           for item in (criteria or [])}

        def add_unique(bucket, value):
            if value and value not in bucket:
                bucket.append(value)

        matched_set = {"matched", "pass", "passed", "included", "yes",
                       "supported", "present"}
        violated_set = {"violated", "fail", "failed", "excluded", "no",
                        "triggered", "present"}
        unknown_set = {"unknown", "unclear", "unresolved", "missing",
                       "notreported", "not_reported"}
        for criterion_id, status in criterion_status.items():
            key = norm_key(status)
            ctype = criterion_types.get(criterion_id)
            if key in matched_set:
                if ctype == "exclusion":
                    add_unique(violated, criterion_id)
                else:
                    add_unique(matched, criterion_id)
            elif key in violated_set:
                add_unique(violated, criterion_id)
            elif key in unknown_set:
                add_unique(unknown, criterion_id)
    evidence = raw.get("evidence") or []
    if isinstance(evidence, str):
        evidence = [{"field": "abstract", "quote": evidence}]
    normalized_evidence = []
    warnings = []
    for item in evidence:
        if isinstance(item, str):
            item = {"field": "abstract", "quote": item}
        if not isinstance(item, dict):
            continue
        verified = verify_quote(item.get("quote"), cluster, item.get("field"))
        if verified and verified.get("verified"):
            if verified.get("match") == "fuzzy_corrected":
                warnings.append("%s: corrected a near-match quote to the actual "
                                "sentence" % cluster["cluster_id"])
            if item.get("record_id") and not verified.get("record_id"):
                verified["record_id"] = item.get("record_id")
            verified["locator"] = item.get("locator")
            for optional_key in ("criterion_id", "criterion_ids", "supports",
                                 "supports_criteria", "condition", "criterion"):
                if item.get(optional_key):
                    verified[optional_key] = item.get(optional_key)
            normalized_evidence.append(verified)
        else:
            warnings.append("%s: dropped an unverifiable evidence quote: %r" %
                            (cluster["cluster_id"], norm_space(item.get("quote"))[:120]))
    confidence = raw.get("confidence")
    try:
        confidence = float(confidence) if confidence is not None else None
    except (TypeError, ValueError):
        confidence = None
    if confidence is not None:
        confidence = max(0.0, min(1.0, confidence))
    needs_human = raw.get("needs_human")
    if needs_human is None:
        needs_human = label == "pending"
    return {
        "cluster_id": cluster["cluster_id"],
        "label": label,
        "matched_criteria": matched,
        "violated_criteria": violated,
        "unknown_criteria": unknown,
        "criterion_status": criterion_status,
        "evidence": normalized_evidence,
        "evidence_strength": raw.get("evidence_strength"),
        "design_fit": raw.get("design_fit"),
        "within_time_range": raw.get("within_time_range"),
        "rationale": norm_space(raw.get("rationale") or raw.get("reason") or ""),
        "confidence": confidence,
        "needs_human": bool(needs_human),
        "duplicate_note": norm_space(raw.get("duplicate_note") or ""),
        "related_report": norm_space(
            raw.get("related_report") or raw.get("related_reports") or
            raw.get("related_records") or ""),
        "conflict_note": norm_space(
            raw.get("conflict") or raw.get("conflict_note") or
            raw.get("conflicts") or ""),
        "provisional": bool(raw.get("provisional")),
        "auto_generated": bool(raw.get("auto_generated")),
        "override": bool(raw.get("override")),
        "warnings": warnings,
    }


def build_ranked_item(judgment, cluster, score_data, position):
    return {
        "rank": position,
        "tie_group": None,
        "score": score_data["score"],
        "score_breakdown": score_data["score_breakdown"],
        "relevance_label": judgment["label"],
        "label": judgment["label"],
        "decision": "keep",
        "cluster_id": cluster["cluster_id"],
        "paper_id": cluster["canonical_record_id"],
        "id": cluster["canonical_record_id"],
        "record_ids": cluster["record_ids"],
        "ids": cluster["record_ids"],
        "title": cluster.get("title", ""),
        "authors": cluster.get("authors") or [],
        "first_author": cluster.get("first_author", ""),
        "year": cluster.get("year"),
        "venue": cluster.get("venue", ""),
        "doi": cluster.get("doi", ""),
        "sources": cluster.get("sources") or [],
        "matched_criteria": judgment.get("matched_criteria") or [],
        "violated_criteria": judgment.get("violated_criteria") or [],
        "evidence": judgment.get("evidence") or [],
        "reason": judgment.get("rationale", ""),
        "rationale": judgment.get("rationale", ""),
        "confidence": judgment.get("confidence"),
        "needs_human": judgment.get("needs_human", False),
        "duplicate_note": judgment.get("duplicate_note", ""),
        "evidence_strength": score_data["evidence_strength"],
        "design_fit": score_data["design_fit"],
        "within_time_range": score_data["within_time_range"],
        "version_status": cluster.get("version_status"),
        "dedup_reasons": cluster.get("dedup_reasons") or [],
        "missing_fields": cluster.get("missing_fields") or [],
        "provenance": [record.get("locator") for record in cluster.get("records", [])],
        "related_report": None,
    }


def contract_field_names(contract):
    if isinstance(contract, list):
        return [as_text(item) for item in contract if as_text(item)]
    if isinstance(contract, dict):
        names = []
        for key in ("required_fields", "requiredFields", "fields"):
            if isinstance(contract.get(key), list):
                names.extend(as_text(item) for item in contract[key] if as_text(item))
        properties = contract.get("properties")
        if isinstance(properties, dict):
            names.extend(str(key) for key in properties.keys())
        if isinstance(contract.get("required"), list):
            names.extend(as_text(item) for item in contract["required"]
                         if as_text(item))
        if names:
            seen = set()
            return [name for name in names
                    if not (name in seen or seen.add(name))]
        ignored = {"description", "version", "notes", "note", "schema",
                   "examples", "example", "type", "title", "properties",
                   "required", "additionalproperties", "$schema", "definitions"}
        return [str(key) for key in contract.keys()
                if norm_key(key) not in ignored]
    return []


def contract_alias(name, result):
    key = norm_key(name)
    aliases = {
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
        "duplicates": "duplicate_clusters", "duplicateclusters": "duplicate_clusters",
        "dedup": "duplicate_clusters",
        "method": "method", "methods": "method", "audit": "method",
        "trace": "method", "provenance": "candidates",
        "limitations": "uncertainties", "uncertainty": "uncertainties",
        "uncertainties": "uncertainties",
        "warnings": "warnings", "k": "k",
    }
    return aliases.get(key)


def apply_output_contract(result, contract):
    warnings = []
    if not contract:
        return warnings
    result["output_contract"] = contract
    for name in contract_field_names(contract):
        if name in result:
            continue
        alias = contract_alias(name, result)
        if alias and alias in result:
            result[name] = result[alias]
        else:
            result[name] = None
            warnings.append("output_contract field %r has no canonical mapping; "
                            "set it manually from the canonical block" % name)
    return warnings


def build_report(result):
    lines = []
    lines.append("# Screening report: %s" % result.get("case_id"))
    lines.append("")
    lines.append("Status: **%s**" % result.get("status"))
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    summary = result.get("summary", {})
    for key in ("records_input", "clusters", "core", "direct", "partial",
                "background", "pending", "excluded", "ranked", "k",
                "top_k_returned", "coverage_complete"):
        if key in summary:
            lines.append("- %s: %s" % (key, summary[key]))
    lines.append("")
    lines.append("## Top ranked")
    lines.append("")
    for item in result.get("ranked_results", []):
        lines.append("%d. [%s] %s (%s) — score %s" % (
            item["rank"], item["relevance_label"], item.get("title"),
            item.get("year") or "?", item.get("score")))
        if item.get("reason"):
            lines.append("   - %s" % item["reason"])
    if result.get("review_queue"):
        lines.append("")
        lines.append("## Review queue")
        lines.append("")
        for item in result["review_queue"]:
            lines.append("- %s [%s] %s — %s" % (
                item.get("cluster_id"), item.get("relevance_label"),
                item.get("title"), "; ".join(item.get("review_reasons") or [])))
    if result.get("excluded"):
        lines.append("")
        lines.append("## Excluded")
        lines.append("")
        for item in result["excluded"]:
            lines.append("- %s %s — %s" % (
                item.get("cluster_id"), item.get("title"),
                "; ".join(item.get("exclusion_reasons") or [])))
    if result.get("uncertainties"):
        lines.append("")
        lines.append("## Uncertainties")
        lines.append("")
        for note in result["uncertainties"]:
            lines.append("- %s" % note)
    if result.get("warnings"):
        lines.append("")
        lines.append("## Warnings")
        lines.append("")
        for note in result["warnings"]:
            lines.append("- %s" % note)
    lines.append("")
    return "\n".join(lines)


def assemble(worklist, judgments, k_override=None, auto_missing=True,
             taxonomy=None, weights=None):
    taxonomy = taxonomy or TAXONOMY or {}
    weights = weights or WEIGHTS or {}
    clusters = worklist["clusters"]
    criteria = worklist.get("criteria") or []
    time_range = worklist.get("time_range") or ""
    cluster_map = {cluster["cluster_id"]: cluster for cluster in clusters}
    judgment_map = {}
    warnings = []
    for raw in judgments:
        cluster_id = as_text(raw.get("cluster_id") or raw.get("id"))
        if cluster_id not in cluster_map:
            warnings.append("judgment for unknown cluster %r ignored" % cluster_id)
            continue
        if cluster_id in judgment_map:
            warnings.append("duplicate judgment for %s; kept the first" % cluster_id)
            continue
        judgment_map[cluster_id] = raw

    auto_ids = []
    if auto_missing and MODULES_AVAILABLE:
        existing = list(judgment_map.values())
        filled, auto_count, auto_ids = auto_fill(worklist, existing, taxonomy)
        for raw in filled:
            cluster_id = as_text(raw.get("cluster_id"))
            if cluster_id and cluster_id not in judgment_map:
                judgment_map[cluster_id] = raw
        if auto_count:
            warnings.append("auto-filled %d missing judgment(s): %s" %
                            (auto_count, ", ".join(auto_ids[:20])))

    normalized = []
    missing_judgments = 0
    all_conflicts = []
    for cluster in clusters:
        raw = judgment_map.get(cluster["cluster_id"])
        if raw is None:
            missing_judgments += 1
            raw = {
                "label": "pending",
                "rationale": "No judgment supplied; held for human review.",
                "confidence": 0.0,
                "needs_human": True,
                "unknown_criteria": [item["id"] for item in criteria
                                     if item.get("essential")],
            }
            warnings.append("missing judgment for %s; marked pending" %
                            cluster["cluster_id"])
        judgment = normalize_judgment(raw, cluster, criteria)
        warnings.extend(judgment.get("warnings") or [])
        if not judgment.get("evidence") and cluster.get("title"):
            judgment["evidence"] = [{
                "field": "title",
                "quote": cluster["title"],
                "record_id": cluster["canonical_record_id"],
                "verified": True,
                "match": "auto_title",
            }]
            warnings.append("%s: no evidence supplied; the title is recorded as "
                            "a minimal locator and the result is partial" %
                            cluster["cluster_id"])
        if judgment["label"] is None:
            judgment["label"] = "pending"
            judgment["needs_human"] = True
            warnings.append("%s had an unknown label; marked pending" %
                            cluster["cluster_id"])
        if judgment["label"] not in ALL_LABELS:
            judgment["label"] = "pending"
        if MODULES_AVAILABLE and not judgment.get("override"):
            judgment, conflicts = enforce_label_consistency(
                judgment, cluster, criteria, taxonomy)
            all_conflicts.extend(conflicts)
            if judgment.get("auto_degraded"):
                warnings.append("%s: label downgraded to pending by the "
                                "consistency check" % cluster["cluster_id"])
        normalized.append((judgment, cluster))

    if MODULES_AVAILABLE:
        all_conflicts = detect_conflicts(
            clusters, [judgment for judgment, _ in normalized], criteria,
            taxonomy)
        conflicts_by_cluster = {}
        for conflict in all_conflicts:
            conflicts_by_cluster.setdefault(conflict.get("cluster_id"), []).append(
                conflict)
        rebuilt_normalized = []
        for judgment, cluster in normalized:
            cluster_conflicts = conflicts_by_cluster.get(
                cluster["cluster_id"], [])
            judgment = dict(judgment)
            judgment["conflict_flags"] = sorted(
                set(judgment.get("conflict_flags") or []) |
                {conflict["type"] for conflict in cluster_conflicts})
            judgment["review_questions"] = sorted(
                {question for question in (judgment.get("review_questions") or [])
                 if question} |
                {conflict.get("review_question") for conflict in cluster_conflicts
                 if conflict.get("review_question")})
            material_conflict = (
                any(conflict.get("severity") in ("high", "medium")
                    for conflict in cluster_conflicts)
                or "unsupported_per_criterion_evidence" in
                judgment["conflict_flags"]
            )
            judgment["material_conflict"] = material_conflict
            relevance_vector = dict(judgment.get("relevance_vector") or {})
            relevance_vector["conflict_free"] = not material_conflict
            judgment["relevance_vector"] = relevance_vector
            rebuilt_normalized.append((judgment, cluster))
        normalized = rebuilt_normalized
    provisional_ids = [
        judgment["cluster_id"] for judgment, _ in normalized
        if judgment.get("auto_generated") or judgment.get("provisional")]
    if provisional_ids:
        auto_ids = sorted(set(auto_ids) | set(provisional_ids))
        warnings.append("provisional/auto-generated judgments present: %s" %
                        ", ".join(provisional_ids[:20]))

    essential_ids = {item["id"] for item in criteria if item.get("essential")}
    rules = review_rules(taxonomy) if MODULES_AVAILABLE else {}
    confidence_threshold = rules.get("always_review_if_confidence_below", 0.5)
    ranked = []
    review = []
    excluded = []
    for judgment, cluster in normalized:
        score_data = score_cluster(judgment, cluster, criteria, time_range,
                                   weights)
        label = judgment["label"]
        info = label_info(label, taxonomy) if MODULES_AVAILABLE else {}
        review_reasons = []
        if label == "pending":
            review_reasons.append("label pending")
        if judgment.get("needs_human"):
            review_reasons.append("flagged for human review")
        if judgment.get("confidence") is not None and \
                judgment["confidence"] < confidence_threshold:
            review_reasons.append("low confidence (%.2f)" % judgment["confidence"])
        if judgment.get("provisional") or judgment.get("auto_generated"):
            review_reasons.append("provisional/auto-generated judgment")
        if judgment.get("unsupported_criteria"):
            review_reasons.append("unsupported per-criterion evidence: %s" %
                                  ", ".join(judgment["unsupported_criteria"]))
        material_missing = [field for field in (cluster.get("missing_fields") or [])
                            if field == "abstract" or
                            (field == "year" and time_range)]
        if material_missing:
            review_reasons.append("missing material metadata: %s" %
                                  ", ".join(material_missing))
        unknown_essential = [cid for cid in judgment.get("unknown_criteria") or []
                             if cid in essential_ids]
        if unknown_essential:
            review_reasons.append("unresolved essential criteria: %s" %
                                  ", ".join(unknown_essential))
        if label == "exclude" and (set(judgment.get("matched_criteria") or []) &
                                   essential_ids):
            review_reasons.append("conflict: matched essential inclusion while excluded")
        if label in RANKED_TIERS and judgment.get("violated_criteria"):
            review_reasons.append("violated criteria on a retained record")
        if judgment.get("related_report"):
            review_reasons.append("related-report link: %s" %
                                  judgment["related_report"])
        if judgment.get("conflict_note"):
            review_reasons.append("conflict noted: %s" % judgment["conflict_note"])
        for flag in judgment.get("conflict_flags") or []:
            reason = "conflict: %s" % flag
            if reason not in review_reasons:
                review_reasons.append(reason)
        item = {
            "cluster_id": cluster["cluster_id"],
            "paper_id": cluster["canonical_record_id"],
            "id": cluster["canonical_record_id"],
            "record_ids": cluster["record_ids"],
            "title": cluster.get("title", ""),
            "year": cluster.get("year"),
            "venue": cluster.get("venue", ""),
            "doi": cluster.get("doi", ""),
            "sources": cluster.get("sources") or [],
            "pmids": cluster.get("pmids") or [],
            "trial_ids": cluster.get("trial_ids") or [],
            "relevance_label": label,
            "label": label,
            "label_zh": info.get("zh", ""),
            "decision": info.get("decision",
                                 "keep" if label in RANKED_TIERS else
                                 "review" if label == "pending" else "exclude"),
            "relevance_class": info.get("relevance_class",
                                        "direct" if label in ("core", "direct")
                                        else "indirect"
                                        if label in ("partial", "background")
                                        else "unclear"
                                        if label == "pending" else "irrelevant"),
            "evidence_role": info.get("evidence_role",
                                      "core_evidence" if label == "core"
                                      else "method_reference"
                                      if label == "partial" else "background"
                                      if label == "background" else
                                      "core_evidence" if label == "direct"
                                      else "none"),
            "matched_criteria": judgment.get("matched_criteria") or [],
            "violated_criteria": judgment.get("violated_criteria") or [],
            "unknown_criteria": judgment.get("unknown_criteria") or [],
            "criterion_status": judgment.get("criterion_status") or {},
            "evidence": judgment.get("evidence") or [],
            "reason": judgment.get("rationale", ""),
            "rationale": judgment.get("rationale", ""),
            "confidence": judgment.get("confidence"),
            "needs_human": judgment.get("needs_human", False),
            "duplicate_note": judgment.get("duplicate_note", ""),
            "related_report": judgment.get("related_report") or None,
            "conflict_note": judgment.get("conflict_note") or None,
            "conflict_flags": judgment.get("conflict_flags") or [],
            "review_questions": judgment.get("review_questions") or [],
            "provisional": bool(judgment.get("provisional")),
            "auto_generated": bool(judgment.get("auto_generated")),
            "auto_degraded": bool(judgment.get("auto_degraded")),
            "version_status": cluster.get("version_status"),
            "possible_related_clusters": cluster.get("possible_related_clusters") or [],
            "score": score_data["score"],
            "raw_score": score_data.get("raw_score"),
            "score_breakdown": score_data["score_breakdown"],
            "relevance_vector": score_data.get("relevance_vector") or {},
            "key_paper": bool(score_data.get("key_paper")),
            "material_conflict": bool(judgment.get("material_conflict")),
            "criterion_evidence": judgment.get("criterion_evidence") or [],
            "unsupported_criteria": judgment.get("unsupported_criteria") or [],
            "evidence_strength": score_data["evidence_strength"],
            "design_fit": score_data["design_fit"],
            "within_time_range": score_data["within_time_range"],
            "missing_fields": cluster.get("missing_fields") or [],
            "provenance": [record.get("locator") for record in cluster.get("records", [])],
        }
        if label in RANKED_TIERS:
            ranked.append((item, score_data, judgment, cluster))
        elif label == "exclude":
            item["decision"] = "exclude"
            item["exclusion_reasons"] = (
                [judgment.get("rationale")] if judgment.get("rationale") else []) + \
                (["violated: %s" % ", ".join(judgment.get("violated_criteria") or [])]
                 if judgment.get("violated_criteria") else [])
            if not item["exclusion_reasons"]:
                item["exclusion_reasons"] = ["excluded by reviewer"]
            item["review_reasons"] = review_reasons
            excluded.append(item)
        else:
            item["decision"] = "review"
            item["provisional_label"] = label
            item["review_reasons"] = review_reasons or ["manual review required"]
            review.append(item)
        if label in RANKED_TIERS and review_reasons:
            review.append(dict(item, decision="review",
                               review_reasons=list(review_reasons)))

    def sort_key(entry):
        item, score_data, judgment, cluster = entry
        year = cluster.get("year") or 0
        published_rank = 0 if (cluster.get("version_status") == "published") else 1
        return (
            -score_data["score"],
            TIER_RANK.get(judgment["label"], 99),
            -len(score_data["essential_matched"]),
            EVIDENCE_RANK.get(score_data["evidence_strength"], 9),
            DESIGN_RANK.get(score_data["design_fit"], 9),
            -year,
            published_rank,
            -completeness_score(cluster, weights),
            cluster["canonical_record_id"],
        )

    ranked.sort(key=sort_key)
    tie_counter = 0
    previous_score = None
    tie_group = None
    for position, entry in enumerate(ranked, 1):
        item = entry[0]
        if entry[1]["score"] != previous_score:
            tie_counter += 1
            tie_group = "T%d" % tie_counter
            previous_score = entry[1]["score"]
        item["rank"] = position
        item["tie_group"] = tie_group
        item["decision"] = "keep"

    k_default = int((weights or {}).get("k_default", 10))
    k = int(k_override) if k_override else int(worklist.get("k") or k_default)
    top_k_items = [entry[0] for entry in ranked[:max(0, k)]]
    expanded_items = []
    if ranked:
        boundary_index = min(k, len(ranked)) - 1
        boundary_score = ranked[boundary_index][1]["score"]
        for entry in ranked:
            item = entry[0]
            if item["rank"] <= k or entry[1]["score"] == boundary_score:
                expanded_items.append(item)
    else:
        expanded_items = []
    if not (weights or {}).get("top_k_expand_boundary_ties", True):
        expanded_items = list(top_k_items)
    expanded = len(expanded_items) > len(top_k_items) and len(expanded_items) > 0

    candidates = []
    for cluster in clusters:
        judgment, _ = next(
            (pair for pair in normalized if pair[1]["cluster_id"] == cluster["cluster_id"]),
            (None, cluster))
        label = judgment["label"] if judgment else "pending"
        for record in cluster.get("records", []):
            candidates.append({
                "record_id": record["record_id"],
                "title": record.get("title"),
                "year": record.get("year"),
                "venue": record.get("venue"),
                "doi": record.get("doi"),
                "source": record.get("source"),
                "source_label": record.get("source_label"),
                "publication_type": record.get("publication_type"),
                "has_full_text": bool(record.get("full_text")),
                "locator": record.get("locator"),
                "cluster_id": cluster["cluster_id"],
                "is_canonical": record["record_id"] == cluster["canonical_record_id"],
                "relevance_label": label,
                "label": label,
                "label_zh": (label_info(label, taxonomy).get("zh", "")
                             if MODULES_AVAILABLE else ""),
                "decision": ("keep" if label in RANKED_TIERS else
                             "review" if label == "pending" else "exclude"),
                "relevance_class": (label_info(label, taxonomy).get(
                    "relevance_class", "") if MODULES_AVAILABLE else ""),
                "evidence_role": (label_info(label, taxonomy).get(
                    "evidence_role", "") if MODULES_AVAILABLE else ""),
                "duplicate_of": (None if record["record_id"] ==
                                 cluster["canonical_record_id"] else
                                 cluster["canonical_record_id"]),
                "version_status": ("preprint" if record.get("is_preprint") else
                                   "published" if record.get("is_published") else
                                   "unknown"),
                "missing_fields": record.get("missing_fields") or [],
                "pmid": record.get("pmid") or "",
                "trial_ids": record.get("trial_ids") or [],
            })

    duplicate_clusters = []
    for cluster in clusters:
        if len(cluster["record_ids"]) > 1:
            duplicate_clusters.append({
                "cluster_id": cluster["cluster_id"],
                "canonical_record_id": cluster["canonical_record_id"],
                "record_ids": cluster["record_ids"],
                "title": cluster.get("title"),
                "reasons": cluster.get("dedup_reasons") or [],
                "version_status": cluster.get("version_status"),
                "doi_list": cluster.get("doi_list") or [],
                "pmids": cluster.get("pmids") or [],
                "trial_ids": cluster.get("trial_ids") or [],
                "possible_related_clusters":
                    cluster.get("possible_related_clusters") or [],
                "duplicate_type": cluster.get("duplicate_type"),
                "conflicting_fields": cluster.get("conflicting_fields") or [],
                "all_values": cluster.get("all_values") or {},
                "canonical_value": cluster.get("canonical_value") or {},
                "variants": cluster.get("variants") or [],
                "review_question": cluster.get("review_question"),
            })

    evidence_log = []
    for item in [entry[0] for entry in ranked] + review + excluded:
        if item.get("evidence"):
            evidence_log.append({
                "cluster_id": item["cluster_id"],
                "paper_id": item["paper_id"],
                "label": item["relevance_label"],
                "relevance_class": item.get("relevance_class"),
                "decision": item.get("decision"),
                "evidence": item["evidence"],
            })

    uncertainties = []
    for cluster in clusters:
        if cluster.get("missing_fields"):
            uncertainties.append("%s missing %s" % (
                cluster["cluster_id"], ", ".join(cluster["missing_fields"])))
        if cluster.get("version_status") == "preprint_and_published":
            uncertainties.append("%s merges preprint and published versions; "
                                 "verify the published record" % cluster["cluster_id"])
        if len(cluster.get("doi_list") or []) > 1:
            uncertainties.append("%s has multiple DOIs: %s" % (
                cluster["cluster_id"], ", ".join(cluster["doi_list"])))
        if cluster.get("possible_related_clusters"):
            uncertainties.append("%s has possible related report(s): %s; verify "
                                 "they are not double-counted" % (
                                     cluster["cluster_id"],
                                     ", ".join(cluster["possible_related_clusters"])))
    if not worklist.get("time_range"):
        uncertainties.append("no explicit time range; recency did not differentiate "
                             "the ranking")
    if expanded:
        uncertainties.append("top-k boundary tie: exact top-k has %d items, the "
                             "expanded boundary group has %d items" %
                             (len(top_k_items), len(expanded_items)))
    if auto_ids:
        uncertainties.append("auto-filled provisional judgments: %s" %
                             ", ".join(auto_ids))
    high_conflicts = [conflict for conflict in all_conflicts
                      if conflict.get("severity") in ("high", "medium")]
    if high_conflicts:
        uncertainties.append("%d material conflict(s) detected; see "
                             "result.conflicts" % len(high_conflicts))

    counts = {label: 0 for label in ALL_LABELS}
    relevance_counts = {}
    evidence_role_counts = {}
    for judgment, cluster in normalized:
        counts[judgment["label"]] = counts.get(judgment["label"], 0) + 1
        info = label_info(judgment["label"], taxonomy) if MODULES_AVAILABLE else {}
        relevance = info.get("relevance_class", "unclear")
        role = info.get("evidence_role", "none")
        relevance_counts[relevance] = relevance_counts.get(relevance, 0) + 1
        evidence_role_counts[role] = evidence_role_counts.get(role, 0) + 1
    status = "ok"
    if not clusters:
        status = "empty"
    elif missing_judgments or auto_ids or provisional_ids or high_conflicts or any(
            w for w in warnings
            if "dropped an unverifiable" in w or "no canonical mapping" in w
            or "no evidence supplied" in w or "downgraded" in w):
        status = "partial"
    elif worklist.get("warnings"):
        status = "partial" if missing_judgments else status

    result = {
        "case_id": worklist.get("case_id"),
        "status": status,
        "research_question": worklist.get("research_question") or "",
        "scope": {
            "criteria": criteria,
            "time_range": time_range or None,
            "source_snapshot": worklist.get("source_files") or [],
        },
        "summary": {
            "records_input": len(candidates),
            "clusters": len(clusters),
            "core": counts.get("core", 0),
            "direct": counts.get("direct", 0),
            "partial": counts.get("partial", 0),
            "background": counts.get("background", 0),
            "pending": counts.get("pending", 0),
            "excluded": counts.get("exclude", 0),
            "ranked": len(ranked),
            "k": k,
            "top_k_returned": len(top_k_items),
            "top_k_expanded": len(expanded_items),
            "top_k_boundary_expanded": expanded,
            "duplicate_clusters": len(duplicate_clusters),
            "records_merged": sum(len(cluster["record_ids"]) - 1
                                  for cluster in clusters),
            "auto_filled": len(auto_ids),
            "conflicts": len(all_conflicts),
            "relevance_classes": relevance_counts,
            "evidence_roles": evidence_role_counts,
            "coverage_complete": False,
        },
        "k": k,
        "ranked_results": [entry[0] for entry in ranked],
        "top_k": top_k_items,
        "top_k_results": top_k_items,
        "top_k_expanded": expanded_items,
        "review_queue": review,
        "excluded": excluded,
        "candidates": candidates,
        "duplicate_clusters": duplicate_clusters,
        "recall_audit": build_recall_audit(worklist, normalized),
        "query_trace": worklist.get("query_trace") or {},
        "evidence_log": evidence_log,
        "uncertainties": uncertainties,
        "warnings": warnings,
        "change_records": [],
        "auto_filled": auto_ids,
        "taxonomy": {
            "version": taxonomy.get("version"),
            "labels": taxonomy.get("labels"),
        },
        "method": {
            "name": "evidence-grounded-screening",
            "version": VERSION,
            "pipeline": ["prepare", "judge", "assemble", "check"],
            "weights": {
                "active_profile": weights.get("active_profile", "balanced"),
                "tier": (weights.get("tier_points") or TIER_POINTS),
                "criteria_per_match": weights.get(
                    "criteria_per_essential_match", 4),
                "criteria_cap": weights.get("criteria_cap", 20),
                "evidence": (weights.get("evidence_points") or EVIDENCE_POINTS),
                "design": (weights.get("design_points") or DESIGN_POINTS),
                "recency": (weights.get("recency_points") or {}),
                "completeness_cap": weights.get("completeness_cap", 5),
            },
            "tie_breakers": weights.get("tie_breakers") or [
                "score", "tier", "essential_criteria", "evidence", "design",
                "year", "published_over_preprint", "completeness", "stable_id"],
            "screening_rules": [
                "one decision per study cluster",
                "missing abstract -> pending unless title clearly fails",
                "explicit exclusion outranks vague inclusion",
                "keyword-trap checks are mandatory",
                "auto-filled judgments are provisional and force status=partial",
            ],
            "generated_by": "weekly-skill/scripts/screen.py",
        },
        "generated_at": utcnow(),
    }
    worklist_record_ids = {record.get("record_id")
                           for record in worklist.get("records", [])
                           if record.get("record_id")}
    cluster_record_ids = {record_id for cluster in clusters
                          for record_id in cluster["record_ids"]}
    candidate_ids = {candidate.get("record_id") for candidate in candidates}
    if worklist_record_ids:
        coverage_complete = (worklist_record_ids == cluster_record_ids ==
                             candidate_ids)
    else:
        coverage_complete = not cluster_record_ids and not candidate_ids
    result["summary"]["coverage_complete"] = coverage_complete
    if MODULES_AVAILABLE:
        result = apply_conflicts(result, all_conflicts)
        contract_warnings = apply_contract(
            result, worklist.get("output_contract") or {})
    else:
        result["conflicts"] = all_conflicts
        contract_warnings = apply_output_contract(
            result, worklist.get("output_contract"))
    result["warnings"].extend(contract_warnings)
    if contract_warnings:
        result["status"] = "partial" if result["status"] != "empty" else "empty"
    if coverage_complete is False:
        result["warnings"].append("coverage check failed: candidate records do not "
                                  "match cluster membership")
        result["status"] = "partial"

    change_records = []
    for cluster_id in auto_ids:
        change_records.append({"type": "auto_filled", "cluster_id": cluster_id,
                               "detail": "conservative provisional judgment"})
    for message in warnings:
        change_records.append({"type": "warning", "message": message})
    for cluster in clusters:
        if len(cluster.get("record_ids") or []) > 1:
            change_records.append({
                "type": "merged_duplicate_cluster",
                "cluster_id": cluster["cluster_id"],
                "record_ids": cluster.get("record_ids") or [],
                "duplicate_type": cluster.get("duplicate_type"),
                "reasons": cluster.get("dedup_reasons") or [],
                "conflicting_fields": cluster.get("conflicting_fields") or [],
            })
    for conflict in result.get("conflicts") or []:
        change_records.append({"type": "conflict", **conflict})
    for item in result.get("ranked_results") or []:
        if item.get("auto_degraded"):
            change_records.append({"type": "auto_degraded",
                                   "cluster_id": item["cluster_id"],
                                   "label": item["label"]})
    result["change_records"] = change_records
    result.setdefault("summary", {})["change_records"] = len(change_records)
    return result


def command_assemble(args):
    if args.worklist:
        worklist = read_json(args.worklist)
    else:
        worklist = prepare(args.case, args.input_dir)["worklist"]
    judgments = load_judgments(args.judgments)
    taxonomy = load_taxonomy() if MODULES_AVAILABLE else {}
    weights = load_weights(getattr(args, "profile", None)) if MODULES_AVAILABLE else {}
    result = assemble(worklist, judgments, args.k,
                      auto_missing=not getattr(args, "strict_missing", False),
                      taxonomy=taxonomy, weights=weights)
    write_json(args.out, result)
    if args.report:
        write_text(args.report, build_report(result))
    print(json.dumps({
        "status": result["status"],
        "case_id": result["case_id"],
        "records": result["summary"]["records_input"],
        "clusters": result["summary"]["clusters"],
        "ranked": result["summary"]["ranked"],
        "pending": result["summary"]["pending"],
        "excluded": result["summary"]["excluded"],
        "top_k_returned": result["summary"]["top_k_returned"],
        "auto_filled": result["summary"].get("auto_filled", 0),
        "conflicts": result["summary"].get("conflicts", 0),
        "output": str(args.out),
        "warnings": len(result["warnings"]),
    }, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------------------
# check
# ---------------------------------------------------------------------------

def check_result(case_path, result_path, input_dir=None, extra_paths=None,
                 pdf_mode="auto"):
    problems = []
    notes = []
    try:
        result = read_json(result_path)
    except Exception as exc:  # noqa: BLE001
        return ["cannot parse result.json: %s" % exc], notes
    try:
        prepared = prepare(case_path, input_dir, extra_paths=extra_paths,
                           pdf_mode=pdf_mode)
        expected_records = {record["record_id"] for record in prepared["worklist"]["records"]}
    except Exception as exc:  # noqa: BLE001
        expected_records = set()
        notes.append("could not re-discover case records: %s" % exc)

    if not result.get("case_id"):
        problems.append("missing case_id")
    if result.get("status") not in ("ok", "partial", "empty", "error"):
        problems.append("invalid status: %r" % result.get("status"))
    candidates = result.get("candidates") or []
    candidate_ids = [candidate.get("record_id") for candidate in candidates]
    if len(candidate_ids) != len(set(candidate_ids)):
        problems.append("duplicate record_id in candidates audit")
    if expected_records and set(candidate_ids) != expected_records:
        missing = expected_records - set(candidate_ids)
        extra = set(candidate_ids) - expected_records
        if missing:
            problems.append("candidate coverage mismatch: missing=%s extra=%s" %
                            (sorted(missing)[:10], sorted(extra)[:10]))
        else:
            notes.append("result includes %d record(s) from additional exports "
                         "not rediscovered without --input-dir: %s" %
                         (len(extra), sorted(extra)[:10]))
    elif expected_records:
        notes.append("candidate coverage matches all %d records" % len(expected_records))
    summary = result.get("summary") or {}
    if summary.get("coverage_complete") is not True and result.get("status") != "error":
        problems.append("summary.coverage_complete is not true")
    if summary.get("records_input") != len(candidates):
        problems.append("summary.records_input != len(candidates)")
    for candidate in candidates:
        if not candidate.get("locator"):
            problems.append("candidate %s has no source locator"
                            % candidate.get("record_id"))
    cluster_ids = {candidate.get("cluster_id") for candidate in candidates}
    summary_clusters = summary.get("clusters")
    if summary_clusters is not None and len(cluster_ids) != summary_clusters:
        problems.append("summary.clusters != distinct candidate cluster_ids")
    decided_clusters = {item.get("cluster_id")
                        for key in ("ranked_results", "review_queue", "excluded")
                        for item in (result.get(key) or [])}
    undecided = cluster_ids - decided_clusters
    if undecided:
        problems.append("clusters without a decision: %s" % sorted(undecided)[:10])
    ranked = result.get("ranked_results") or []
    previous_score = None
    previous_rank = 0
    for item in ranked:
        label = item.get("relevance_label") or item.get("label")
        if label not in RANKED_TIERS:
            problems.append("ranked item %s has non-ranked label %r" %
                            (item.get("cluster_id"), label))
        if item.get("rank") != previous_rank + 1:
            problems.append("rank sequence broken at %r" % item.get("cluster_id"))
        previous_rank = item.get("rank") or previous_rank
        score = item.get("score")
        if not isinstance(score, (int, float)):
            problems.append("ranked item %s has non-numeric score" % item.get("cluster_id"))
        elif previous_score is not None and score > previous_score:
            problems.append("ranking not sorted by score at %s" % item.get("cluster_id"))
        previous_score = score
        if not (item.get("reason") or item.get("rationale")):
            problems.append("ranked item %s has no rationale" % item.get("cluster_id"))
    for item in (result.get("ranked_results") or []) + \
            (result.get("review_queue") or []) + (result.get("excluded") or []):
        if not item.get("evidence"):
            if result.get("status") == "ok":
                problems.append("record %s has no evidence" %
                                item.get("cluster_id"))
            else:
                notes.append("record %s has no evidence (non-ok status)" %
                             item.get("cluster_id"))
        for evidence in item.get("evidence") or []:
            if evidence.get("verified") is not True:
                problems.append("record %s has unverified evidence" %
                                item.get("cluster_id"))
    for item in (result.get("review_queue") or []) + (result.get("excluded") or []):
        if not (item.get("reason") or item.get("rationale") or
                item.get("review_reasons") or item.get("exclusion_reasons")):
            problems.append("record %s has no decision reason" % item.get("cluster_id"))
    for item in (result.get("ranked_results") or []) + \
            (result.get("review_queue") or []) + (result.get("excluded") or []):
        for field in ("decision", "relevance_class", "evidence_role"):
            if not item.get(field):
                problems.append("record %s missing %s" %
                                (item.get("cluster_id"), field))
        if "criterion_evidence" not in item:
            problems.append("record %s missing criterion_evidence" %
                            item.get("cluster_id"))
        if item.get("decision") not in ("keep", "review", "exclude"):
            problems.append("record %s has invalid decision %r" %
                            (item.get("cluster_id"), item.get("decision")))
    contract = result.get("output_contract")
    if contract:
        if MODULES_AVAILABLE:
            contract_problems, contract_notes = check_contract(result)
            problems.extend(contract_problems)
            notes.extend(contract_notes)
        else:
            for name in contract_field_names(contract):
                if name not in result:
                    problems.append("output_contract field %r missing from result" % name)
                elif result.get(name) is None:
                    notes.append("output_contract field %r is null and needs review" % name)
    summary = result.get("summary") or {}
    if result.get("auto_filled") and result.get("status") == "ok":
        problems.append("auto-filled judgments present but status is ok; "
                        "provisional output must be partial")
    if summary.get("auto_filled") and result.get("status") == "ok":
        problems.append("summary.auto_filled > 0 but status is ok")
    if not isinstance(result.get("conflicts"), list):
        problems.append("missing conflicts list")
    if not isinstance(result.get("change_records"), list):
        problems.append("missing change_records list")
    if not isinstance(result.get("recall_audit"), list):
        problems.append("missing recall_audit list")
    if not isinstance(result.get("query_trace"), dict):
        problems.append("missing query_trace block")
    if not result.get("taxonomy"):
        problems.append("missing taxonomy block")
    if not result.get("method"):
        problems.append("missing method block")
    for item in result.get("ranked_results") or []:
        if item.get("relevance_label") == "core" and item.get("unsupported_criteria"):
            problems.append("core record %s has unsupported per-criterion "
                            "evidence" % item.get("cluster_id"))
    if not result.get("uncertainties") and not result.get("warnings"):
        notes.append("no uncertainty/warning entries; confirm that is honest")
    return problems, notes


def command_check(args):
    problems, notes = check_result(
        args.case, args.result, args.input_dir,
        extra_paths=getattr(args, "extra", None) or [],
        pdf_mode=getattr(args, "pdf", "auto"))
    output = {
        "status": "PASS" if not problems else "FAIL",
        "problems": problems,
        "notes": notes,
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


def fallback_screen_result(worklist, exc):
    """Build an honest partial screening result when assemble fails."""
    clusters = worklist.get("clusters") or []
    candidates = []
    review_queue = []
    duplicate_clusters = []
    for cluster in clusters:
        title = cluster.get("title") or ""
        evidence = ([{"field": "title", "quote": title,
                      "record_id": cluster.get("canonical_record_id"),
                      "verified": True, "match": "auto_title"}]
                    if title else [])
        review_queue.append({
            "cluster_id": cluster["cluster_id"],
            "paper_id": cluster.get("canonical_record_id"),
            "id": cluster.get("canonical_record_id"),
            "record_ids": cluster.get("record_ids") or [],
            "title": title,
            "year": cluster.get("year"),
            "venue": cluster.get("venue"),
            "doi": cluster.get("doi"),
            "sources": cluster.get("sources") or [],
            "relevance_label": "pending",
            "label": "pending",
            "label_zh": "待定",
            "decision": "review",
            "relevance_class": "unclear",
            "evidence_role": "none",
            "matched_criteria": [],
            "violated_criteria": [],
            "unknown_criteria": [criterion["id"] for criterion in
                                 (worklist.get("criteria") or [])
                                 if criterion.get("essential")],
            "criterion_status": {},
            "criterion_evidence": [],
            "unsupported_criteria": [],
            "evidence": evidence,
            "reason": "assemble failed; record held for review",
            "rationale": "assemble failed; record held for review",
            "confidence": 0.0,
            "needs_human": True,
            "provisional": True,
            "auto_generated": False,
            "review_reasons": ["assemble_failed"],
            "provenance": [record.get("locator")
                           for record in cluster.get("records") or []],
        })
        if len(cluster.get("record_ids") or []) > 1:
            duplicate_clusters.append({
                "cluster_id": cluster["cluster_id"],
                "canonical_record_id": cluster.get("canonical_record_id"),
                "record_ids": cluster.get("record_ids") or [],
                "title": cluster.get("title"),
                "reasons": cluster.get("dedup_reasons") or [],
                "version_status": cluster.get("version_status"),
                "doi_list": cluster.get("doi_list") or [],
                "pmids": cluster.get("pmids") or [],
                "trial_ids": cluster.get("trial_ids") or [],
            })
        for record in cluster.get("records") or []:
            candidates.append({
                "record_id": record.get("record_id"),
                "title": record.get("title"),
                "year": record.get("year"),
                "venue": record.get("venue"),
                "doi": record.get("doi"),
                "source": record.get("source"),
                "source_label": record.get("source_label"),
                "publication_type": record.get("publication_type"),
                "has_full_text": bool(record.get("full_text")),
                "locator": record.get("locator"),
                "cluster_id": cluster["cluster_id"],
                "is_canonical": record.get("record_id") ==
                cluster.get("canonical_record_id"),
                "relevance_label": "pending",
                "label": "pending",
                "decision": "review",
                "relevance_class": "unclear",
                "evidence_role": "none",
                "duplicate_of": None if record.get("record_id") ==
                cluster.get("canonical_record_id") else
                cluster.get("canonical_record_id"),
                "version_status": ("preprint" if record.get("is_preprint") else
                                   "published" if record.get("is_published")
                                   else "unknown"),
                "missing_fields": record.get("missing_fields") or [],
            })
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
            "records_input": len(candidates),
            "clusters": len(clusters),
            "pending": len(clusters),
            "ranked": 0,
            "k": worklist.get("k") or 10,
            "top_k_returned": 0,
            "top_k_expanded": 0,
            "coverage_complete": bool(candidates),
        },
        "k": worklist.get("k") or 10,
        "ranked_results": [],
        "top_k": [],
        "top_k_results": [],
        "top_k_expanded": [],
        "review_queue": review_queue,
        "excluded": [],
        "candidates": candidates,
        "duplicate_clusters": duplicate_clusters,
        "recall_audit": build_recall_audit(worklist, []),
        "query_trace": worklist.get("query_trace") or {},
        "evidence_log": [{"cluster_id": item["cluster_id"],
                          "paper_id": item["paper_id"],
                          "label": "pending",
                          "evidence": item["evidence"]}
                         for item in review_queue if item.get("evidence")],
        "conflicts": [],
        "change_records": [{"type": "assemble_failed",
                            "message": str(exc)}],
        "uncertainties": ["assemble failed: %s" % exc],
        "warnings": ["assemble failed: %s" % exc],
        "auto_filled": [],
        "taxonomy": {"version": TAXONOMY.get("version") if isinstance(TAXONOMY, dict) else None,
                     "labels": TAXONOMY.get("labels") if isinstance(TAXONOMY, dict) else {}},
        "method": {"name": "evidence-grounded-screening",
                   "version": VERSION,
                   "pipeline": ["prepare", "fallback"],
                   "generated_by": "weekly-skill/scripts/screen.py"},
        "generated_at": utcnow(),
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
        prepared = prepare(args.case, args.input_dir,
                           extra_paths=getattr(args, "extra", None) or [],
                           pdf_mode=getattr(args, "pdf", "auto"),
                           workdir=args.workdir)
    except Exception as exc:  # noqa: BLE001 - always leave an honest artifact
        result = {
            "case_id": Path(args.case).stem,
            "status": "error",
            "error": str(exc),
            "warnings": ["prepare failed: %s" % exc],
            "uncertainties": ["no screening result could be assembled"],
            "method": {"name": "evidence-grounded-screening",
                       "version": VERSION, "pipeline": ["run"]},
            "generated_at": utcnow(),
        }
        write_json(out, result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1
    worklist = prepared["worklist"]
    template = prepared["template"]
    write_json(workdir / "worklist.json", worklist)
    write_json(workdir / "judgments_template.json", template)
    write_json(workdir / "worklist_compact.json", compact_worklist(worklist))
    write_text(workdir / "worklist.md", render_worklist_markdown(worklist))
    write_text(workdir / "judgment_sheet.md", render_judgment_sheet(worklist))
    write_text(workdir / "judgments_template.csv", render_template_csv(template))

    judgments_path = getattr(args, "judgments", None)
    if not judgments_path:
        candidate = workdir / "judgments.json"
        if candidate.exists():
            judgments_path = str(candidate)
    judgments = load_judgments(judgments_path) if judgments_path else []
    if getattr(args, "no_auto", False):
        used = judgments
        auto_ids = []
    else:
        used, auto_count, auto_ids = auto_fill(worklist, judgments, TAXONOMY)
    write_json(workdir / "judgments_used.json", {
        "case_id": worklist.get("case_id"),
        "auto_filled": auto_ids,
        "judgments": used,
    })
    weights = load_weights(getattr(args, "profile", None)) if MODULES_AVAILABLE else {}
    try:
        result = assemble(worklist, used, getattr(args, "k", None),
                          auto_missing=False, taxonomy=TAXONOMY, weights=weights)
    except Exception as exc:  # noqa: BLE001 - never crash without an artifact
        result = fallback_screen_result(worklist, exc)
        auto_ids = []
    if auto_ids and result.get("status") != "partial":
        result["auto_filled"] = auto_ids
        result["summary"]["auto_filled"] = len(auto_ids)
        result.setdefault("warnings", []).append(
            "auto-filled provisional judgments: %s" % ", ".join(auto_ids))
        if result.get("status") == "ok":
            result["status"] = "partial"
    result["run"] = {
        "judgments_source": str(judgments_path) if judgments_path else None,
        "auto_filled": auto_ids,
        "no_auto": bool(getattr(args, "no_auto", False)),
        "workdir": str(workdir),
    }
    write_json(out, result)
    if getattr(args, "report", None):
        write_text(args.report, build_report(result))
    problems, notes = check_result(args.case, out, args.input_dir,
                                   extra_paths=getattr(args, "extra", None) or [],
                                   pdf_mode=getattr(args, "pdf", "auto"))
    print(json.dumps({
        "status": result["status"],
        "case_id": result["case_id"],
        "records": result["summary"]["records_input"],
        "clusters": result["summary"]["clusters"],
        "ranked": result["summary"]["ranked"],
        "pending": result["summary"]["pending"],
        "excluded": result["summary"]["excluded"],
        "auto_filled": result["summary"].get("auto_filled", 0),
        "conflicts": result["summary"].get("conflicts", 0),
        "top_k_returned": result["summary"]["top_k_returned"],
        "check": "PASS" if not problems else "FAIL",
        "check_problems": problems,
        "output": str(out),
        "workdir": str(workdir),
        "warnings": len(result.get("warnings") or []),
    }, ensure_ascii=False, indent=2))
    return 0


def command_finalize(args):
    result_path = Path(args.result)
    try:
        result = read_json(result_path)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "error", "error": str(exc)},
                         ensure_ascii=False, indent=2))
        return 1
    prepared = prepare(args.case, args.input_dir,
                       extra_paths=getattr(args, "extra", None) or [],
                       pdf_mode=getattr(args, "pdf", "auto"),
                       workdir=getattr(args, "workdir", None))
    worklist = prepared["worklist"]
    taxonomy = TAXONOMY
    result.setdefault("case_id", worklist.get("case_id"))
    result.setdefault("research_question", worklist.get("research_question") or "")
    result.setdefault("scope", {
        "criteria": worklist.get("criteria") or [],
        "time_range": worklist.get("time_range") or None,
        "source_snapshot": worklist.get("source_files") or [],
    })
    result.setdefault("status", "partial")
    result.setdefault("k", worklist.get("k") or 10)
    result.setdefault("review_queue", [])
    result.setdefault("excluded", [])
    result.setdefault("duplicate_clusters", [])
    result.setdefault("recall_audit", [])
    result.setdefault("query_trace", worklist.get("query_trace") or {})
    result.setdefault("evidence_log", [])
    result.setdefault("uncertainties", [])
    result.setdefault("warnings", [])
    result.setdefault("conflicts", [])
    result.setdefault("change_records", [])
    result.setdefault("auto_filled", [])
    result.setdefault("ranked_results", [])
    result.setdefault("top_k", [])
    result.setdefault("top_k_results", [])
    result.setdefault("top_k_expanded", [])
    result.setdefault("taxonomy", {"version": taxonomy.get("version"),
                                   "labels": taxonomy.get("labels")})
    result.setdefault("method", {
        "name": "evidence-grounded-screening",
        "version": VERSION,
        "pipeline": ["finalize"],
        "generated_by": "weekly-skill/scripts/screen.py",
    })
    if not result.get("candidates"):
        candidates = []
        for cluster in worklist.get("clusters") or []:
            for record in cluster.get("records") or []:
                candidates.append({
                    "record_id": record.get("record_id"),
                    "title": record.get("title"),
                    "year": record.get("year"),
                    "venue": record.get("venue"),
                    "doi": record.get("doi"),
                    "source": record.get("source"),
                    "source_label": record.get("source_label"),
                    "publication_type": record.get("publication_type"),
                    "has_full_text": bool(record.get("full_text")),
                    "locator": record.get("locator"),
                    "cluster_id": cluster.get("cluster_id"),
                    "is_canonical": record.get("record_id") ==
                    cluster.get("canonical_record_id"),
                    "relevance_label": "pending",
                    "label": "pending",
                    "decision": "review",
                    "relevance_class": "unclear",
                    "evidence_role": "none",
                    "duplicate_of": None if record.get("record_id") ==
                    cluster.get("canonical_record_id") else
                    cluster.get("canonical_record_id"),
                    "version_status": "unknown",
                    "missing_fields": record.get("missing_fields") or [],
                })
        result["candidates"] = candidates
        result["warnings"].append("finalize reconstructed the candidate audit "
                                  "with pending labels; human screening is still "
                                  "required")
        result["status"] = "partial" if result["status"] == "ok" else result["status"]
    decided = {item.get("cluster_id")
               for key in ("ranked_results", "review_queue", "excluded")
               for item in (result.get(key) or [])}
    cluster_map = {cluster["cluster_id"]: cluster
                   for cluster in worklist.get("clusters") or []}
    candidates_by_cluster = {}
    for candidate in result.get("candidates") or []:
        candidates_by_cluster.setdefault(candidate.get("cluster_id"), []).append(
            candidate)
    for cluster_id, cluster_candidates in candidates_by_cluster.items():
        if cluster_id in decided:
            continue
        cluster = cluster_map.get(cluster_id) or {}
        canonical = next((candidate for candidate in cluster_candidates
                          if candidate.get("is_canonical")), cluster_candidates[0])
        title = canonical.get("title") or cluster.get("title") or ""
        evidence = ([{"field": "title", "quote": title,
                      "record_id": canonical.get("record_id"),
                      "verified": True, "match": "auto_title"}]
                    if title else [])
        result["review_queue"].append({
            "cluster_id": cluster_id,
            "paper_id": canonical.get("record_id"),
            "id": canonical.get("record_id"),
            "record_ids": [candidate.get("record_id")
                           for candidate in cluster_candidates],
            "title": title,
            "year": canonical.get("year"),
            "venue": canonical.get("venue"),
            "doi": canonical.get("doi"),
            "sources": [canonical.get("source")] if canonical.get("source") else [],
            "relevance_label": "pending",
            "label": "pending",
            "decision": "review",
            "relevance_class": "unclear",
            "evidence_role": "none",
            "matched_criteria": [],
            "violated_criteria": [],
            "unknown_criteria": [criterion["id"] for criterion in
                                 (worklist.get("criteria") or [])
                                 if criterion.get("essential")],
            "evidence": evidence,
            "reason": "finalize reconstructed a pending item; human screening "
                      "is still required.",
            "rationale": "finalize reconstructed a pending item; human screening "
                         "is still required.",
            "confidence": 0.0,
            "needs_human": True,
            "criterion_evidence": [],
            "unsupported_criteria": [],
            "relevance_vector": {},
            "key_paper": False,
            "raw_score": None,
            "score_breakdown": {},
            "review_reasons": ["finalize reconstructed pending item"],
            "provisional": True,
            "auto_generated": True,
            "provenance": [candidate.get("locator")
                           for candidate in cluster_candidates],
        })
        decided.add(cluster_id)
    for key in ("ranked_results", "review_queue", "excluded"):
        for item in result.get(key) or []:
            info = label_info(item.get("relevance_label") or item.get("label"),
                              taxonomy) if MODULES_AVAILABLE else {}
            item.setdefault("decision",
                            info.get("decision",
                                     "keep" if key == "ranked_results" else
                                     "review" if key == "review_queue" else "exclude"))
            item.setdefault("relevance_class",
                            info.get("relevance_class", "unclear"))
            item.setdefault("evidence_role", info.get("evidence_role", "none"))
            item.setdefault("label_zh", info.get("zh", ""))
            item.setdefault("criterion_evidence", [])
            item.setdefault("unsupported_criteria", [])
            item.setdefault("relevance_vector", {})
            item.setdefault("key_paper", False)
            item.setdefault("raw_score", item.get("score"))
            item.setdefault("score_breakdown", {})
            item.setdefault("conflict_flags", [])
            item.setdefault("review_questions", [])
            item.setdefault("provisional", False)
            item.setdefault("auto_generated", False)
            item.setdefault("auto_degraded", False)
    if not result.get("top_k"):
        result["top_k"] = (result.get("ranked_results") or [])[:int(result["k"])]
    result.setdefault("top_k_results", result["top_k"])
    result.setdefault("top_k_expanded", result["top_k"])
    candidates = result.get("candidates") or []
    counts = {}
    for candidate in candidates:
        label = candidate.get("relevance_label") or candidate.get("label") or "pending"
        counts[label] = counts.get(label, 0) + 1
    result.setdefault("summary", {})
    result["summary"].setdefault("records_input", len(candidates))
    result["summary"].setdefault("clusters", len({c.get("cluster_id")
                                                  for c in candidates}))
    for label in ALL_LABELS:
        result["summary"].setdefault(label if label != "exclude" else "excluded",
                                     counts.get(label, 0))
    result["summary"].setdefault("ranked", len(result.get("ranked_results") or []))
    result["summary"].setdefault("k", result["k"])
    result["summary"].setdefault("top_k_returned", len(result["top_k"]))
    result["summary"].setdefault("top_k_expanded", len(result.get("top_k_expanded") or []))
    result["summary"]["coverage_complete"] = bool(candidates)
    if MODULES_AVAILABLE:
        apply_contract(result, worklist.get("output_contract") or {})
    write_json(args.out or result_path, result)
    problems, notes = check_result(args.case, args.out or result_path,
                                   args.input_dir,
                                   extra_paths=getattr(args, "extra", None) or [],
                                   pdf_mode=getattr(args, "pdf", "auto"))
    print(json.dumps({
        "status": result.get("status"),
        "case_id": result.get("case_id"),
        "output": str(args.out or result_path),
        "check": "PASS" if not problems else "FAIL",
        "check_problems": problems,
        "notes": notes,
    }, ensure_ascii=False, indent=2))
    return 0

# ---------------------------------------------------------------------------
# selftest
# ---------------------------------------------------------------------------

def make_example_case():
    return {
        "case_id": "EXAMPLE-synthetic-001",
        "research_question": "In adults with condition Z, does intervention X "
                             "reduce outcome Y compared with usual care?",
        "inclusion_criteria": [
            "Adults (18 years or older) with condition Z",
            "Randomized controlled trial of intervention X versus usual care",
            "Reports outcome Y",
        ],
        "exclusion_criteria": [
            "Pediatric or animal population",
            "Not a primary randomized study",
        ],
        "time_range": "2015-2024",
        "k": 3,
        "candidates": [
            {
                "record_id": "SYN-001",
                "title": "Intervention X versus usual care for outcome Y in adults "
                         "with condition Z: a randomized trial",
                "abstract": "We randomized 420 adults with condition Z to intervention "
                            "X or usual care. At 12 weeks, outcome Y improved by 18% "
                            "(95% CI 9-27; p=0.001) with X versus usual care.",
                "authors": ["Example A"], "year": 2023,
                "journal": "Journal of Synthetic Examples", "doi": "10.9999/syn.001",
                "publication_type": "journal-article",
            },
            {
                "record_id": "SYN-001-PREPRINT",
                "title": "Intervention X versus usual care for outcome Y in adults "
                         "with condition Z: a randomized trial",
                "abstract": "We randomized 420 adults with condition Z to intervention "
                            "X or usual care. At 12 weeks, outcome Y improved by 18%.",
                "authors": ["Example A"], "year": 2022,
                "journal": "medRxiv", "doi": "10.1101/2022.01.01.22200001",
                "publication_type": "preprint",
            },
            {
                "record_id": "SYN-001-EXPORT2",
                "title": "Intervention X versus usual care for outcome Y in adults "
                         "with condition Z: a randomized trial",
                "abstract": "We randomized 420 adults with condition Z to intervention "
                            "X or usual care. At 12 weeks, outcome Y improved by 18% "
                            "(95% CI 9-27; p=0.001).",
                "authors": ["Example A"], "year": 2023,
                "journal": "Journal of Synthetic Examples", "doi": "10.9999/syn.001",
                "publication_type": "journal-article", "source": "Second export",
            },
            {
                "record_id": "SYN-002",
                "title": "Intervention X for outcome Y in a mouse model of condition Z",
                "abstract": "Mice with condition Z received intervention X. Outcome Y "
                            "improved in the treatment arm, suggesting a mechanism.",
                "authors": ["Example B"], "year": 2021,
                "journal": "Journal of Synthetic Animal Models", "doi": "10.9999/syn.002",
                "publication_type": "journal-article",
            },
            {
                "record_id": "SYN-003",
                "title": "Intervention X for condition Z: a systematic review and "
                         "meta-analysis",
                "abstract": "We systematically reviewed randomized trials of "
                            "intervention X in adults with condition Z and pooled "
                            "outcome Y; the pooled effect was positive.",
                "authors": ["Example C"], "year": 2020,
                "journal": "Synthetic Reviews", "doi": "10.9999/syn.003",
                "publication_type": "review",
            },
            {
                "record_id": "SYN-004",
                "title": "Intervention X for outcome Y in adults with condition Z: "
                         "a randomized trial",
                "abstract": "",
                "authors": ["Example D"], "year": 2019,
                "journal": "Journal of Synthetic Examples", "doi": "10.9999/syn.004",
                "publication_type": "journal-article",
            },
            {
                "record_id": "SYN-005",
                "title": "Intervention X and a different outcome W in adults with "
                         "condition Z",
                "abstract": "Adults with condition Z received intervention X; outcome W "
                            "changed, but outcome Y was not measured.",
                "authors": ["Example E"], "year": 2018,
                "journal": "Journal of Synthetic Examples", "doi": "10.9999/syn.005",
                "publication_type": "journal-article",
            },
        ],
        "output_contract": {
            "case_id": "string",
            "status": "string",
            "results": "ranked list",
            "evidence": "list of evidence records",
        },
    }


def make_example_judgments():
    return {
        "case_id": "EXAMPLE-synthetic-001",
        "judgments": [
            {
                "cluster_id": "C001",
                "label": "core",
                "matched_criteria": ["I1", "I2", "I3"],
                "violated_criteria": [],
                "evidence": [
                    {"field": "abstract",
                     "quote": "We randomized 420 adults with condition Z to "
                              "intervention X or usual care."},
                    {"field": "abstract",
                     "quote": "outcome Y improved by 18% (95% CI 9-27; p=0.001)"},
                ],
                "evidence_strength": "effect",
                "design_fit": "match",
                "within_time_range": True,
                "rationale": "Randomized adults with condition Z; reports outcome Y "
                             "with an effect estimate. Preprint and duplicate export "
                             "merged into this cluster.",
                "confidence": 0.95,
                "needs_human": False,
                "duplicate_note": "Published version preferred; preprint and "
                                  "second-export IDs retained.",
            },
            {
                "cluster_id": "C002",
                "label": "exclude",
                "matched_criteria": [],
                "violated_criteria": ["E1"],
                "evidence": [
                    {"field": "title",
                     "quote": "Intervention X for outcome Y in a mouse model of "
                              "condition Z"},
                    {"field": "abstract",
                     "quote": "Mice with condition Z received intervention X."},
                ],
                "evidence_strength": "method",
                "design_fit": "mismatch",
                "within_time_range": True,
                "rationale": "Keyword trap: correct intervention and outcome terms, "
                             "but the object is a mouse model, not adults; explicit "
                             "exclusion E1.",
                "confidence": 0.95,
                "needs_human": False,
                "duplicate_note": "",
            },
            {
                "cluster_id": "C003",
                "label": "background",
                "matched_criteria": ["I1", "I3"],
                "violated_criteria": ["E2"],
                "evidence": [
                    {"field": "title",
                     "quote": "a systematic review and meta-analysis"},
                    {"field": "abstract",
                     "quote": "We systematically reviewed randomized trials of "
                              "intervention X in adults with condition Z"},
                ],
                "evidence_strength": "method",
                "design_fit": "weaker",
                "within_time_range": True,
                "rationale": "Review of the right question is useful background but "
                             "is not a primary randomized study (E2).",
                "confidence": 0.8,
                "needs_human": False,
                "duplicate_note": "",
            },
            {
                "cluster_id": "C004",
                "label": "pending",
                "matched_criteria": [],
                "violated_criteria": [],
                "unknown_criteria": ["I2"],
                "evidence": [
                    {"field": "title",
                     "quote": "Intervention X for outcome Y in adults with "
                              "condition Z: a randomized trial"},
                ],
                "evidence_strength": "title_only",
                "design_fit": "unclear",
                "within_time_range": True,
                "rationale": "Title suggests a randomized trial in the right "
                             "population, but the abstract is missing; cannot verify "
                             "outcome Y or the design from supplied text.",
                "confidence": 0.3,
                "needs_human": True,
                "duplicate_note": "",
            },
            {
                "cluster_id": "C005",
                "label": "partial",
                "matched_criteria": ["I1"],
                "violated_criteria": ["I3"],
                "evidence": [
                    {"field": "abstract",
                     "quote": "Adults with condition Z received intervention X; "
                              "outcome W changed, but outcome Y was not measured."},
                ],
                "evidence_strength": "method",
                "design_fit": "acceptable",
                "within_time_range": True,
                "rationale": "Right population and intervention, but outcome Y was "
                             "not measured; indirect only.",
                "confidence": 0.75,
                "needs_human": False,
                "duplicate_note": "",
            },
        ],
        "global_notes": "Synthetic example only. Not a real paper and not an "
                        "official case answer.",
    }


def run_selftest():
    script_dir = Path(__file__).resolve().parent
    skill_dir = script_dir.parent
    examples_dir = skill_dir / "examples"
    example_case = examples_dir / "example_case.json"
    example_judgments = examples_dir / "example_judgments.json"
    write_examples = os.environ.get("WRITE_SCREEN_EXAMPLES") == "1"
    _tmp_example_dir = Path(tempfile.mkdtemp(prefix="screen-example-"))
    if not write_examples:
        example_case = _tmp_example_dir / "example_case.json"
        example_judgments = _tmp_example_dir / "example_judgments.json"
    write_json(example_case, make_example_case())
    write_json(example_judgments, make_example_judgments())
    example_result_path = (examples_dir / "example_result.json"
                           if write_examples else _tmp_example_dir /
                           "example_result.json")

    with tempfile.TemporaryDirectory(prefix="screen-selftest-") as tmp:
        workdir = Path(tmp) / "work"
        prepared = prepare(example_case, None)
        write_json(workdir / "worklist.json", prepared["worklist"])
        write_json(workdir / "judgments_template.json", prepared["template"])
        assert prepared["worklist"]["candidate_records"] == 7, "expected 7 records"
        assert prepared["worklist"]["cluster_count"] == 5, "expected 5 clusters"
        result = assemble(prepared["worklist"], load_judgments(example_judgments))
        write_json(example_result_path, result)
        assert result["status"] == "ok", result["status"]
        assert result["summary"]["coverage_complete"] is True
        assert result["ranked_results"][0]["cluster_id"] == "C001"
        assert result["ranked_results"][0]["relevance_label"] == "core"
        assert len(result["review_queue"]) >= 1
        assert result["excluded"][0]["cluster_id"] == "C002"
        assert result["duplicate_clusters"][0]["cluster_id"] == "C001"
        assert "results" in result and "evidence" in result
        problems, notes = check_result(example_case, example_result_path)
        assert not problems, problems

        empty_case = Path(tmp) / "empty.json"
        write_json(empty_case, {"case_id": "EMPTY-001", "research_question": "q",
                                "candidates": []})
        empty_prepared = prepare(empty_case, None)
        empty_result = assemble(empty_prepared["worklist"], [])
        assert empty_result["status"] == "empty"
        assert empty_result["summary"]["records_input"] == 0

        tie_case = Path(tmp) / "tie.json"
        tie_titles = [
            "Alpha randomized evaluation of the target exposure",
            "Beta prospective cohort of the same clinical question",
            "Gamma cross-sectional survey with an unrelated design",
            "Delta qualitative interview study of clinician views",
        ]
        tie_records = []
        for index in range(4):
            tie_records.append({
                "record_id": "TIE-%d" % index,
                "title": tie_titles[index],
                "abstract": "Adults received the intervention; the outcome was "
                            "measured in a randomized trial.",
                "authors": ["Tied Author"], "year": 2020,
                "journal": "Synthetic Ties", "doi": "10.9999/tie.%d" % index,
                "publication_type": "journal-article",
            })
        write_json(tie_case, {"case_id": "TIE-001",
                              "research_question": "q",
                              "candidates": tie_records})
        tie_prepared = prepare(tie_case, None)
        tie_judgments = []
        for cluster in tie_prepared["worklist"]["clusters"]:
            tie_judgments.append({
                "cluster_id": cluster["cluster_id"], "label": "direct",
                "matched_criteria": [], "violated_criteria": [],
                "evidence": [{"field": "abstract",
                              "quote": "Adults received the intervention; the outcome "
                                       "was measured in a randomized trial."}],
                "evidence_strength": "method", "design_fit": "match",
                "within_time_range": None, "rationale": "Tie test",
                "confidence": 0.7, "needs_human": False,
            })
        tie_result = assemble(tie_prepared["worklist"], tie_judgments, k_override=2)
        ranks = [item["rank"] for item in tie_result["ranked_results"]]
        assert ranks == [1, 2, 3, 4], ranks
        assert len({item["tie_group"] for item in tie_result["ranked_results"]}) == 1
        assert tie_result["summary"]["top_k_returned"] == 2, \
            "exact top-k should contain k items"
        assert tie_result["summary"]["top_k_expanded"] == 4, \
            "tie at k boundary should expand the boundary group"

        # Taxonomy, contract view, conflicts and new item fields.
        assert result.get("taxonomy"), "taxonomy block missing"
        assert isinstance(result.get("conflicts"), list), "conflicts missing"
        assert result.get("contract_view"), "contract_view missing"
        for item in result["ranked_results"]:
            assert item.get("decision") == "keep"
            assert item.get("relevance_class")
            assert item.get("evidence_role")
            assert item.get("label_zh")

        # Auto fallback must cover every cluster without hand judgments.
        auto_prepared = prepare(example_case, None)
        auto_used, auto_count, auto_ids = auto_fill(
            auto_prepared["worklist"], [], TAXONOMY)
        assert auto_count == auto_prepared["worklist"]["cluster_count"]
        auto_result = assemble(auto_prepared["worklist"], auto_used,
                               auto_missing=False, taxonomy=TAXONOMY,
                               weights=WEIGHTS)
        assert auto_result["status"] == "partial"
        assert auto_result["summary"]["coverage_complete"] is True
        assert auto_result["ranked_results"]
        auto_path = Path(tmp) / "auto_result.json"
        write_json(auto_path, auto_result)
        auto_problems, _ = check_result(example_case, auto_path)
        assert not auto_problems, auto_problems

        # A label that contradicts an essential criterion is downgraded.
        auto_clusters = {cluster["cluster_id"]: cluster
                         for cluster in auto_prepared["worklist"]["clusters"]}
        auto_criteria = auto_prepared["worklist"]["criteria"]
        conflict_raw = {
            "cluster_id": "C001",
            "label": "core",
            "matched_criteria": ["I1"],
            "violated_criteria": ["I1"],
            "evidence": [{"field": "abstract",
                          "quote": "We randomized 420 adults with condition Z to "
                                   "intervention X or usual care."}],
            "confidence": 0.9,
        }
        conflict_norm = normalize_judgment(conflict_raw, auto_clusters["C001"],
                                           auto_criteria)
        conflict_fixed, conflict_list = enforce_label_consistency(
            conflict_norm, auto_clusters["C001"], auto_criteria, TAXONOMY)
        assert conflict_fixed["label"] == "exclude"
        assert conflict_fixed.get("auto_degraded") is True
        assert conflict_list

        # Prefix stripping and PMID merge.
        dedup_case = Path(tmp) / "dedup.json"
        write_json(dedup_case, {
            "case_id": "DEDUP-001",
            "research_question": "q",
            "candidates": [
                {"record_id": "D1",
                 "title": "Preprint: Trial of Q in adults with condition R",
                 "abstract": "We randomized adults with condition R to Q; the "
                             "primary outcome improved by 20%.",
                 "authors": ["Dedup Author"], "year": 2022, "pmid": "12345678",
                 "journal": "medRxiv", "doi": "10.1101/2022.01.01.22200002",
                 "publication_type": "preprint"},
                {"record_id": "D2",
                 "title": "Trial of Q in adults with condition R",
                 "abstract": "We randomized adults with condition R to Q; the "
                             "primary outcome improved by 20%.",
                 "authors": ["Dedup Author"], "year": 2023, "pmid": "12345678",
                 "journal": "Journal of Synthetic Dedup",
                 "doi": "10.9999/dedup.1", "publication_type": "journal-article"},
                {"record_id": "D3",
                 "title": "Trial of Q in adults with condition R",
                 "abstract": "A different study with unrelated methods and a "
                             "different cohort of older participants.",
                 "authors": ["Other Author"], "year": 2018,
                 "journal": "Different Journal", "doi": "10.9999/dedup.2",
                 "publication_type": "journal-article"},
            ],
        })
        dedup_prepared = prepare(dedup_case, None)
        assert dedup_prepared["worklist"]["cluster_count"] == 2,             dedup_prepared["worklist"]["cluster_count"]
        merged = [cluster for cluster in dedup_prepared["worklist"]["clusters"]
                  if len(cluster["record_ids"]) == 2]
        assert merged, "PMID/prefix duplicate was not merged"

        # Nested output_contract is mirrored in contract_view.
        nested_case = Path(tmp) / "nested.json"
        write_json(nested_case, {
            "case_id": "NESTED-001",
            "research_question": "Does A help adults with Q?",
            "inclusion_criteria": ["Adults with Q", "Randomized trial"],
            "candidates": [
                {"record_id": "N1",
                 "title": "Randomized trial of A in adults with Q",
                 "abstract": "Adults with Q were randomized to A; the outcome "
                             "improved by 15% (95% CI 5-25).",
                 "authors": ["Nested Author"], "year": 2021,
                 "journal": "Nested Journal", "doi": "10.9999/nested.1",
                 "publication_type": "journal-article"},
            ],
            "output_contract": {
                "type": "object",
                "required": ["case_id", "results"],
                "properties": {
                    "case_id": {"type": "string"},
                    "results": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "paper_id": {"type": "string"},
                                "relevance": {"type": "string"},
                                "rank": {"type": "integer"},
                                "reason": {"type": "string"},
                            },
                        },
                    },
                },
            },
        })
        nested_prepared = prepare(nested_case, None)
        nested_cluster = nested_prepared["worklist"]["clusters"][0]
        nested_judgments = [{
            "cluster_id": nested_cluster["cluster_id"],
            "label": "core",
            "matched_criteria": ["I1", "I2"],
            "evidence": [{"field": "abstract",
                          "quote": "Adults with Q were randomized to A; the outcome "
                                   "improved by 15% (95% CI 5-25)."}],
            "evidence_strength": "effect", "design_fit": "match",
            "rationale": "Nested contract test.", "confidence": 0.9,
            "needs_human": False,
        }]
        nested_result = assemble(nested_prepared["worklist"], nested_judgments,
                                 auto_missing=False, taxonomy=TAXONOMY,
                                 weights=WEIGHTS)
        view = nested_result.get("contract_view") or {}
        assert view.get("results") and view["results"][0]["paper_id"]
        assert view["results"][0]["relevance"] == "core"
        assert view["results"][0]["rank"] == 1
        assert view["results"][0]["reason"]
        nested_path = Path(tmp) / "nested_result.json"
        write_json(nested_path, nested_result)
        nested_problems, _ = check_result(nested_case, nested_path)
        assert not nested_problems, nested_problems

    print(json.dumps({
        "status": "PASS",
        "checks": [
            "synthetic prepare/assemble/check",
            "7 records -> 5 clusters with preprint/duplicate merge",
            "core RCT ranked first; keyword-trap excluded; missing abstract pending",
            "empty candidate set returns status empty",
            "all-tie set returns unique ranks and expands top-k at the boundary",
            "output_contract fields (results, evidence) present",
            "taxonomy/decision/relevance_class/evidence_role present",
            "auto fallback covers every cluster and is marked partial",
            "label/evidence conflicts trigger automatic downgrade/exclusion",
            "preprint prefix + PMID duplicates are merged",
            "nested output_contract is mirrored in contract_view",
        ],
        "example_result": str(example_result_path),
    }, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Evidence-grounded literature screening and ranking helper")
    subparsers = parser.add_subparsers(dest="command")

    prepare_parser = subparsers.add_parser("prepare")
    prepare_parser.add_argument("--case", required=True)
    prepare_parser.add_argument("--input-dir", default=None)
    prepare_parser.add_argument("--workdir", required=True)
    prepare_parser.add_argument("--extra", action="append", default=[])
    prepare_parser.add_argument("--pdf", choices=["auto", "on", "off"],
                                default="auto")
    prepare_parser.add_argument("--profile", default=None)

    assemble_parser = subparsers.add_parser("assemble")
    assemble_parser.add_argument("--case", required=True)
    assemble_parser.add_argument("--input-dir", default=None)
    assemble_parser.add_argument("--worklist", default=None)
    assemble_parser.add_argument("--judgments", required=True)
    assemble_parser.add_argument("--out", required=True)
    assemble_parser.add_argument("--report", default=None)
    assemble_parser.add_argument("--k", type=int, default=None)
    assemble_parser.add_argument("--strict-missing", action="store_true")
    assemble_parser.add_argument("--profile", default=None)

    run_parser = subparsers.add_parser("run")
    run_parser.add_argument("--case", required=True)
    run_parser.add_argument("--input-dir", default=None)
    run_parser.add_argument("--workdir", required=True)
    run_parser.add_argument("--out", required=True)
    run_parser.add_argument("--report", default=None)
    run_parser.add_argument("--judgments", default=None)
    run_parser.add_argument("--k", type=int, default=None)
    run_parser.add_argument("--extra", action="append", default=[])
    run_parser.add_argument("--pdf", choices=["auto", "on", "off"],
                            default="auto")
    run_parser.add_argument("--profile", default=None)
    run_parser.add_argument("--no-auto", action="store_true")

    check_parser = subparsers.add_parser("check")
    check_parser.add_argument("--case", required=True)
    check_parser.add_argument("--result", required=True)
    check_parser.add_argument("--input-dir", default=None)
    check_parser.add_argument("--extra", action="append", default=[])
    check_parser.add_argument("--pdf", choices=["auto", "on", "off"],
                              default="auto")

    finalize_parser = subparsers.add_parser("finalize")
    finalize_parser.add_argument("--case", required=True)
    finalize_parser.add_argument("--result", required=True)
    finalize_parser.add_argument("--out", default=None)
    finalize_parser.add_argument("--input-dir", default=None)
    finalize_parser.add_argument("--workdir", default=None)
    finalize_parser.add_argument("--extra", action="append", default=[])
    finalize_parser.add_argument("--pdf", choices=["auto", "on", "off"],
                                 default="auto")

    subparsers.add_parser("selftest")

    args = parser.parse_args(argv)
    if args.command == "prepare":
        return command_prepare(args)
    if args.command == "assemble":
        return command_assemble(args)
    if args.command == "run":
        return command_run(args)
    if args.command == "check":
        return command_check(args)
    if args.command == "finalize":
        return command_finalize(args)
    if args.command == "selftest":
        return run_selftest()
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
