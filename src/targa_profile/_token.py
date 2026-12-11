"""Splits text into the words that wording rules are matched on.

A word is a run of letters, a number is a run of digits (with a dot or comma
between two digits kept inside it), and every Chinese or Japanese character
is a word of its own. Everything else separates words. Used on the rule
files and on unmasked text, so both are split the same way. Offsets are code
points. Linear in the length of the text.
"""

from __future__ import annotations

import json
from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files


@dataclass(frozen=True)
class Token:
    #: The word, with "ё" read as "е" so that both spellings match.
    text: str
    #: First code point in the text.
    start: int
    #: One past the last code point in the text.
    end: int
    #: True for a run of digits.
    number: bool
    #: True when a sentence break (a full stop, a question or exclamation
    #: mark, a semicolon, a line break) stands between this token and the one
    #: before it.
    after_break: bool


@lru_cache(maxsize=1)
def _alnum() -> tuple[list[int], list[int], str]:
    data = json.loads(files("targa_profile").joinpath("_unicode.json").read_text(encoding="utf-8"))
    starts = [a for a, _ in data["alphanumeric"]]
    ends = [b for _, b in data["alphanumeric"]]
    return starts, ends, data["unicode_version"]


def unicode_version() -> str:
    return _alnum()[2]


def is_alphanumeric(c: str) -> bool:
    """As Rust's ``char::is_alphanumeric``: Alphabetic or Numeric, from the
    bundled table so that every Python version agrees."""
    cp = ord(c)
    if cp < 0x80:
        return c.isalnum()
    starts, ends, _ = _alnum()
    i = bisect_right(starts, cp) - 1
    return i >= 0 and cp <= ends[i]


_WHITE_SPACE = frozenset(
    "\t\n\x0b\x0c\r \x85\xa0        "
    "        　"
)


def is_whitespace(c: str) -> bool:
    """As Rust's ``char::is_whitespace`` (the White_Space property)."""
    return c in _WHITE_SPACE


def trim(s: str) -> str:
    """As Rust's ``str::trim``."""
    a, b = 0, len(s)
    while a < b and s[a] in _WHITE_SPACE:
        a += 1
    while b > a and s[b - 1] in _WHITE_SPACE:
        b -= 1
    return s[a:b]


def is_han(c: str) -> bool:
    """Chinese characters, kana and the CJK compatibility block: one word each."""
    cp = ord(c)
    return (
        0x3040 <= cp <= 0x30FF  # Hiragana, Katakana
        or 0x3400 <= cp <= 0x4DBF  # CJK Extension A
        or 0x4E00 <= cp <= 0x9FFF  # CJK Unified Ideographs
        or 0xF900 <= cp <= 0xFAFF  # CJK Compatibility Ideographs
        or 0x20000 <= cp <= 0x3134F  # CJK Extensions B to G
    )


def _is_digit(c: str) -> bool:
    return "0" <= c <= "9"


def _is_letter(c: str) -> bool:
    return not _is_digit(c) and not is_han(c) and is_alphanumeric(c)


_MARKS = (
    (0x0300, 0x036F),
    (0x0483, 0x0489),
    (0x0591, 0x05C7),
    (0x0610, 0x061A),
    (0x064B, 0x065F),
    (0x0900, 0x0DFF),
    (0x1AB0, 0x1AFF),
    (0x1DC0, 0x1DFF),
    (0x20D0, 0x20FF),
    (0xFE20, 0xFE2F),
)


def _is_mark(c: str) -> bool:
    """A combining mark that belongs to the letter before it (Devanagari vowel
    signs and the like)."""
    cp = ord(c)
    return any(a <= cp <= b for a, b in _MARKS) and not is_alphanumeric(c)


_BREAKS = frozenset(".!?;\n\r…。！？；|")


def _thousands(text: str, at: int) -> bool:
    """Does ``text[at:]`` start with exactly three digits?"""
    if at + 3 > len(text):
        return False
    if not all(_is_digit(text[i]) for i in range(at, at + 3)):
        return False
    return not (at + 3 < len(text) and _is_digit(text[at + 3]))


def _fold(word: str) -> str:
    return word.replace("ё", "е") if "ё" in word else word


def tokens(text: str) -> list[Token]:
    """The words and numbers of ``text``, in order."""
    out: list[Token] = []
    n = len(text)
    i = 0
    broken = False
    while i < n:
        c = text[i]
        at = i
        i += 1
        if is_han(c):
            out.append(Token(c, at, i, False, broken))
            broken = False
        elif _is_digit(c):
            end = i
            while i < n:
                nxt = text[i]
                if _is_digit(nxt):
                    i += 1
                    end = i
                elif nxt in ".," and i + 1 < n and _is_digit(text[i + 1]):
                    i += 1
                    end = i
                elif nxt in " \xa0 " and _thousands(text, i + 1):
                    # "50 000": a group of three digits after a space.
                    i += 1
                    end = i
                else:
                    break
            out.append(Token(text[at:end], at, end, True, broken))
            broken = False
        elif _is_letter(c):
            end = i
            while i < n and (_is_letter(text[i]) or _is_mark(text[i])):
                i += 1
                end = i
            # "R$", "US$", "C$": a currency sign, not a word. Rust counts the
            # length in UTF-8 bytes.
            if end < n and text[end] == "$" and len(text[at:end].encode("utf-8", "surrogatepass")) <= 3:
                continue
            out.append(Token(_fold(text[at:end]), at, end, False, broken))
            broken = False
        elif c in _BREAKS:
            broken = True
    return out
