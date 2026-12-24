"""Accent-insensitive text matching."""

from __future__ import annotations

import unicodedata

# letters that have no decomposition into a base letter plus an accent
_SPECIAL = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ð": "d", "ħ": "h", "ı": "i", "ŧ": "t", "ß": "ss",
                          "æ": "ae", "œ": "oe", "þ": "th", "’": "'"})


def folded(value: str) -> str:
    """Lower-case without accents, so that "ozil" finds "Özil"."""
    decomposed = unicodedata.normalize("NFD", value.strip().lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).translate(_SPECIAL)


def alphabetical(column):
    """Sort key for names. Without it the order follows the language settings of the database, and under
    "C" every name that starts with an accented letter comes after Z."""
    return column.collate("und-x-icu")
