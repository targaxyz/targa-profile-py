"""Reads and checks the wording rule files under ``data/wording/``.

A mistake in a rule file raises ``ValueError`` naming the file and the
phrase, the first time the rules are read.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Union

from ._token import is_han, tokens

#: The shortest stem a ``stem*`` word may have, in characters.
MIN_STEM = 4


@dataclass(frozen=True)
class Word:
    """This exact word."""

    text: str


@dataclass(frozen=True)
class Prefix:
    """A word that starts with this stem (written ``stem*``)."""

    text: str


@dataclass(frozen=True)
class Number:
    """Any number (written ``{n}``)."""


@dataclass(frozen=True)
class Gap:
    """Up to two words of any kind (written ``~``)."""


Piece = Union[Word, Prefix, Number, Gap]
NUMBER = Number()
GAP = Gap()

#: Roles: ASK, WARNING, or a category index (an int >= 0).
ASK = -2
WARNING = -1


def slot(role: int) -> int:
    """A small number per role, for tables indexed by role."""
    return role + 2


@dataclass(frozen=True)
class Phrase:
    pieces: tuple[Piece, ...]
    role: int
    strong: bool
    language: str


@dataclass(frozen=True)
class Category:
    name: str
    detail: str
    #: The category counts only when the profile also asks to talk elsewhere.
    needs_ask: bool


@dataclass
class Rules:
    categories: list[Category] = field(default_factory=list)
    phrases: list[Phrase] = field(default_factory=list)
    negations: list[str] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)


def _check_version(doc: Any) -> None:
    version = doc.get("version") if isinstance(doc, dict) else None
    if isinstance(version, bool) or not isinstance(version, (int, float)) or version != 1:
        raise ValueError('"version" must be 1')


def _strings(doc: dict, key: str) -> list[str]:
    value = doc.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f'"{key}" must be a list of strings')
    if not all(isinstance(item, str) for item in value):
        raise ValueError(f'"{key}" must hold only strings')
    return value


def _split_whitespace(s: str) -> list[str]:
    from ._token import is_whitespace

    out: list[str] = []
    word: list[str] = []
    for c in s:
        if is_whitespace(c):
            if word:
                out.append("".join(word))
                word = []
        else:
            word.append(c)
    if word:
        out.append("".join(word))
    return out


def pattern(phrase: str, normalize: Callable[[str], str]) -> tuple[Piece, ...]:
    """Reads one phrase: words separated by spaces, ``stem*``, ``{n}`` and ``~``."""
    pieces: list[Piece] = []
    for word in _split_whitespace(phrase):
        if word == "~":
            pieces.append(GAP)
            continue
        prefix = word.endswith("*")
        if prefix:
            word = word[:-1]
        parts = word.split("{n}")
        for i, part in enumerate(parts):
            if i > 0:
                pieces.append(NUMBER)
            if any(c in part for c in "{}*~"):
                raise ValueError(f'"{part}" holds a stray {{, }}, * or ~')
            found = tokens(normalize(part))
            last = i + 1 == len(parts)
            for j, token in enumerate(found):
                if token.number:
                    raise ValueError("write numbers as {n}")
                if prefix and last and j + 1 == len(found):
                    if len(token.text) < MIN_STEM or any(is_han(c) for c in token.text):
                        raise ValueError(f'the stem "{token.text}" is shorter than {MIN_STEM} letters')
                    pieces.append(Prefix(token.text))
                else:
                    pieces.append(Word(token.text))
            if prefix and last and not found:
                raise ValueError("a * must follow a word")
    if not pieces:
        raise ValueError("the phrase is empty")
    if pieces[0] == GAP or pieces[-1] == GAP:
        raise ValueError("a phrase cannot start or end with ~")
    if any(a == GAP and b == GAP for a, b in zip(pieces, pieces[1:])):
        raise ValueError("two ~ in a row")
    solid = sum(1 for p in pieces if p != GAP)
    words = sum(1 for p in pieces if isinstance(p, (Word, Prefix)))
    if solid < 2 or words == 0:
        raise ValueError("a phrase needs at least two words (or two Chinese characters), one of them a word")
    return tuple(pieces)


def _language(rules: Rules, file: str, text: str, normalize: Callable[[str], str]) -> None:
    doc = json.loads(text)
    if not isinstance(doc, dict):
        raise ValueError("the file must hold an object")
    _check_version(doc)
    language = doc.get("language")
    if not isinstance(language, str):
        raise ValueError('"language" is missing')
    if f"{language}.json" != file:
        raise ValueError(f'"language" is "{language}" but the file is {file}')
    rules.languages.append(language)
    for word in _strings(doc, "negations"):
        found = tokens(normalize(word))
        if len(found) != 1:
            raise ValueError(f'negation "{word}" must be one word')
        rules.negations.append(found[0].text)
    for key, role in (("asks", ASK), ("warnings", WARNING)):
        for phrase in _strings(doc, key):
            try:
                pieces = pattern(phrase, normalize)
            except ValueError as e:
                raise ValueError(f'"{key}" "{phrase}": {e}') from None
            rules.phrases.append(Phrase(pieces, role, False, language))
    names = [c.name for c in rules.categories]
    for key, strong in (("phrases", False), ("strong", True)):
        members = doc.get(key) or {}
        if not isinstance(members, dict):
            members = {}
        for name, items in members.items():
            if name not in names:
                raise ValueError(f'"{key}"."{name}" is not in categories.json')
            category = names.index(name)
            if not isinstance(items, list):
                raise ValueError(f'"{key}"."{name}" must be a list of phrases')
            for item in items:
                if not isinstance(item, str):
                    raise ValueError(f'"{key}"."{name}" must hold only strings')
                try:
                    pieces = pattern(item, normalize)
                except ValueError as e:
                    raise ValueError(f'phrase "{item}": {e}') from None
                rules.phrases.append(Phrase(pieces, category, strong, language))


def load(files: list[tuple[str, str]], normalize: Callable[[str], str]) -> Rules:
    """Reads ``files`` (name and contents, sorted by name). ``normalize``
    turns a word of a rule into the form the text is matched in."""
    rules = Rules()
    found = [text for name, text in files if name == "categories.json"]
    if not found:
        raise ValueError("categories.json is missing")
    try:
        doc = json.loads(found[0])
        if not isinstance(doc, dict):
            raise ValueError("the file must hold an object")
        _check_version(doc)
        categories = doc.get("categories") or {}
        if not isinstance(categories, dict):
            categories = {}
        for name, value in categories.items():
            if not name or not all(c == "_" or "a" <= c <= "z" for c in name):
                raise ValueError(f'"{name}" must be lower case with underscores')
            detail = value.get("detail") if isinstance(value, dict) else None
            if not isinstance(detail, str):
                raise ValueError(f'"{name}" needs a "detail" sentence')
            needs_ask = value.get("needs_ask", False)
            if not isinstance(needs_ask, bool):
                raise ValueError(f'"{name}"."needs_ask" must be true or false')
            rules.categories.append(Category(name, detail, needs_ask))
        if not rules.categories:
            raise ValueError("no categories")
    except ValueError as e:
        raise ValueError(f"categories.json: {e}") from None
    for name, text in files:
        if name == "categories.json":
            continue
        try:
            _language(rules, name, text, normalize)
        except ValueError as e:
            raise ValueError(f"{name}: {e}") from None
    rules.negations = sorted(set(rules.negations))
    return rules
