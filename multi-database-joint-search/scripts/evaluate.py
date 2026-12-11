#!/usr/bin/env python3
"""Synthetic benchmark for the multi-source union skill.

This is a reproducible *synthetic* evaluation, not an official organizer score.
It compares:
  1. naive concatenation (every source row is a separate work);
  2. the skill with conservative auto-filled screening judgments;
  3. the skill with gold labels (isolates union/clustering from labeling);
  4. a no-deduplication ablation.

Metrics focus on what this challenge scores: clustering (pairwise/B-cubed),
duplicate extras, field completeness, provenance, source coverage, conflicts,
review queue and coverage. All cases are fictitious and explicitly labeled.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import screen  # noqa: E402
import multi_search  # noqa: E402
import auto_judge  # noqa: E402
import skill_config  # noqa: E402

RELEVANT = {"core", "direct"}


def utcnow():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def gold_cluster_label(cluster, labels):
    found = [labels.get(record_id) for record_id in cluster.get("record_ids") or []
             if labels.get(record_id)]
    if not found:
        return None
    if "pending" in found and len(set(found)) > 1:
        return "pending"
    return Counter(found).most_common(1)[0][0]


def predicted_clusters(result, mode):
    if mode == "baseline":
        return [[record["record_id"]] for record in result.get("records") or []]
    return [list(work.get("record_ids") or []) for work in result.get("works") or []]


def pairwise_f1(gold_clusters, pred_clusters):
    def pairs(clusters):
        out = set()
        for cluster in clusters:
            for i in range(len(cluster)):
                for j in range(i + 1, len(cluster)):
                    out.add(tuple(sorted((str(cluster[i]), str(cluster[j])))))
        return out
    gold_pairs = pairs(gold_clusters)
    pred_pairs = pairs(pred_clusters)
    if not pred_pairs:
        precision = 1.0 if not gold_pairs else 0.0
    else:
        precision = len(gold_pairs & pred_pairs) / len(pred_pairs)
    recall = len(gold_pairs & pred_pairs) / len(gold_pairs) if gold_pairs else 1.0
    f1 = (2 * precision * recall / (precision + recall)
          if precision + recall else 0.0)
    return {
        "pairwise_precision": round(precision, 3),
        "pairwise_recall": round(recall, 3),
        "pairwise_f1": round(f1, 3),
        "gold_pairs": len(gold_pairs),
        "pred_pairs": len(pred_pairs),
    }


def bcubed(gold_clusters, pred_clusters):
    gold_by_id = {}
    pred_by_id = {}
    for index, cluster in enumerate(gold_clusters):
        for record_id in cluster:
            gold_by_id[record_id] = index
    for index, cluster in enumerate(pred_clusters):
        for record_id in cluster:
            pred_by_id[record_id] = index
    if not gold_by_id:
        return {"bcubed_precision": None, "bcubed_recall": None,
                "bcubed_f1": None}
    precisions = []
    recalls = []
    for record_id, gold_index in gold_by_id.items():
        gold_set = set(gold_clusters[gold_index])
        pred_set = set(pred_clusters[pred_by_id.get(record_id, -1)]) \
            if pred_by_id.get(record_id) is not None else {record_id}
        intersection = len(gold_set & pred_set)
        precisions.append(intersection / max(1, len(pred_set)))
        recalls.append(intersection / max(1, len(gold_set)))
    precision = sum(precisions) / len(precisions)
    recall = sum(recalls) / len(recalls)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "bcubed_precision": round(precision, 3),
        "bcubed_recall": round(recall, 3),
        "bcubed_f1": round(f1, 3),
    }


def field_completeness(works):
    if not works:
        return {}
    out = {}
    for field in ("title", "abstract", "authors", "year", "venue", "doi",
                  "pmid", "pmcid", "references"):
        present = sum(1 for work in works if work.get(field) not in (None, "", []))
        out[field] = round(present / len(works), 3)
    return out


def union_metrics(result, gold_clusters, mode):
    works = result.get("works") or []
    pred = predicted_clusters(result, mode)
    metrics = {}
    metrics.update(pairwise_f1(gold_clusters, pred))
    metrics.update(bcubed(gold_clusters, pred))
    metrics["works"] = len(works)
    metrics["source_records"] = len(result.get("source_records") or [])
    metrics["duplicate_extras"] = len(result.get("source_records") or []) - len(works)
    metrics["records_merged"] = sum(max(0, len(work.get("record_ids") or []) - 1)
                                     for work in works)
    metrics["single_source_works"] = sum(
        1 for work in works if len(set(work.get("sources") or [])) == 1)
    metrics["multi_source_works"] = sum(
        1 for work in works if len(set(work.get("sources") or [])) > 1)
    metrics["field_completeness"] = field_completeness(works)
    metrics["provenance_rate"] = round(
        sum(1 for work in works if work.get("field_provenance")) /
        max(1, len(works)), 3)
    metrics["conflicts"] = len(result.get("conflicts") or [])
    metrics["review_queue"] = len(result.get("review_queue") or [])
    metrics["pending"] = result.get("summary", {}).get("pending")
    metrics["coverage_complete"] = result.get("summary", {}).get("coverage_complete")
    if mode == "baseline":
        metrics["works"] = len(result.get("records") or [])
        metrics["source_records"] = len(result.get("records") or [])
        metrics["duplicate_extras"] = len(result.get("records") or []) - \
            len({tuple(cluster) for cluster in gold_clusters})
        metrics["records_merged"] = 0
        metrics["single_source_works"] = len(result.get("records") or [])
        metrics["multi_source_works"] = 0
        metrics["field_completeness"] = field_completeness(result.get("records") or [])
        metrics["provenance_rate"] = 0.0
        metrics["conflicts"] = 0
        metrics["review_queue"] = 0
        metrics["pending"] = 0
        metrics["coverage_complete"] = True
    return metrics


def baseline_result(case, worklist):
    records = worklist.get("records") or []
    return {"records": records}


def oracle_judgments(worklist, labels):
    criteria = worklist.get("criteria") or []
    essential_inclusion = [c["id"] for c in criteria
                           if c.get("type") == "inclusion" and c.get("essential", True)]
    essential_exclusion = [c["id"] for c in criteria
                           if c.get("type") == "exclusion" and c.get("essential", True)]
    judgments = []
    for cluster in worklist.get("clusters") or []:
        label = gold_cluster_label(cluster, labels) or "pending"
        abstract = cluster.get("abstract") or ""
        first = ""
        for sentence in re.split(r"(?<=[.!?。！？;；])\s+", abstract):
            if sentence.strip():
                first = sentence.strip()
                break
        quote = first or cluster.get("title") or ""
        if label in ("core", "direct"):
            matched, violated = list(essential_inclusion), []
        elif label == "partial":
            matched, violated = list(essential_inclusion[:1]), []
        elif label == "exclude":
            matched, violated = [], list(essential_exclusion)
        else:
            matched, violated = [], []
        strength = "effect" if re.search(r"\d+(\.\d+)?\s*%|95\s*%?\s*ci|hazard", quote, re.I) else \
            ("method" if re.search(r"randomi|cohort|trial|participants|adults", quote, re.I) else "population")
        if not abstract:
            strength = "title_only"
        judgments.append({
            "cluster_id": cluster["cluster_id"],
            "label": label,
            "matched_criteria": matched,
            "violated_criteria": violated,
            "evidence": [{"field": "abstract" if abstract else "title",
                          "quote": quote, "record_id": cluster["canonical_record_id"]}],
            "evidence_strength": strength,
            "design_fit": "match" if label in ("core", "direct") else
                          "acceptable" if label == "partial" else
                          "wearer" if label == "background" else
                          "mismatch" if label == "exclude" else "unclear",
            "within_time_range": screen.infer_time_fit({}, cluster,
                                                        worklist.get("time_range") or ""),
            "rationale": "Synthetic gold-label evaluation; not an official case.",
            "confidence": 0.9 if label in ("core", "direct") else
                          0.7 if label == "partial" else
                          0.6 if label == "background" else
                          0.8 if label == "exclude" else 0.3,
            "needs_human": label == "pending",
        })
        if judgments[-1]["design_fit"] == "wearer":
            judgments[-1]["design_fit"] = "weaker"
    return judgments


def evaluate_case(case_path):
    case = json.loads(Path(case_path).read_text(encoding="utf-8"))
    gold = case.get("gold") or {}
    labels = gold.get("record_labels") or {}
    gold_clusters = gold.get("clusters") or []
    taxonomy = skill_config.load_taxonomy()
    weights = skill_config.load_weights()
    prepared = screen.prepare(case_path, None, pdf_mode="off")
    worklist = prepared["worklist"]

    baseline = baseline_result(case, worklist)
    baseline_metrics = union_metrics(baseline, gold_clusters, "baseline")

    auto_used, _n, _ids = auto_judge.auto_fill(worklist, [], taxonomy)
    auto_screen = screen.assemble(worklist, auto_used, auto_missing=False,
                                  taxonomy=taxonomy, weights=weights)
    auto_result = multi_search.build_result(worklist, auto_screen, case,
                                            str(case_path), None)
    skill_auto = union_metrics(auto_result, gold_clusters, "skill")

    gold_judgments = oracle_judgments(worklist, labels)
    gold_screen = screen.assemble(worklist, gold_judgments, auto_missing=False,
                                  taxonomy=taxonomy, weights=weights)
    gold_result = multi_search.build_result(worklist, gold_screen, case,
                                            str(case_path), None)
    skill_gold = union_metrics(gold_result, gold_clusters, "skill")

    ablations = {"input_order_stability": multi_search_stability(case_path)}
    original_should_merge = screen.should_merge
    try:
        screen.should_merge = lambda left, right: (False, "")
        no_dedup_prepared = screen.prepare(case_path, None, pdf_mode="off")
        no_dedup_worklist = no_dedup_prepared["worklist"]
        nd_used, _, _ = auto_judge.auto_fill(no_dedup_worklist, [], taxonomy)
        nd_screen = screen.assemble(no_dedup_worklist, nd_used, auto_missing=False,
                                    taxonomy=taxonomy, weights=weights)
        nd_result = multi_search.build_result(no_dedup_worklist, nd_screen, case,
                                              str(case_path), None)
        ablations["no_dedup_auto"] = union_metrics(nd_result, gold_clusters, "skill")
    finally:
        screen.should_merge = original_should_merge

    return {
        "case_id": case.get("case_id"),
        "records": len(worklist.get("records") or []),
        "clusters": worklist.get("cluster_count"),
        "gold_clusters": len(gold_clusters),
        "baseline_naive_concatenation": baseline_metrics,
        "skill_auto": skill_auto,
        "skill_gold_labels": skill_gold,
        "ablations": ablations,
    }


def multi_search_stability(case_path):
    """Check that changing input order does not change union partitions."""
    import copy
    import random
    import tempfile
    data = json.loads(Path(case_path).read_text(encoding="utf-8"))

    def partition_for(payload):
        with tempfile.TemporaryDirectory(prefix="multi-stability-") as tmp:
            temp_case = Path(tmp) / "case.json"
            temp_case.write_text(json.dumps(payload, ensure_ascii=False,
                                            indent=2), encoding="utf-8")
            prepared = screen.prepare(temp_case, None, pdf_mode="off")
            clusters = [tuple(sorted(cluster.get("record_ids") or []))
                        for cluster in prepared["worklist"].get("clusters") or []]
            return sorted(clusters)

    original = partition_for(data)
    shuffled_data = copy.deepcopy(data)
    rng = random.Random(13)
    if isinstance(shuffled_data.get("candidates"), list):
        rng.shuffle(shuffled_data["candidates"])
    sources = shuffled_data.get("sources") or {}
    if isinstance(sources, dict):
        for value in sources.values():
            if isinstance(value, dict):
                for nested in value.values():
                    if isinstance(nested, list):
                        rng.shuffle(nested)
                    elif isinstance(nested, dict):
                        for inner in nested.values():
                            if isinstance(inner, list):
                                rng.shuffle(inner)
    shuffled = partition_for(shuffled_data)
    union = set(map(tuple, original)) | set(map(tuple, shuffled))
    intersection = set(map(tuple, original)) & set(map(tuple, shuffled))
    return {
        "partition_equal": original == shuffled,
        "clusters_original": len(original),
        "clusters_shuffled": len(shuffled),
        "partition_jaccard": round(len(intersection) / len(union), 3)
        if union else 1.0,
    }


def summarize(cases):
    def avg(source, key):
        values = [case[source].get(key) for case in cases
                  if isinstance(case[source].get(key), (int, float))]
        return round(sum(values) / len(values), 3) if values else None

    def avg_field(source, field):
        values = [case[source].get("field_completeness", {}).get(field)
                  for case in cases
                  if isinstance(case[source].get("field_completeness", {}).get(field),
                                (int, float))]
        return round(sum(values) / len(values), 3) if values else None

    summary = {}
    for source, label in (("baseline_naive_concatenation", "baseline"),
                          ("skill_auto", "skill_auto"),
                          ("skill_gold_labels", "skill_gold_labels")):
        summary[source] = {
            "mean_pairwise_f1": avg(source, "pairwise_f1"),
            "mean_bcubed_f1": avg(source, "bcubed_f1"),
            "mean_duplicate_extras": avg(source, "duplicate_extras"),
            "mean_provenance_rate": avg(source, "provenance_rate"),
            "mean_review_queue": avg(source, "review_queue"),
            "mean_doi_completeness": avg_field(source, "doi"),
            "mean_abstract_completeness": avg_field(source, "abstract"),
            "mean_authors_completeness": avg_field(source, "authors"),
        }
    return summary


def render_markdown(report):
    lines = []
    lines.append("# Synthetic multi-source union benchmark")
    lines.append("")
    lines.append("Generated: %s" % report["generated_at"])
    lines.append("")
    lines.append("All cases under `examples/benchmark/` are fictitious and "
                 "explicitly labeled synthetic. They exercise the failure modes "
                 "named in the task (cross-source identity, duplicates and "
                 "versions, missing fields, conflicts and missing sources). "
                 "They are not organizer cases and the numbers below are not "
                 "official benchmark results.")
    lines.append("")
    lines.append("## Summary (mean over %d synthetic cases)" % report["case_count"])
    lines.append("")
    lines.append("| Condition | Pairwise F1 | B-cubed F1 | Dup. extras | Provenance | DOI complete | Abstract complete | Authors complete | Review |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for source, label in (("baseline_naive_concatenation", "Naive concatenation"),
                          ("skill_auto", "Skill (auto)"),
                          ("skill_gold_labels", "Skill (gold labels)")):
        s = report["summary"][source]
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            label, s["mean_pairwise_f1"], s["mean_bcubed_f1"],
            s["mean_duplicate_extras"], s["mean_provenance_rate"],
            s["mean_doi_completeness"], s["mean_abstract_completeness"],
            s["mean_authors_completeness"], s["mean_review_queue"]))
    lines.append("")
    for case in report["cases"]:
        lines.append("## %s" % case["case_id"])
        lines.append("")
        lines.append("- source records: %s -> skill clusters: %s; gold clusters: %s" % (
            case["records"], case["clusters"], case["gold_clusters"]))
        lines.append("")
        lines.append("| Condition | Pairwise F1 | B-cubed F1 | works | dup extras | conflicts | review |")
        lines.append("|---|---|---|---|---|---|---|")
        for source_key, label in (("baseline_naive_concatenation", "Naive concat"),
                                  ("skill_auto", "Skill auto"),
                                  ("skill_gold_labels", "Skill gold")):
            metrics = case[source_key]
            lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
                label, metrics.get("pairwise_f1"), metrics.get("bcubed_f1"),
                metrics.get("works"), metrics.get("duplicate_extras"),
                metrics.get("conflicts"), metrics.get("review_queue")))
        lines.append("")
        stability = (case.get("ablations") or {}).get("input_order_stability")
        if stability:
            lines.append("Input-order stability: %s" % json.dumps(stability,
                                                             ensure_ascii=False))
            lines.append("")
    lines.append("## Interpretation")
    lines.append("")
    lines.append("- Naive concatenation counts every source row separately, so "
                 "duplicate exports inflate `works` and pairwise recall is low.")
    lines.append("- The skill merges by identifier/title/version rules and keeps "
                 "field provenance; gold-label results isolate clustering/merging "
                 "from labeling quality.")
    lines.append("- No-dedup ablation keeps every row separate (`records_merged=0`).")
    lines.append("- Re-run: `python3 scripts/evaluate.py --out "
                 "examples/evaluation.json --markdown examples/evaluation.md`.")
    lines.append("")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Synthetic multi-source union benchmark")
    parser.add_argument("--benchmark-dir", default=str(
        SCRIPT_DIR.parent / "examples" / "benchmark"))
    parser.add_argument("--out", default=str(SCRIPT_DIR.parent / "examples" / "evaluation.json"))
    parser.add_argument("--markdown", default=str(SCRIPT_DIR.parent / "examples" / "evaluation.md"))
    args = parser.parse_args(argv)
    benchmark_dir = Path(args.benchmark_dir)
    case_files = sorted(p for p in benchmark_dir.glob("*.json")
                        if p.name not in ("evaluation.json",))
    if not case_files:
        raise SystemExit("no benchmark cases found in %s" % benchmark_dir)
    cases = [evaluate_case(path) for path in case_files]
    report = {
        "synthetic": True,
        "notice": "Synthetic benchmark only; not official organizer data or scores.",
        "generated_at": utcnow(),
        "case_count": len(cases),
        "cases": cases,
        "summary": summarize(cases),
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                              encoding="utf-8")
    Path(args.markdown).write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({
        "status": "ok",
        "cases": len(cases),
        "output": args.out,
        "markdown": args.markdown,
        "summary": report["summary"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
