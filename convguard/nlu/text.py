"""Text canonicalisation and sentence segmentation.

Both run *before* any classifier. They exist because the approximate layer is
the attack surface: zero-width characters, homoglyphs, spaced-out letters and
leetspeak are the cheapest ways to slip a sensitive phrase past a pattern.
"""

from __future__ import annotations

import re
import unicodedata
from typing import List

_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"})
_ABBREV = re.compile(r"\b(rs|mr|mrs|ms|dr|no|vs|approx|e\.g|i\.e|a\.m|p\.m)\.(?=\s|\d|$)", re.I)
_SPACED = re.compile(r"(?<![A-Za-z0-9])(?:[A-Za-z][\s.\-_*]){3,}[A-Za-z](?![A-Za-z0-9])")
_LEET_TOKEN = re.compile(r"[A-Za-z0-9@$]*[A-Za-z][013457@$][A-Za-z][A-Za-z0-9@$]*")
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})
# Cyrillic / Greek look-alikes that NFKC leaves untouched.
_CONFUSABLES = str.maketrans({
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x", "у": "y", "і": "i", "ј": "j",
    "ѕ": "s", "һ": "h", "ԁ": "d", "ɡ": "g", "ո": "n", "ν": "v", "ο": "o", "ρ": "p", "α": "a",
    "ε": "e", "ι": "i", "κ": "k", "τ": "t", "Α": "A", "Β": "B", "Ε": "E", "Ο": "O", "С": "C",
    "Р": "P", "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "Т": "T", "Х": "X",
})
_MARKUP = re.compile(r"[*_`~#>|]+")


def normalise(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).translate(_QUOTES).translate(_CONFUSABLES)
    t = "".join(ch for ch in t if unicodedata.category(ch) not in ("Cf", "Cc") or ch in "\n\t")
    t = _MARKUP.sub(" ", t)
    t = _ABBREV.sub(lambda m: m.group(1), t)
    t = _SPACED.sub(lambda m: re.sub(r"[\s.\-_*]", "", m.group(0)), t)
    t = _LEET_TOKEN.sub(lambda m: m.group(0).translate(_LEET), t)
    # a newline only ends a sentence if the line itself ended with punctuation
    t = re.sub(r"(?<![.!?:;])\n+(?!\s*[-•\d])", " ", t)
    t = re.sub(r"[ \t]+", " ", t)
    return t.strip()


_SPLIT = re.compile(r"(?<=[.!?:])\s+|\n+|;\s*|\s+[•\-]\s+")


def segment(text: str) -> List[str]:
    """Split canonical text into sentence-like units."""
    parts = [p.strip(" \t\"'()[]") for p in _SPLIT.split(text)]
    return [p for p in parts if p and re.search(r"\w", p)]
