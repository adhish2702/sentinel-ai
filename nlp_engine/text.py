"""Text helpers shared by entity resolution, retrieval and answer composition."""

from __future__ import annotations

import re
import unicodedata

# Letters that NFKD does not decompose into a base letter plus an accent.
_SPECIAL = str.maketrans({
    "ß": "ss", "ø": "o", "Ø": "O", "đ": "d", "Đ": "D", "ð": "d", "Ð": "D", "ł": "l", "Ł": "L", "ı": "i", "İ": "I",
    "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "þ": "th", "Þ": "Th",
})
_APOSTROPHES = re.compile(r"['’‘`´]+")
_NON_WORD = re.compile(r"[^a-z0-9]+")


def strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.translate(_SPECIAL))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalize(text: str) -> str:
    """Lower case, no accents, apostrophes removed (N'Golo -> ngolo), punctuation to single spaces."""
    text = _APOSTROPHES.sub("", strip_accents(text)).lower()
    return _NON_WORD.sub(" ", text).strip()


def tokens(text: str) -> list[str]:
    return normalize(text).split()


def short_season(season: str) -> str:
    """"2015/2016" -> "2015/16"."""
    return f"{season[:4]}/{season[-2:]}" if re.fullmatch(r"\d{4}/\d{4}", season) else season


def join_words(items: list[str], conjunction: str = "and") -> str:
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} {conjunction} {items[-1]}"


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def plural(n: int | float, singular: str, plural_form: str | None = None) -> str:
    return f"{n} {singular if n == 1 else plural_form or singular + 's'}"


def singular(label: str) -> str:
    """"goals" -> "goal", "key passes" -> "key pass", "tackles won" -> "tackle won"; for a count of one."""
    return re.sub(r"\b(\w{2,}?)(?:(?<=ss)es|(?<=ch)es|(?<!s)s)\b", r"\1", label)


def number(value: float | int | None, digits: int = 2) -> str:
    """Compact figure for prose: 12, 0.63, 1,517. ``None`` renders as "not available"."""
    if value is None:
        return "not available"
    if isinstance(value, int) or float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.{digits}f}"


def the_league(name: str) -> str:
    """"the Premier League" but "Serie A"."""
    return f"the {name}" if name in ("Premier League", "Bundesliga") else name
