"""Avatars with QR codes, scanned by the Rust crate with its ``qr`` feature
(tests/parity_qr.json): the same report in Python with the ``qr`` extra."""

import json

import pytest

import targa_profile as tp
from conftest import HERE, options

pytestmark = pytest.mark.skipif(not tp.HAS_QR, reason="the qr extra is not installed")


def test_same_reports_as_rust():
    cases = json.loads((HERE / "parity_qr.json").read_text(encoding="utf-8"))
    assert len(cases) >= 20
    for case in cases:
        profile = tp.Profile.from_dict(case["profile"]).replace(avatar=bytes(case["avatar"]))
        report = tp.scan_profile(profile, options(case["options"]))
        assert report.to_dict() == case["report"], case["id"]


def test_qr_off():
    case = json.loads((HERE / "parity_qr.json").read_text(encoding="utf-8"))[0]
    profile = tp.Profile.from_dict(case["profile"]).replace(avatar=bytes(case["avatar"]))
    report = tp.scan_profile(profile, tp.ProfileOptions(qr=False))
    assert all(f.field != "avatar" for f in report.findings)
