"""Check a user profile for the marks of spam, scams and abuse.

Give it a profile from any platform (a chat app, a dating app, a job board, a
marketplace): display name, username, headline, bio, links and, with the
``qr`` extra, the avatar. :func:`scan_profile` returns every finding, each
with the field it is in and its place in that field, and a :class:`Risk`
level to rank profiles by.

A port of the Rust crate targa-profile: the same rule files, the same
confidence and risk rules, the same JSON.
"""

from __future__ import annotations

import targa_wording as _targa_wording
from targa_contacts import AllowList
from targa_finding import Confidence, Finding, Kind, Reason, Span
from targa_lookalike import Protected

from ._scan import scan_profile
from ._types import (
    CATEGORIES,
    FIELDS,
    HAS_QR,
    MAX_BIO,
    MAX_DISPLAY_NAME,
    MAX_HEADLINE,
    MAX_LINKS,
    MAX_USERNAME,
    Avatar,
    Luma,
    Profile,
    ProfileOptions,
    ProfileReport,
    Risk,
)

__all__ = [
    "AllowList",
    "Avatar",
    "CATEGORIES",
    "Confidence",
    "FIELDS",
    "Finding",
    "HAS_QR",
    "Kind",
    "Luma",
    "MAX_BIO",
    "MAX_DISPLAY_NAME",
    "MAX_HEADLINE",
    "MAX_LINKS",
    "MAX_USERNAME",
    "Profile",
    "ProfileOptions",
    "ProfileReport",
    "Protected",
    "Reason",
    "Risk",
    "Span",
    "UNICODE_VERSION",
    "scan_profile",
]

__version__ = "0.2.0"

#: The version of the Unicode data targa-wording splits words with.
UNICODE_VERSION = _targa_wording.UNICODE_VERSION
