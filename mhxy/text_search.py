"""Offline name matching shared by the inventory and market."""
from functools import lru_cache


@lru_cache(maxsize=8192)
def phonetics(text):
    from pypinyin import lazy_pinyin
    parts = lazy_pinyin(text)
    return "".join(parts), "".join(part[:1] for part in parts)


def rank(text, term):
    """Return 0 for prefix, 1 for substring, 2 for no match."""
    value, key = text.casefold(), term.casefold()
    if value.startswith(key):
        return 0
    result = 1 if key in value else 2
    if key.isascii() and key.isalnum() and not value.isascii():
        for field in value.splitlines():
            for alias in phonetics(field):
                if alias.startswith(key):
                    return 0
                if key in alias:
                    result = 1
    return result
