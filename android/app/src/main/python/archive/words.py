"""Bunker's words inside what the Archive works out ahead of time (the index, the Schedule).

The index and the Schedule are built once and kept; the language can change at any time after. So
they keep a reference to a catalogue text (t below) instead of the words, and said() puts the words,
in the language chosen now, in place of each reference when a page reads them. A reference can sit
inside a longer string (a name, " · ", then a reference) and its values can hold
references of their own.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache

import bunker_text

_MARKER = re.compile(r":<[A-Z_]+>$")


def clean(value: str) -> str:
    """Game text to plain lines: escaped newlines become real ones, tap markers go."""
    return _MARKER.sub("", value).replace("\\n", "\n").replace("<br>", "\n").strip("\n")


_START, _END = "\x1f", "\x1e"
_REFERENCE = re.compile(_START + "(.*?)" + _END, re.DOTALL)


def t(key: str, **params) -> str:
    """A reference to the catalogue text key with these values, to keep and show later with said()."""
    return _START + json.dumps([key, params], ensure_ascii=False, separators=(",", ":")) + _END


def t_count(key: str, n: int, **params) -> str:
    """Create a reference to key counted n times.

    The plural form ("one", "few", "other"…) is chosen when it is put in words, by the language of that
    moment (bunker_text.t_count); {n} is the count.
    """
    return _START + json.dumps([key, params, n], ensure_ascii=False, separators=(",", ":")) + _END


def number(n: int) -> str:
    """A reference to the whole number n, written ("1,200", "1.200") in the language of the moment it is shown."""
    return _START + json.dumps([int(n)]) + _END


def _words(match: re.Match) -> str:
    return _reference(match.group(1), bunker_text.revision())


@lru_cache(maxsize=4096)
def _reference(encoded: str, language_version: int) -> str:
    """Dates, quantities and labels recur across Archive entries in the same language."""
    try:
        found = json.loads(encoded)
        if len(found) == 1:
            return bunker_text.number(found[0])
        key, params, *count = found
    except (ValueError, TypeError):
        return ""
    params = {name: said(value) if isinstance(value, str) else value for name, value in params.items()}
    return bunker_text.t_count(key, count[0], **params) if count else bunker_text.t(key, **params)


def said(text):
    """Text with every reference in it put in words; anything else as it is."""
    if isinstance(text, str) and _START in text:
        return _REFERENCE.sub(_words, text)
    return text


def resolve(data):
    """A copy of data (dicts, lists, strings) with every reference put in words."""
    if isinstance(data, dict):
        return {key: resolve(value) for key, value in data.items()}
    if isinstance(data, (list, tuple)):
        return [resolve(value) for value in data]
    return said(data)
