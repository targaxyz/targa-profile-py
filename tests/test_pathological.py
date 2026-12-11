"""Inputs built to make a careless scanner slow or make it fail (the Rust
crate's tests/pathological.rs). Every field is cut to its limit before it is
read and every check is linear in what it reads."""

import time

import pytest

import targa_profile as tp
from targa_profile import MAX_BIO, Profile, ProfileOptions, Protected, scan_profile

#: Pure Python is slower than Rust (3 s there); this leaves room for a slow
#: CI machine.
LIMIT = 15.0

PIECES = [
    "a", "a ", "1", "1 ", "50 000 ", "guaranteed ", "guaranteed profit ", "guaranteed ~ ",
    "earn 1 ", "earn 1 per ", "invest 1 get ", "no ", '"', "'", "«", "“", "'a", "@", "@a ",
    "t.me/a ", "wa.me/1", "https://", "a.co ", "a@example.com ", "+1 ", "f r e e ", "fr​ee ",
    "ｆｒｅｅ ", "𝐟𝐫𝐞𝐞 ", "р", "́", "\U000e0066", "😀", "日赚", "日赚1", "转1返", "稳赚不赔",
    "гарантированный доход ", "R$", ".", "\n",
    # Python only: lone surrogates, which a Python str can hold.
    "\ud800", "a\udfff ",
]

OPTIONS = ProfileOptions(protected=Protected(["binance", "binance.com", "Example Support"]))


def fill(piece, size):
    return piece * (size // len(piece.encode("utf-8", "surrogatepass")) + 1)


@pytest.mark.parametrize("piece", PIECES)
def test_pathological_profiles_are_fast(piece):
    big = fill(piece, MAX_BIO * 2)
    profile = Profile(display_name=big, username=big, headline=big, bio=big, links=[big] * 64)
    start = time.perf_counter()
    report = scan_profile(profile, OPTIONS)
    took = time.perf_counter() - start
    assert took < LIMIT, f"{piece!r} took {took:.2f}s"
    for finding in report.findings:
        text = profile.field_text(finding.field)
        if finding.span is not None and text is not None:
            assert finding.span.slice(text) is not None


def test_huge_fields_cost_the_same_as_their_limit():
    big = "guaranteed profit " * 200_000  # 3.6 MB
    start = time.perf_counter()
    scan_profile(Profile(bio=big, links=[big] * 1000))
    assert time.perf_counter() - start < LIMIT


def test_mixed_garbage_never_fails():
    parts = []
    for i in range(5_000):
        parts.append(PIECES[i % len(PIECES)])
        if i % 7 == 0:
            parts.append(" ")
    text = "".join(parts)
    for cut in range(0, len(text), 997):
        part = text[cut:]
        scan_profile(Profile(display_name=part, bio=part, links=[part]))


def test_empty_and_blank():
    assert scan_profile(Profile()).risk is tp.Risk.NONE
    report = scan_profile(Profile(display_name="", username="  ", headline="\n", bio="　", links=["", " "]))
    assert report.findings == () and report.risk is tp.Risk.NONE


def test_cut_keeps_characters_whole():
    from targa_profile._scan import _cut

    assert _cut("héllo", 2) == "h"
    assert _cut("héllo", 3) == "hé"
    assert _cut("abc", 10) == "abc"
    assert _cut("😀😀", 7) == "😀"
    assert _cut("a\ud800b", 4) == "a\ud800"
