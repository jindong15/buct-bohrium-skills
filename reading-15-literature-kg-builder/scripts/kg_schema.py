#!/usr/bin/env python3
"""
kg_schema.py — Canonical ontology, normalization helpers, and conservative
non-merge guardrails for scientific literature knowledge graph construction.
"""

from __future__ import annotations

import re
from typing import Dict, Set, Tuple


ALLOWED_NODE_TYPES: Set[str] = {
    "Researcher",
    "Material",
    "Method",
    "Task",
    "Dataset",
    "Metric",
    "Finding",
    "Condition",
    "Model_or_System",
    "Software_or_Tool",
    "Concept",
}

ALLOWED_EDGE_TYPES: Set[str] = {
    "USES",
    "EVALUATES_ON",
    "MEASURED_BY",
    "ACHIEVES",
    "COMPARES_WITH",
    "OUTPERFORMS",
    "SUPPORTS",
    "CONTRADICTS",
    "EXTENDS",
    "DERIVES_FROM",
    "PART_OF",
    "APPLIES_TO",
    "REPORTS",
    "AUTHORED_BY",
    "UNDER_CONDITION",
    "CITED_CLAIM",
}

ALLOWED_CLAIM_ORIGINS: Set[str] = {
    "author_self_report",
    "cited_work",
    "cross_paper_comparison",
}

ALLOWED_EVIDENCE_STRENGTH: Set[str] = {
    "direct",
    "comparative",
    "indirect_cited",
    "uncertain",
}

# Generic scientific terms that refer to distinct physical samples, model instances,
# datasets, or experimental setups across papers and MUST NOT be force-merged across papers.
GENERIC_NON_MERGE_TERMS: Set[str] = {
    "model", "models", "method", "methods", "approach", "framework", "system",
    "baseline", "baselines", "algorithm", "network", "neural network",
    "sample", "samples", "specimen", "material", "materials", "catalyst", "catalysts",
    "membrane", "film", "solution", "device", "sensor", "substrate", "composite",
    "dataset", "datasets", "corpus", "benchmark", "data", "cohort", "patients",
    "experiment", "experiments", "trial", "assay", "control", "control group",
    "treatment", "treatment group", "simulation", "protocol", "pipeline",
    "metric", "metrics", "score", "accuracy", "loss", "error", "performance",
    "efficiency", "stability", "yield", "selectivity", "sensitivity", "specificity",
    "result", "results", "finding", "findings", "conclusion", "study", "paper",
    "模型", "方法", "基线", "样品", "材料", "催化剂", "数据集", "实验", "对照组", "指标", "性能", "结论",
}

FABRICATED_PAGE_RE = re.compile(
    r"(?:\bpage\s*\d+\b|\bp\.\s*\d+\b|第\s*\d+\s*页)",
    re.IGNORECASE,
)


def normalize_surface(text: str) -> str:
    """Case-fold and normalize whitespace/punctuation for conservative surface comparison."""
    s = text.strip().lower()
    s = re.sub(r"[\u2010-\u2015\-_/]+", " ", s)
    s = re.sub(r"[^\w\s\u4e00-\u9fff]+", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def extract_acronym_pair(name: str) -> Tuple[str, str]:
    """
    If `name` has the form 'Full Name (ACR)' or 'ACR (Full Name)',
    return (full_norm, acr_norm); otherwise ('', '').
    """
    m = re.match(r"^(.+?)\s*\(\s*([A-Za-z][A-Za-z0-9\-]{1,15})\s*\)$", name.strip())
    if m:
        full_part = normalize_surface(m.group(1))
        acr_part = m.group(2).strip().upper()
        if len(full_part.split()) >= 2:
            return full_part, acr_part
    return "", ""


def is_generic_term(name: str) -> bool:
    norm = normalize_surface(name)
    if norm in GENERIC_NON_MERGE_TERMS:
        return True
    # Also catch 'proposed method', 'our model', 'baseline method', 'control sample', etc.
    if re.fullmatch(
        r"(?:our|the|proposed|novel|this|standard|conventional|baseline|control|test|raw|target|reference|new)\s+"
        r"(?:model|method|approach|framework|system|sample|material|catalyst|dataset|baseline|pipeline|algorithm|group|setup)",
        norm,
    ):
        return True
    return False


def normalize_quote_for_match(text: str) -> str:
    """Whitespace & punctuation tolerant normalization for verbatim quote verification."""
    s = text.strip().lower()
    s = s.replace("\u00a0", " ").replace("\u2019", "'").replace("\u2018", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"').replace("\u2013", "-").replace("\u2014", "-")
    s = re.sub(r"\s+", " ", s)
    return s


def summarize_schema() -> Dict[str, object]:
    return {
        "allowed_node_types": sorted(ALLOWED_NODE_TYPES),
        "allowed_edge_types": sorted(ALLOWED_EDGE_TYPES),
        "allowed_claim_origins": sorted(ALLOWED_CLAIM_ORIGINS),
        "allowed_evidence_strength": sorted(ALLOWED_EVIDENCE_STRENGTH),
        "generic_non_merge_term_count": len(GENERIC_NON_MERGE_TERMS),
    }
