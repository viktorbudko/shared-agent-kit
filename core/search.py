"""Shared capability: simple keyword scoring. No model, no cost, same answer every time."""
from __future__ import annotations

import re


def words(text: str) -> set[str]:
    # Five-letter stems let "invoice" match "invoicing" and handle Russian case endings.
    return {w[:5] for w in re.findall(r"\w+", text.lower()) if len(w) > 2}


def score(query: str, text: str) -> int:
    return len(words(query) & words(text))
