#!/usr/bin/env python3
"""Configuration loader for weekly-skill.

Loads `config/weights.json` and `config/taxonomy.json` from the skill directory
(or WEEKLY_SKILL_CONFIG_DIR), applies an optional named weight profile, and
exposes normalized label mappings. Falls back to built-in defaults so the
engine still runs if a config file is missing.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULT_TAXONOMY = {
    "version": "3.0.0",
    "labels": {
        "core": {"zh": "核心证据", "decision": "keep",
                 "relevance_class": "direct", "evidence_role": "core_evidence",
                 "ranked": True, "tier": 0},
        "direct": {"zh": "直接相关", "decision": "keep",
                   "relevance_class": "direct", "evidence_role": "core_evidence",
                   "ranked": True, "tier": 1},
        "partial": {"zh": "间接相关", "decision": "keep",
                    "relevance_class": "indirect",
                    "evidence_role": "method_reference", "ranked": True,
                    "tier": 2},
        "background": {"zh": "背景资料", "decision": "keep",
                       "relevance_class": "indirect",
                       "evidence_role": "background", "ranked": True,
                       "tier": 3},
        "pending": {"zh": "待定", "decision": "review",
                    "relevance_class": "unclear", "evidence_role": "none",
                    "ranked": False, "tier": 4},
        "exclude": {"zh": "排除", "decision": "exclude",
                    "relevance_class": "irrelevant", "evidence_role": "none",
                    "ranked": False, "tier": 5},
    },
    "aliases": {
        "core": ["core", "关键", "核心", "核心证据", "key"],
        "direct": ["direct", "直接相关", "relevant", "include", "retain",
                   "keep", "保留"],
        "partial": ["partial", "间接相关", "indirect", "部分相关",
                    "method reference", "方法参考", "adjacent"],
        "background": ["background", "背景", "背景资料", "context"],
        "pending": ["pending", "review", "待定", "待复核", "maybe",
                    "uncertain", "needs_review", "unclear"],
        "exclude": ["exclude", "excluded", "排除", "irrelevant", "不相关",
                    "reject", "off-topic"],
    },
    "review_rules": {
        "pending_labels": ["pending"],
        "always_review_if_confidence_below": 0.5,
        "downgrade_ranked_on_violated_essential": True,
        "downgrade_ranked_on_unknown_essential": False,
        "downgrade_exclude_on_matched_essential": True,
        "require_text_for_core": True,
    },
}

DEFAULT_WEIGHTS = {
    "version": "3.0.0",
    "k_default": 10,
    "top_k_expand_boundary_ties": True,
    "tier_points": {"core": 45, "direct": 38, "partial": 24,
                    "background": 10, "pending": 0, "exclude": 0},
    "criteria_per_essential_match": 4,
    "criteria_cap": 20,
    "evidence_points": {"effect": 12, "method": 8, "population": 6,
                        "title_only": 2, "none": 0},
    "design_points": {"match": 12, "acceptable": 8, "weaker": 4,
                      "unclear": 2, "mismatch": 0},
    "recency_points": {"inside": 6, "unknown": 2, "outside": 0,
                       "no_range": 6},
    "completeness_fields": ["doi", "year", "venue", "abstract",
                            "first_author"],
    "completeness_cap": 5,
    "tie_breakers": ["score", "tier", "essential_criteria", "evidence",
                     "design", "year", "published_over_preprint",
                     "completeness", "stable_id"],
    "profiles": {},
}


def config_dir():
    override = os.environ.get("WEEKLY_SKILL_CONFIG_DIR")
    if override:
        return Path(override)
    return Path(__file__).resolve().parent.parent / "config"


def read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def deep_merge(base, override):
    if not isinstance(base, dict) or not isinstance(override, dict):
        return override if override is not None else base
    merged = dict(base)
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_weights(profile=None):
    override = read_json(config_dir() / "weights.json", {})
    weights = deep_merge(DEFAULT_WEIGHTS, override)
    profile = profile or os.environ.get("WEEKLY_SKILL_PROFILE") or "balanced"
    profiles = weights.get("profiles") or {}
    if profile and profile != "balanced" and isinstance(profiles.get(profile), dict):
        weights = deep_merge(weights, profiles[profile])
        weights["active_profile"] = profile
    else:
        weights["active_profile"] = "balanced"
    return weights


def load_taxonomy():
    override = read_json(config_dir() / "taxonomy.json", {})
    taxonomy = deep_merge(DEFAULT_TAXONOMY, override)
    canonical = {}
    for label, info in (taxonomy.get("labels") or {}).items():
        if isinstance(info, dict):
            canonical[label] = dict(info)
    taxonomy["labels"] = canonical
    aliases = {}
    for label, values in (taxonomy.get("aliases") or {}).items():
        if label not in canonical:
            continue
        for value in values or []:
            aliases[normalize_key(value)] = label
    for label in canonical:
        aliases[normalize_key(label)] = label
    taxonomy["normalized_aliases"] = aliases
    return taxonomy


def normalize_key(value):
    import re
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(value).lower())


def normalize_label(value, taxonomy=None):
    if value is None:
        return None
    taxonomy = taxonomy or load_taxonomy()
    key = normalize_key(value)
    return taxonomy.get("normalized_aliases", {}).get(key)


def label_info(label, taxonomy=None):
    taxonomy = taxonomy or load_taxonomy()
    return taxonomy.get("labels", {}).get(label, {})


def ranked_labels(taxonomy=None):
    taxonomy = taxonomy or load_taxonomy()
    labels = [(info.get("tier", 99), label)
              for label, info in taxonomy.get("labels", {}).items()
              if info.get("ranked")]
    return [label for _, label in sorted(labels)]


def all_labels(taxonomy=None):
    taxonomy = taxonomy or load_taxonomy()
    return list(taxonomy.get("labels", {}).keys())


def label_tier(label, taxonomy=None):
    return int(label_info(label, taxonomy).get("tier", 99))


def review_rules(taxonomy=None):
    taxonomy = taxonomy or load_taxonomy()
    return taxonomy.get("review_rules") or DEFAULT_TAXONOMY["review_rules"]
