"""Replays the four corpora of the Rust crate (tests/data/*.json, copied
unchanged from targa-testdata) with the same protected list and the same thresholds.

The Rust crate measures: innocent_profiles 0/287 at medium or high,
innocent_profiles_2 1/120 (the known i2-zh-012), scam_profiles 95.1% of
expected categories found, scam_profiles_2 (held out) 51.7%. ``pytest -s`` prints the
Python numbers.
"""

from collections import Counter

import targa_profile as tp
from conftest import corpus_profile, load, options

KNOWN_ALARMS = {
    # A marketer who says she does not inflate followers ("不刷粉"), then
    # names the practice again in her bio without a negation, and links her
    # site: the phrase plus a link make it medium.
    "i2-zh-012",
}


def innocent(name):
    entries = load(name)
    opts = options("protected")
    risks = Counter()
    alarms = []
    for entry in entries:
        report = tp.scan_profile(corpus_profile(entry), opts)
        risks[report.risk] += 1
        if report.risk >= tp.Risk.MEDIUM:
            alarms.append(entry["id"])
    print(f"{name}: {len(entries)} profiles, " + ", ".join(f"{r.value} {risks[r]}" for r in tp.Risk))
    return len(entries), alarms


def scams(name):
    entries = load(name)
    opts = options("protected")
    items = caught = flagged = 0
    for entry in entries:
        report = tp.scan_profile(corpus_profile(entry), opts)
        found = report.categories()
        flagged += report.risk >= tp.Risk.MEDIUM
        for expected in entry["expect"]:
            items += 1
            caught += expected in found
    rate = 100 * caught / items
    flag_rate = 100 * flagged / len(entries)
    print(f"{name}: {len(entries)} profiles, {items} expected, found {caught} ({rate:.1f}%), "
          f"risk medium or high {flagged} ({flag_rate:.1f}%)")
    return len(entries), items, caught, rate, flagged, flag_rate


def test_innocent_profiles_stay_low():
    count, alarms = innocent("innocent_profiles.json")
    assert count >= 250
    assert alarms == []  # Rust: 0 of 287


def test_scam_profiles_are_caught():
    count, items, caught, rate, flagged, flag_rate = scams("scam_profiles.json")
    assert count >= 250
    assert rate >= 95.0 and flag_rate >= 93.0
    assert (items, caught, flagged) == (287, 273, 262)  # Rust: 95.1%, 93.6%


def test_second_corpus():
    count, alarms = innocent("innocent_profiles_2.json")
    assert count >= 120
    assert [a for a in alarms if a not in KNOWN_ALARMS] == []
    assert alarms == ["i2-zh-012"]  # Rust: 1 of 120
    count, items, caught, rate, flagged, flag_rate = scams("scam_profiles_2.json")
    assert count >= 120
    assert rate >= 50.0 and flag_rate >= 36.0
    assert (items, caught, flagged) == (120, 62, 45)  # Rust: 51.7%, 37.5%
