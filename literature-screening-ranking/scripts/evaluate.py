#!/usr/bin/env python3
"""Synthetic benchmark for the screening/ranking skill.

This is a transparent, reproducible *synthetic* evaluation, not an official
organizer score. It compares:
  1. a naive title-keyword baseline (the failure mode the task describes);
  2. the skill with conservative auto-filled judgments;
  3. the skill with gold labels (isolates ranking quality);
  4. a no-deduplication ablation;
  5. optional weight profiles.

Run:
  python3 scripts/evaluate.py --out examples/evaluation.json \
      --markdown examples/evaluation.md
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
import auto_judge  # noqa: E402
import skill_config  # noqa: E402

RELEVANT = {"core", "direct"}
ANY_RELEVANT = {"core", "direct", "partial"}
EFFECT_RE = auto_judge.EFFECT_RE
DESIGN_RE = auto_judge.DESIGN_RE


def utcnow():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def query_terms(case):
    text = " ".join([case.get("research_question") or ""] +
                    [str(item) for item in case.get("inclusion_criteria") or []])
    terms = []
    for word in re.findall(r"[a-z][a-z0-9\-]{2,}", text.lower()):
        if word not in auto_judge.STOP and word not in terms:
            terms.append(word)
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        for i in range(len(run) - 1):
            bigram = run[i:i + 2]
            if bigram not in terms:
                terms.append(bigram)
    return terms[:24]


def title_score(record, terms):
    title = (record.get("title") or "").lower()
    return sum(1 for term in terms if term in title)


def record_key(record):
    return (record.get("doi") or "").lower() or screen.norm_title(
        record.get("title"))


def baseline_rank(case):
    terms = query_terms(case)
    records = list(case.get("candidates") or [])
    ranked = sorted(records, key=lambda record: (
        -title_score(record, terms),
        -(record.get("year") or 0),
        str(record.get("record_id")),
    ))
    return ranked


def cluster_gold_label(cluster, gold):
    labels = [gold.get(record_id) for record_id in cluster.get("record_ids") or []
              if gold.get(record_id)]
    if not labels:
        return None
    if "pending" in labels:
        return "pending"
    return Counter(labels).most_common(1)[0][0]


def gold_relevant_clusters(worklist, gold):
    count = 0
    keys = []
    for cluster in worklist.get("clusters") or []:
        label = cluster_gold_label(cluster, gold)
        if label in RELEVANT:
            count += 1
            keys.append(cluster["cluster_id"])
    return count, keys


def metrics_from_ranked(ranked_labels, ranked_ids, gold_total, key_ids,
                        k, study_keys=None, extra=None):
    top_labels = ranked_labels[:k]
    top_ids = ranked_ids[:k]
    correct = sum(1 for label in top_labels if label in RELEVANT)
    precision = correct / max(1, k)
    recall = min(1.0, correct / max(1, gold_total))
    dcg = sum(1.0 / __import__("math").log2(index + 2)
              for index, label in enumerate(top_labels[:k])
              if label in RELEVANT)
    ideal_hits = min(k, gold_total)
    idcg = sum(1.0 / __import__("math").log2(index + 2)
               for index in range(ideal_hits))
    ndcg = (dcg / idcg) if idcg else 0.0
    mrr = next((1.0 / index for index, label in enumerate(top_labels, 1)
                if label in RELEVANT), 0.0)
    unique_precision = None
    unique_studies = None
    if study_keys is not None:
        unique = {}
        for key, label in zip(study_keys[:k], top_labels):
            if key not in unique:
                unique[key] = label
        unique_studies = len(unique)
        unique_correct = sum(1 for label in unique.values()
                             if label in RELEVANT)
        unique_precision = unique_correct / max(1, k)
    key_rank = None
    for index, cluster_id in enumerate(ranked_ids, 1):
        if cluster_id in key_ids:
            key_rank = index
            break
    result = {
        "precision_at_k": round(precision, 3),
        "unique_precision_at_k": round(unique_precision, 3)
        if unique_precision is not None else None,
        "unique_studies_in_top_k": unique_studies,
        "nDCG_at_k": round(ndcg, 3),
        "MRR": round(mrr, 3),
        "recall_at_k": round(recall, 3),
        "top_k_labels": top_labels,
        "key_paper_rank": key_rank,
        "k": k,
    }
    if extra:
        result.update(extra)
    return result


def evaluate_baseline(case, prepared):
    ranked = baseline_rank(case)
    gold = (case.get("gold") or {}).get("record_labels") or {}
    key_records = set((case.get("gold") or {}).get("key_records") or [])
    k = int(case.get("k") or 10)
    labels = [gold.get(record.get("record_id")) for record in ranked]
    ids = [record.get("record_id") for record in ranked]
    gold_relevant_records = sum(1 for record in case.get("candidates") or []
                                if gold.get(record.get("record_id")) in RELEVANT)
    key_ids = {record_id for record_id in ids if record_id in key_records}
    # Count duplicate extras in the top k by DOI/title key.
    seen = set()
    duplicates = 0
    for record in ranked[:k]:
        key = record_key(record)
        if key in seen:
            duplicates += 1
        seen.add(key)
    study_keys = [record_key(record) for record in ranked]
    metrics = metrics_from_ranked(labels, ids, gold_relevant_records,
                                  key_ids, k, study_keys=study_keys,
                                  extra={"duplicate_records_in_top_k":
                                         duplicates})
    metrics["records_ranked"] = len(ranked)
    metrics["records_input"] = len(case.get("candidates") or [])
    return metrics


def oracle_judgments(worklist, gold):
    time_range = worklist.get("time_range") or ""
    criteria = worklist.get("criteria") or []
    essential_inclusion = [criterion["id"] for criterion in criteria
                           if criterion.get("type") == "inclusion" and
                           criterion.get("essential", True)]
    essential_exclusion = [criterion["id"] for criterion in criteria
                           if criterion.get("type") == "exclusion" and
                           criterion.get("essential", True)]
    judgments = []
    for cluster in worklist.get("clusters") or []:
        label = cluster_gold_label(cluster, gold) or "pending"
        abstract = cluster.get("abstract") or ""
        title = cluster.get("title") or ""
        quote = ""
        for sentence in re.split(r"(?<=[.!?。！？;；])\s+", abstract):
            if sentence.strip():
                quote = sentence.strip()
                break
        if not quote:
            quote = title
        field = "abstract" if abstract else "title"
        if label in ("core", "direct"):
            matched = list(essential_inclusion)
            violated = []
        elif label == "partial":
            matched = list(essential_inclusion[:max(1, len(essential_inclusion) // 2)])
            violated = []
        elif label == "exclude":
            matched = []
            violated = list(essential_exclusion)
        else:
            matched = []
            violated = []
        strength = "none"
        if EFFECT_RE.search(quote):
            strength = "effect"
        elif DESIGN_RE.search(quote):
            strength = "method"
        elif quote:
            strength = "population"
        if not abstract:
            strength = "title_only"
        design = ("match" if label in ("core", "direct") else
                  "acceptable" if label == "partial" else
                  "weaker" if label == "background" else
                  "mismatch" if label == "exclude" else "unclear")
        judgment = {
            "cluster_id": cluster["cluster_id"],
            "label": label,
            "matched_criteria": matched,
            "violated_criteria": violated,
            "evidence": [{"field": field, "quote": quote,
                          "record_id": cluster["canonical_record_id"]}],
            "evidence_strength": strength,
            "design_fit": design,
            "within_time_range": screen.infer_time_fit({}, cluster, time_range),
            "rationale": "Synthetic gold-label evaluation; not an official case.",
            "confidence": 0.9 if label in ("core", "direct") else
                          0.7 if label == "partial" else
                          0.6 if label == "background" else
                          0.3 if label == "pending" else 0.8,
            "needs_human": label == "pending",
        }
        judgments.append(judgment)
    return judgments


def evaluate_result(result, case, k, extra=None):
    gold = (case.get("gold") or {}).get("record_labels") or {}
    worklist = result.get("worklist_for_eval") or {}
    ranked = result.get("ranked_results") or []
    ids = [item.get("cluster_id") for item in ranked]
    cluster_gold = {cluster["cluster_id"]: cluster_gold_label(cluster, gold)
                    for cluster in worklist.get("clusters") or []}
    gold_labels_for_ranked = [cluster_gold.get(cluster_id) for cluster_id in ids]
    predicted = {
        item.get("cluster_id"): item.get("relevance_label") or item.get("label")
        for key in ("ranked_results", "review_queue", "excluded")
        for item in (result.get(key) or [])
    }
    gold_total, gold_ids = gold_relevant_clusters(worklist, gold)
    key_records = set((case.get("gold") or {}).get("key_records") or [])
    key_ids = set()
    for cluster in worklist.get("clusters") or []:
        if set(cluster.get("record_ids") or []) & key_records:
            key_ids.add(cluster["cluster_id"])
    study_keys = [item.get("doi") or screen.norm_title(item.get("title"))
                  for item in ranked]
    metrics = metrics_from_ranked(gold_labels_for_ranked, ids, gold_total,
                                  key_ids, k, study_keys=study_keys)
    # Label accuracy over every cluster with a gold label.
    label_matches = 0
    label_total = 0
    predicted_relevant = 0
    relevant_predicted_correct = 0
    gold_relevant_predicted = 0
    for cluster_id, gold_label in cluster_gold.items():
        if not gold_label:
            continue
        label_total += 1
        prediction = predicted.get(cluster_id)
        if prediction == gold_label:
            label_matches += 1
        if prediction in RELEVANT:
            predicted_relevant += 1
            if gold_label in RELEVANT:
                relevant_predicted_correct += 1
        if gold_label in RELEVANT and prediction in RELEVANT:
            gold_relevant_predicted += 1
    # Duplicate extras in the top-k clusters (by DOI/title key).
    seen = set()
    duplicate_extras = 0
    for item in ranked[:k]:
        key = item.get("doi") or screen.norm_title(item.get("title"))
        if key in seen:
            duplicate_extras += 1
        seen.add(key)
    metrics.update({
        "records_input": result.get("summary", {}).get("records_input"),
        "clusters": result.get("summary", {}).get("clusters"),
        "records_merged": result.get("summary", {}).get("records_merged"),
        "pending": result.get("summary", {}).get("pending"),
        "review_queue": len(result.get("review_queue") or []),
        "excluded": result.get("summary", {}).get("excluded"),
        "coverage_complete": result.get("summary", {}).get("coverage_complete"),
        "evidence_verified": all(
            evidence.get("verified") is True
            for item in result.get("ranked_results") or []
            for evidence in item.get("evidence") or []),
        "label_accuracy": round(label_matches / label_total, 3)
        if label_total else None,
        "label_precision_relevant": round(
            relevant_predicted_correct / predicted_relevant, 3)
        if predicted_relevant else None,
        "label_recall_relevant": round(
            gold_relevant_predicted / max(1, gold_total), 3),
        "duplicate_records_in_top_k": duplicate_extras,
    })
    if extra:
        metrics.update(extra)
    return metrics


def kendall_tau(left, right):
    right_positions = {value: index for index, value in enumerate(right)}
    common = [value for value in left if value in right_positions]
    positions = [right_positions[value] for value in common]
    concordant = 0
    discordant = 0
    for index in range(len(positions)):
        for other in range(index + 1, len(positions)):
            if positions[index] < positions[other]:
                concordant += 1
            elif positions[index] > positions[other]:
                discordant += 1
    total = concordant + discordant
    return round((concordant - discordant) / total, 3) if total else None


def cluster_key(cluster):
    return "|".join(sorted(cluster.get("record_ids") or []))


def run_ordered_keys(case_data, k, shuffle=False, seed=13):
    import random
    data = dict(case_data)
    records = list(data.get("candidates") or [])
    if shuffle:
        random.Random(seed).shuffle(records)
    data["candidates"] = records
    import tempfile
    with tempfile.TemporaryDirectory(prefix="stability-") as tmp:
        case_path = Path(tmp) / "case.json"
        case_path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                             encoding="utf-8")
        prepared = screen.prepare(case_path, None, pdf_mode="off")
        worklist = prepared["worklist"]
        gold = (data.get("gold") or {}).get("record_labels") or {}
        judgments = oracle_judgments(worklist, gold)
        result = screen.assemble(worklist, judgments, auto_missing=False,
                                 taxonomy=skill_config.load_taxonomy(),
                                 weights=skill_config.load_weights())
        cluster_map = {cluster["cluster_id"]: cluster
                       for cluster in worklist.get("clusters") or []}
        keys = [cluster_key(cluster_map.get(item["cluster_id"], {}))
                for item in result.get("ranked_results") or []]
        key_records = set((data.get("gold") or {}).get("key_records") or [])
        key_clusters = {cluster_key(cluster)
                        for cluster in cluster_map.values()
                        if set(cluster.get("record_ids") or []) & key_records}
        key_rank = None
        for index, key in enumerate(keys, 1):
            if key in key_clusters:
                key_rank = index
                break
        return {"keys": keys, "key_rank": key_rank}


def stability_check(case_path, k=None):
    data = json.loads(Path(case_path).read_text(encoding="utf-8"))
    k = int(k or data.get("k") or 10)
    original = run_ordered_keys(data, k, shuffle=False)
    shuffled = run_ordered_keys(data, k, shuffle=True)
    original_top = original["keys"][:k]
    shuffled_top = shuffled["keys"][:k]
    union = set(original_top) | set(shuffled_top)
    intersection = set(original_top) & set(shuffled_top)
    return {
        "k": k,
        "top_k_jaccard": round(len(intersection) / len(union), 3) if union else 1.0,
        "kendall_tau_common": kendall_tau(original["keys"], shuffled["keys"]),
        "key_rank_original": original["key_rank"],
        "key_rank_shuffled": shuffled["key_rank"],
        "top_k_overlap": len(intersection),
    }


def evaluate_case(case_path, profiles=None):
    case = json.loads(Path(case_path).read_text(encoding="utf-8"))
    taxonomy = skill_config.load_taxonomy()
    base_weights = skill_config.load_weights()
    prepared = screen.prepare(case_path, None, pdf_mode="off")
    worklist = prepared["worklist"]
    k = int(case.get("k") or worklist.get("k") or 10)
    gold = (case.get("gold") or {})
    gold_labels = gold.get("record_labels") or {}

    baseline = evaluate_baseline(case, prepared)

    auto_used, auto_count, auto_ids = auto_judge.auto_fill(worklist, [], taxonomy)
    auto_result = screen.assemble(worklist, auto_used, auto_missing=False,
                                  taxonomy=taxonomy, weights=base_weights)
    auto_result["worklist_for_eval"] = worklist
    skill_auto = evaluate_result(auto_result, case, k,
                                 {"auto_filled": auto_count})

    oracle = oracle_judgments(worklist, gold_labels)
    oracle_result = screen.assemble(worklist, oracle, auto_missing=False,
                                    taxonomy=taxonomy, weights=base_weights)
    oracle_result["worklist_for_eval"] = worklist
    skill_oracle = evaluate_result(oracle_result, case, k)

    ablations = {}
    ablations["input_order_stability"] = stability_check(case_path, k)
    # No-dedup ablation: keep every export row separate.
    original_should_merge = screen.should_merge
    try:
        screen.should_merge = lambda left, right: (False, "")
        no_dedup_prepared = screen.prepare(case_path, None, pdf_mode="off")
        no_dedup_worklist = no_dedup_prepared["worklist"]
        no_dedup_used, _, _ = auto_judge.auto_fill(no_dedup_worklist, [],
                                                    taxonomy)
        no_dedup_result = screen.assemble(no_dedup_worklist, no_dedup_used,
                                          auto_missing=False,
                                          taxonomy=taxonomy,
                                          weights=base_weights)
        no_dedup_result["worklist_for_eval"] = no_dedup_worklist
        ablations["no_dedup_auto"] = evaluate_result(
            no_dedup_result, case, k)
    finally:
        screen.should_merge = original_should_merge

    if profiles:
        profile_results = {}
        for profile in profiles:
            weights = skill_config.load_weights(profile)
            profile_result = screen.assemble(worklist, oracle,
                                             auto_missing=False,
                                             taxonomy=taxonomy,
                                             weights=weights)
            profile_result["worklist_for_eval"] = worklist
            profile_results[profile] = evaluate_result(profile_result, case, k)
        ablations["weight_profiles_oracle"] = profile_results

    return {
        "case_id": case.get("case_id"),
        "k": k,
        "records": len(case.get("candidates") or []),
        "clusters": worklist.get("cluster_count"),
        "gold_relevant_clusters": gold_relevant_clusters(worklist,
                                                          gold_labels)[0],
        "baseline_title_only": baseline,
        "skill_auto": skill_auto,
        "skill_gold_labels": skill_oracle,
        "ablations": ablations,
    }


def summarize(cases):
    def avg(key, source="skill_auto"):
        values = [case[source].get(key) for case in cases
                  if isinstance(case[source].get(key), (int, float))]
        return round(sum(values) / len(values), 3) if values else None
    summary = {}
    for source in ("baseline_title_only", "skill_auto", "skill_gold_labels"):
        summary[source] = {
            "mean_precision_at_k": avg("precision_at_k", source),
            "mean_unique_precision_at_k": avg("unique_precision_at_k", source),
            "mean_ndcg_at_k": avg("nDCG_at_k", source),
            "mean_mrr": avg("MRR", source),
            "mean_recall_at_k": avg("recall_at_k", source),
            "mean_key_rank": avg("key_paper_rank", source),
            "mean_review_queue": avg("review_queue", source),
        }
    return summary


def render_markdown(report):
    lines = []
    lines.append("# Synthetic benchmark (not an official score)")
    lines.append("")
    lines.append("Generated: %s" % report["generated_at"])
    lines.append("")
    lines.append("All cases under `examples/benchmark/` are fictitious and "
                 "explicitly labeled synthetic. They exercise the failure modes "
                 "named in the task (title traps, versions, missing metadata, "
                 "conflicts, retractions). They are not organizer cases and the "
                 "numbers below are not official benchmark results.")
    lines.append("")
    lines.append("## Summary (mean over %d synthetic cases)" % report["case_count"])
    lines.append("")
    lines.append("| Condition | P@k | Unique P@k | nDCG@k | Recall@k | Key-paper rank | Review queue |")
    lines.append("|---|---|---|---|---|---|---|")
    for source, label in (("baseline_title_only", "Naive title-keyword baseline"),
                          ("skill_auto", "Skill (auto fallback)"),
                          ("skill_gold_labels", "Skill (gold labels, ranking only)")):
        summary = report["summary"][source]
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            label, summary["mean_precision_at_k"],
            summary["mean_unique_precision_at_k"],
            summary["mean_ndcg_at_k"],
            summary["mean_recall_at_k"], summary["mean_key_rank"],
            summary["mean_review_queue"]))
    lines.append("")
    for case in report["cases"]:
        lines.append("## %s" % case["case_id"])
        lines.append("")
        lines.append("- records: %s -> clusters: %s; gold relevant clusters: %s; k=%s" % (
            case["records"], case["clusters"], case["gold_relevant_clusters"],
            case["k"]))
        lines.append("")
        lines.append("| Condition | P@k | Unique P@k | nDCG | R@k | Key rank | Duplicates in top-k | Review |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for source, label in (("baseline_title_only", "Title baseline"),
                              ("skill_auto", "Skill auto"),
                              ("skill_gold_labels", "Skill gold labels")):
            metrics = case[source]
            lines.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
                label, metrics["precision_at_k"],
                metrics.get("unique_precision_at_k"),
                metrics.get("nDCG_at_k"),
                metrics["recall_at_k"],
                metrics.get("key_paper_rank"), metrics.get(
                    "duplicate_records_in_top_k", "-"),
                metrics.get("review_queue", "-")))
        no_dedup = (case.get("ablations") or {}).get("no_dedup_auto")
        if no_dedup:
            lines.append("")
            lines.append("No-dedup ablation (auto): P@k=%s, unique P@k=%s, "
                         "R@k=%s, duplicates in top-k=%s, merged=%s" % (
                             no_dedup["precision_at_k"],
                             no_dedup.get("unique_precision_at_k"),
                             no_dedup["recall_at_k"],
                             no_dedup.get("duplicate_records_in_top_k", "-"),
                             no_dedup.get("records_merged")))
        profiles = (case.get("ablations") or {}).get("weight_profiles_oracle")
        if profiles:
            lines.append("")
            lines.append("Weight profiles (gold labels): " + "; ".join(
                "%s P@k=%s R@k=%s" % (name, metrics["precision_at_k"],
                                      metrics["recall_at_k"])
                for name, metrics in profiles.items()))
        lines.append("")
    lines.append("## Interpretation")
    lines.append("")
    lines.append("- The title-only baseline is intentionally naive; it shows the "
                 "failure mode the task describes.")
    lines.append("- `Skill (gold labels)` isolates ranking quality from labeling "
                 "quality; `Skill (auto fallback)` is the honest end-to-end "
                 "fallback when the Agent leaves judgments blank.")
    lines.append("- The no-dedup ablation shows how duplicate exports inflate "
                 "the candidate set and top-k.")
    lines.append("- Re-run: `python3 scripts/evaluate.py --out "
                 "examples/evaluation.json --markdown examples/evaluation.md`.")
    lines.append("")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--benchmark-dir", default=str(
        SCRIPT_DIR.parent / "examples" / "benchmark"))
    parser.add_argument("--out", default=str(
        SCRIPT_DIR.parent / "examples" / "evaluation.json"))
    parser.add_argument("--markdown", default=str(
        SCRIPT_DIR.parent / "examples" / "evaluation.md"))
    parser.add_argument("--profiles", default="balanced,evidence_first,"
                                              "conservative_review")
    args = parser.parse_args(argv)
    benchmark_dir = Path(args.benchmark_dir)
    case_files = sorted(benchmark_dir.glob("*.json"))
    if not case_files:
        raise SystemExit("no benchmark cases found in %s" % benchmark_dir)
    profiles = [profile.strip() for profile in args.profiles.split(",")
                if profile.strip()]
    cases = [evaluate_case(path, profiles) for path in case_files]
    report = {
        "synthetic": True,
        "notice": "Synthetic benchmark only; not official organizer data or "
                  "scores.",
        "generated_at": utcnow(),
        "case_count": len(cases),
        "cases": cases,
        "summary": summarize(cases),
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2) +
                              "\n", encoding="utf-8")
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
