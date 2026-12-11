"""Replays tests/parity.json.gz: profiles scanned by the Rust crate
targa-profile 0.1.0 (the four corpora under several option sets, the README
examples, odd and long inputs, and seeded random mixtures), with the report
the Rust crate wrote as JSON. The Python report must be the same, key for
key, byte spans included."""

import json

import targa_profile as tp
from conftest import options, parity


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def test_same_reports_as_rust():
    cases = parity()
    assert len(cases) >= 3000
    mismatches = []
    for case in cases:
        profile = tp.Profile.from_dict(case["profile"])
        report = tp.scan_profile(profile, options(case["options"]))
        if compact(report.to_dict()) != compact(case["report"]):
            mismatches.append(case["id"])
    assert not mismatches, f"{len(mismatches)} of {len(cases)} differ: {mismatches[:20]}"


def test_reports_read_back():
    for case in parity()[:300]:
        profile = tp.Profile.from_dict(case["profile"])
        report = tp.ProfileReport.from_dict(case["report"], profile)
        assert report.to_dict() == case["report"]
