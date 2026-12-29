"""Spelling variants to search for. A variant is a search idea, not proof that two people match."""
from __future__ import annotations

ENGLISH = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяіўґєї",
                   "a b v g d e e zh z i y k l m n o p r s t u f kh ts ch sh shch _ y _ e yu ya i u g ye yi".split()))
POLISH = {**ENGLISH, **dict(zip("вжйхцчшщюя", "w ż j ch c cz sz szcz ju ja".split()))}


def variants(name: str) -> list[str]:
    low = name.strip().lower()
    cyrillic = {low, low.replace("ь", ""), low.replace("ё", "е"), low.replace("е", "ѣ")}
    for a, b in (("дьк", "тьк"), ("дк", "тк"), ("о", "а")):  # consonants that sound alike, unstressed o/a
        cyrillic |= {w.replace(a, b) for w in list(cyrillic)}
    old = {w + "ъ" for w in cyrillic if w and w[-1] in "бвгджзклмнпрстфхцчшщ"}
    latin = {"".join(table.get(ch, ch) for ch in low).replace("_", "") for table in (ENGLISH, POLISH)}
    return sorted(w.capitalize() for w in cyrillic | old | latin if w)
