from __future__ import annotations

import unicodedata


def fold(text: str) -> str:
    """Lowercase without accents, so 'velazquez' finds 'Velázquez'."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()
