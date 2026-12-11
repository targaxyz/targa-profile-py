"""Matches the wording rules on unmasked text.

Each phrase is a short list of pieces (words, word stems, numbers and small
gaps). Phrases are indexed by the first three letters of their first word, so
each word of the text is compared with the few phrases that can start there,
and each comparison reads at most a fixed number of words: the time taken
grows in step with the length of the text. Nothing backtracks beyond the two
words a gap may skip.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files

import targa_unmask

from . import _rules
from ._rules import ASK, WARNING, Category, Gap, Number, Piece, Prefix, Rules, Word, slot
from ._token import Token, is_han

#: How many words before a phrase are searched for a negation (two for
#: Chinese, where each character is a word).
NEGATION_REACH = 4


def unmask_options() -> targa_unmask.Options:
    """The form rule words and text are compared in."""
    return targa_unmask.Options.thorough()


@dataclass
class Hit:
    role: int
    #: First token.
    first: int
    #: One past the last token.
    end: int
    strong: bool


def _key_of(piece: Piece) -> str:
    if isinstance(piece, (Word, Prefix)):
        return piece.text[:3]
    return "#"


def _key_of_token(token: Token) -> str:
    return "#" if token.number else token.text[:3]


def _fits(piece: Piece, token: Token) -> bool:
    if isinstance(piece, Word):
        return not token.number and token.text == piece.text
    if isinstance(piece, Prefix):
        return not token.number and token.text.startswith(piece.text)
    if isinstance(piece, Number):
        return token.number
    return True


def _match_at(
    pieces: tuple[Piece, ...], k: int, tokens: list[Token], at: int, start: int, negations: frozenset[str]
) -> int | None:
    """Where the phrase ``pieces[k:]`` ends if it matches at ``at``: the
    shortest match. A phrase stays inside one sentence, and a gap never skips
    a negation."""
    if k == len(pieces):
        return at
    piece = pieces[k]
    if isinstance(piece, Gap):
        # A phrase never ends with a gap, so pieces[k + 1:] is not empty.
        for skip in range(3):
            if at + skip > len(tokens):
                break
            if not all(not t.after_break and t.text not in negations for t in tokens[at : at + skip]):
                break
            found = _match_at(pieces, k + 1, tokens, at + skip, start, negations)
            if found is not None:
                return found
        return None
    if at >= len(tokens):
        return None
    token = tokens[at]
    if (at > start and token.after_break) or not _fits(piece, token):
        return None
    return _match_at(pieces, k + 1, tokens, at + 1, start, negations)


class Matcher:
    """The rules, indexed."""

    def __init__(self, rules: Rules) -> None:
        self.rules = rules
        self.index: dict[str, list[int]] = {}
        for i, phrase in enumerate(rules.phrases):
            if phrase.pieces:
                self.index.setdefault(_key_of(phrase.pieces[0]), []).append(i)
        self.negations = frozenset(rules.negations)

    def category(self, index: int) -> Category:
        return self.rules.categories[index]

    def _negated(self, tokens: list[Token], at: int) -> bool:
        """Is the word at ``at`` denied by a negation just before it, in the
        same sentence?"""
        i = at
        reach = 2 if any(is_han(c) for c in tokens[at].text) else NEGATION_REACH
        for _ in range(reach):
            if i == 0 or tokens[i].after_break:
                return False
            i -= 1
            if tokens[i].text in self.negations:
                return True
        return False

    def hits(self, tokens: list[Token]) -> list[Hit]:
        """Every phrase in ``tokens``. Hits of one category that overlap are
        merged into one; a merged hit is strong when any part is."""
        hits: list[Hit] = []
        last: list[int | None] = [None] * (len(self.rules.categories) + 2)
        for at in range(len(tokens)):
            candidates = self.index.get(_key_of_token(tokens[at]))
            if not candidates:
                continue
            negated: bool | None = None
            for i in candidates:
                phrase = self.rules.phrases[i]
                end = _match_at(phrase.pieces, 0, tokens, at, at, self.negations)
                if end is None:
                    continue
                # Asks and warnings hold whatever stands before them.
                if phrase.role >= 0:
                    if negated is None:
                        negated = self._negated(tokens, at)
                    if negated:
                        continue
                hit = Hit(phrase.role, at, end, phrase.strong)
                s = slot(phrase.role)
                j = last[s]
                if j is not None and hits[j].end > hit.first:
                    previous = hits[j]
                    previous.end = max(previous.end, hit.end)
                    previous.strong = previous.strong or hit.strong
                else:
                    last[s] = len(hits)
                    hits.append(hit)
        return hits


def bundled_files() -> list[tuple[str, str]]:
    folder = files("targa_profile").joinpath("data").joinpath("wording")
    names = sorted(entry.name for entry in folder.iterdir() if entry.name.endswith(".json"))
    return [(name, folder.joinpath(name).read_text(encoding="utf-8")) for name in names]


@lru_cache(maxsize=1)
def matcher() -> Matcher:
    """The bundled rules, read once."""
    options = unmask_options()
    rules = _rules.load(bundled_files(), lambda word: targa_unmask.unmask(word, options))
    return Matcher(rules)


__all__ = ["ASK", "WARNING", "Hit", "Matcher", "matcher", "unmask_options"]
