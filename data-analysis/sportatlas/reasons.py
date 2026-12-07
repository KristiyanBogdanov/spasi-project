"""Rule-based categories for the free-text deletion reason.

The category describes the wording of the stated ground, not the real cause. The free text itself
never leaves the private zone; only the category is exported.
"""
from __future__ import annotations

import re

REASON_RULES_VERSION = "reasons-1.0"
REASON_RULES = [  # (category, regex on the reason text) - first match wins; several matches => 'multiple'
    ("membership_terminated_by_federation", r"^Прекратено членство"),
    ("expelled_by_federation", r"^Изключен"),
    ("minister_order", r"^Заповед\s*№\s*РД"),
    ("court_ruling", r"^Определение\s*№"),
    ("zfvs_new_federation_licence", r"^На основание чл\..*издаване на лиценз"),
    ("zfvs_article_only", r"^На основание чл\.[^-]*ЗФВС\s*$"),
]
REASON_BG = {
    "membership_terminated_by_federation": "Прекратено членство във федерацията",
    "expelled_by_federation": "Изключване от федерацията",
    "minister_order": "Заповед на министъра (във връзка със ЗФВС)",
    "court_ruling": "Съдебно определение (адм. дело)",
    "zfvs_new_federation_licence": "ЗФВС – издаден лиценз на друга федерация",
    "zfvs_article_only": "Само позоваване на член от ЗФВС",
    "other": "Друго / некатегоризирано",
    "unknown": "Без посочено основание",
}
REASON_CATEGORIES = [c for c, _ in REASON_RULES] + ["multiple", "other", "unknown"]


def classify_reason(text: str) -> str:
    if not text:
        return "unknown"
    hits = [cat for cat, rx in REASON_RULES if re.search(rx, text)]
    return hits[0] if len(hits) == 1 else ("multiple" if hits else "other")
