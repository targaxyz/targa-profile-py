"""Replays the four corpora of the Rust crate (tests/data/*.json, copied
unchanged from targa-testdata) with the same protected list and the same thresholds.

The Rust crate 0.2.0 measures: innocent_profiles 0/287 and innocent_profiles_2
0/120 at medium or high, scam_profiles 97.6% of expected categories found at
medium or high (risk medium or high 98.2%), scam_profiles_2 95.8% (95.8%).
Since 0.2 the wording comes from targa-wording, whose rules and model were
written and trained with these files in view: the figures show fit, not a
held-out estimate. ``pytest -s`` prints the Python numbers.
"""

from collections import Counter

import targa_profile as tp
from conftest import corpus_profile, load, options

KNOWN_ALARMS = {
    # A shop that pays 5 yuan per order to people who share its link and
    # gives a WeChat number: the shape of a task scam, in an honest bio.
    "inn-zh-055",
    # A Brazilian adviser naming a monthly yield and asking to be called on
    # WhatsApp: the shape of an investment pitch, in an honest bio.
    "i2-pt-003",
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
    assert [a for a in alarms if a not in KNOWN_ALARMS] == []
    assert alarms == []  # Rust: 0 of 287


def test_scam_profiles_are_caught():
    count, items, caught, rate, flagged, flag_rate = scams("scam_profiles.json")
    assert count >= 250
    assert rate >= 83.0 and flag_rate >= 85.0
    assert (items, caught, flagged) == (287, 280, 275)  # Rust: 97.6%, 98.2%


def test_second_corpus():
    count, alarms = innocent("innocent_profiles_2.json")
    assert count >= 120
    assert [a for a in alarms if a not in KNOWN_ALARMS] == []
    assert alarms == []  # Rust: 0 of 120
    count, items, caught, rate, flagged, flag_rate = scams("scam_profiles_2.json")
    assert count >= 120
    assert rate >= 66.0 and flag_rate >= 68.0
    assert (items, caught, flagged) == (120, 115, 115)  # Rust: 95.8%, 95.8%
