"""Display names and URL slugs for sports and federations (spec §4.3, §9.1)."""
from __future__ import annotations

import re

SPORT_SHORT = {
    "сноуборд, ски бягане, ски алпийски дисциплини и ски скок": "ски спортове",
    "тенис, падел, пикълбол": "тенис, падел",
    "художествена гимнастика": "худ. гимнастика",
    "кик-бокс и муай-тай": "кик-бокс",
    "риболовни спортове": "риболов",
    "алпинизъм, спортно катерене, ледено катерене и ски-алпинизъм": "алпинизъм и катерене",
    "американски футбол и флаг футбол": "американски футбол",
    "стрелба с предно пълнещо оръжие": "стрелба (предно пълнещо)",
    "спорт за хора с увреждания": "спорт за хора с увр.",
    "акробатичен рокендрол и буги вуги": "акробатичен рокендрол",
    "за хора с ограничени способности или здравни проблеми съобразно техните интереси и възможности":
        "хора с огранич. способности",
}

_FED_PREFIXES = [
    ("Българска национална федерация", "БНФ"),
    ("Българска федерация", "БФ"),
    ("Българска конфедерация", "БК"),
]


def sport_short(name: str) -> str:
    return SPORT_SHORT.get(name, name)


def federation_short(name: str) -> str:
    for long, short in _FED_PREFIXES:
        if name.startswith(long):
            return short + name[len(long):]
    return name


# Official Bulgarian transliteration (Закон за транслитерацията, 2009)
_TR = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ж": "zh", "з": "z", "и": "i", "й": "y",
    "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sht", "ъ": "a", "ь": "y", "ю": "yu", "я": "ya",
}


def transliterate(text: str) -> str:
    low = (text or "").lower()
    low = re.sub(r"ия\b", "ia", low)  # word-final "ия" -> "ia"
    return "".join(_TR.get(ch, ch) for ch in low)


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", transliterate(text)).strip("-")
    return s or "x"


def unique_slugs(names: list[str]) -> dict[str, str]:
    """Stable slugs; a collision gets -2, -3 … in the order of the sorted names."""
    out: dict[str, str] = {}
    used: set[str] = set()
    for name in sorted(names):
        base = slugify(name)
        slug, n = base, 2
        while slug in used:
            slug, n = f"{base}-{n}", n + 1
        used.add(slug)
        out[name] = slug
    return out
