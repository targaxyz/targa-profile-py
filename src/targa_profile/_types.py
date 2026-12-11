"""Profile, options, report and risk."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any, Mapping, Optional, Union

from targa_contacts import AllowList
import targa_wording
from targa_finding import Confidence, Finding
from targa_lookalike import Protected

try:  # The ``qr`` extra.
    import targa_qr as _qr
except ImportError:  # pragma: no cover - depends on the environment
    _qr = None  # type: ignore[assignment]

#: The wording categories of targa-wording, as they appear in a wording
#: finding's ``label`` and in its reason code ``wording_<category>``.
CATEGORIES: tuple[str, ...] = targa_wording.CATEGORIES

#: The fields a finding can be in, in the order findings are reported.
FIELDS: tuple[str, ...] = ("display_name", "username", "headline", "bio", "links", "avatar")

#: The longest display name read, in UTF-8 bytes; the rest is not checked.
MAX_DISPLAY_NAME = 512
#: The longest username read, in UTF-8 bytes.
MAX_USERNAME = 256
#: The longest headline read, in UTF-8 bytes.
MAX_HEADLINE = 1024
#: The longest bio read, in UTF-8 bytes.
MAX_BIO = 8192
#: The most of the links read, in UTF-8 bytes of the links joined by line breaks.
MAX_LINKS = 8192

#: True when the ``qr`` extra (targa-qr) is installed.
HAS_QR = _qr is not None


@dataclass(frozen=True)
class Luma:
    """A profile picture you have decoded: one grey byte per pixel, row by row."""

    width: int
    height: int
    #: ``width * height`` grey bytes.
    pixels: bytes


#: A profile picture: an image file as stored (PNG, JPEG, WebP or GIF), as
#: ``bytes``, or a decoded grey image as :class:`Luma`.
Avatar = Union[bytes, bytearray, memoryview, Luma]

_ALIASES = {
    "display_name": ("display_name", "name", "displayName", "full_name", "fullName"),
    "username": ("username", "handle", "screen_name", "screenName", "login", "user_name"),
    "headline": ("headline", "title", "tagline", "status"),
    "bio": ("bio", "about", "description", "summary", "about_me"),
    "links": ("links", "urls", "websites", "website_urls"),
}


@dataclass(frozen=True)
class Profile:
    """A user profile, from any platform. Every part is optional.

    Build it with keywords, or read it from JSON with :meth:`from_dict`.
    """

    #: The name shown to other people.
    display_name: Optional[str] = None
    #: The handle, with or without "@".
    username: Optional[str] = None
    #: A one-line title: job title, tagline, status.
    headline: Optional[str] = None
    #: The free text about the person.
    bio: Optional[str] = None
    #: Links the person lists, one per entry.
    links: tuple[str, ...] = ()
    #: The profile picture. Checked only with the ``qr`` extra.
    avatar: Optional[Avatar] = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if isinstance(self.links, str):
            raise TypeError("links must be a list of strings, not one string")
        object.__setattr__(self, "links", tuple(self.links))
        for name in ("display_name", "username", "headline", "bio"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise TypeError(f"{name} must be a string or None")
        if not all(isinstance(link, str) for link in self.links):
            raise TypeError("links must hold only strings")

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Profile:
        """Reads a profile from parsed JSON. Keys may use the names most apps
        use: ``name``, ``displayName``, ``handle``, ``screen_name``,
        ``title``, ``tagline``, ``about``, ``description``, ``summary``,
        ``urls``, ``websites``. Unknown keys are ignored, and ``None`` is the
        same as a missing key. The avatar is never read from JSON: pass it as
        ``Profile(..., avatar=...)`` or with :meth:`replace`. Raises
        ``TypeError`` when a value has the wrong type."""
        values: dict[str, Any] = {}
        for name, keys in _ALIASES.items():
            seen = [k for k in keys if k in data]
            if len(seen) > 1:
                raise ValueError(f"duplicate field `{name}`: {', '.join(seen)}")
            value = data[seen[0]] if seen else None
            if value is None:
                continue
            if name == "links":
                if not isinstance(value, (list, tuple)):
                    raise TypeError("links must be a list of strings")
                values[name] = tuple(value)
            else:
                if not isinstance(value, str):
                    raise TypeError(f"{name} must be a string")
                values[name] = value
        return cls(**values)

    def to_dict(self) -> dict[str, Any]:
        """The JSON shape of the Rust crate (without the avatar)."""
        return {
            "display_name": self.display_name,
            "username": self.username,
            "headline": self.headline,
            "bio": self.bio,
            "links": list(self.links),
        }

    def replace(self, **changes: Any) -> Profile:
        """A copy with some parts changed."""
        return replace(self, **changes)

    def field_text(self, name: str) -> Optional[str]:
        """The text a finding's span in field ``name`` refers to: the field
        itself, or for ``links`` the links joined by line breaks (``"\\n"``).
        ``None`` for an empty field, ``avatar`` and unknown names."""
        if name in ("display_name", "username", "headline", "bio"):
            text = getattr(self, name)
        elif name == "links" and self.links:
            text = "\n".join(self.links)
        else:
            text = None
        return text or None


def _default_qr() -> bool:
    return HAS_QR


@dataclass(frozen=True)
class ProfileOptions:
    """What to check and what to leave alone. Change one with keywords or
    :meth:`replace`."""

    #: The platform's own phones, emails, handles and domains, never
    #: reported: they apply to contacts, links and look-alikes.
    allow: AllowList = field(default_factory=AllowList)
    #: Names, usernames and domains to protect; look-alikes of them are
    #: reported. ``None`` (the default) turns the look-alike check off.
    protected: Optional[Protected] = None
    #: Report disguised text.
    disguise: bool = True
    #: Report contacts. Contacts still count for the confidence of wording
    #: findings when this is off.
    contacts: bool = True
    #: Report links; counted like contacts when off.
    links: bool = True
    #: Report scam wording.
    wording: bool = True
    #: Report payment details (findings with a ``payment_`` label); counted
    #: like contacts when off.
    payments: bool = True
    #: Scan the avatar for QR codes. On by default when the ``qr`` extra is
    #: installed; without it the avatar is not read.
    qr: bool = field(default_factory=_default_qr)
    #: Limits and time budget for the avatar scan (a ``targa_qr.Options``);
    #: ``None`` uses targa-qr's defaults.
    qr_options: Any = None
    #: Leave out findings below this confidence. ``LOW`` reports everything.
    #: The report's risk is worked out from the findings that are kept.
    min_confidence: Confidence = Confidence.LOW

    def __post_init__(self) -> None:
        if not isinstance(self.min_confidence, Confidence):
            object.__setattr__(self, "min_confidence", Confidence(self.min_confidence))
        if not isinstance(self.allow, AllowList):
            raise TypeError("allow must be a targa_contacts.AllowList")
        if self.protected is not None and not isinstance(self.protected, Protected):
            raise TypeError("protected must be a targa_lookalike.Protected or None")

    def replace(self, **changes: Any) -> ProfileOptions:
        """A copy with some options changed."""
        return replace(self, **changes)


class Risk(str, Enum):
    """How much a profile looks like spam, a scam or abuse, worked out from
    its findings by a fixed rule. A ranking aid for review queues, not a
    verdict. Ordered: NONE < LOW < MEDIUM < HIGH."""

    #: Nothing found.
    NONE = "none"
    #: Something found that ordinary profiles also have: a link, a phone
    #: number or a wallet in the bio, fancy letters, low wording.
    LOW = "low"
    #: Worth a look: scam wording at medium, a phone or messenger in the
    #: name, a look-alike, a QR code with a contact or link.
    MEDIUM = "medium"
    #: Honest profiles rarely look like this: scam wording at high (of two
    #: kinds, or strong), or wording together with a contact in the name, a
    #: QR code or a request for a recovery phrase, gift cards or bank details.
    HIGH = "high"

    def __str__(self) -> str:
        return self.value

    @property
    def rank(self) -> int:
        return _RISK_RANK[self.value]

    def __lt__(self, other: object) -> bool:  # type: ignore[override]
        if not isinstance(other, Risk):
            return NotImplemented
        return self.rank < other.rank

    def __le__(self, other: object) -> bool:  # type: ignore[override]
        if not isinstance(other, Risk):
            return NotImplemented
        return self.rank <= other.rank

    def __gt__(self, other: object) -> bool:  # type: ignore[override]
        if not isinstance(other, Risk):
            return NotImplemented
        return self.rank > other.rank

    def __ge__(self, other: object) -> bool:  # type: ignore[override]
        if not isinstance(other, Risk):
            return NotImplemented
        return self.rank >= other.rank


_RISK_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}


def counts(finding: Finding) -> bool:
    """A wording finding that counts: at medium or more, so not quoted and not
    in a warning (targa-wording holds those at low)."""
    from targa_finding import Confidence, Kind

    return finding.kind is Kind.WORDING and finding.confidence >= Confidence.MEDIUM


@dataclass(frozen=True)
class ProfileReport:
    """What :func:`scan_profile` found."""

    #: Every finding, by field in the order of :data:`FIELDS`, then by
    #: position. Each has ``field`` set; its ``span`` is relative to that
    #: field's text (:meth:`Profile.field_text`). Findings in the avatar have
    #: no span.
    findings: tuple[Finding, ...] = ()
    #: The overall level, from the findings above.
    risk: Risk = Risk.NONE
    #: Why the avatar could not be scanned, when it could not: not an image,
    #: over a limit. ``None`` when it was scanned or not given.
    avatar_error: Optional[str] = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "findings", tuple(self.findings))

    def max_confidence(self) -> Optional[Confidence]:
        """The highest confidence among the findings, ``None`` when there are none."""
        return max((f.confidence for f in self.findings), default=None)

    def by_field(self) -> dict[str, list[Finding]]:
        """The findings grouped by field, fields in alphabetical order."""
        out: dict[str, list[Finding]] = {}
        for finding in self.findings:
            out.setdefault(finding.field or "", []).append(finding)
        return {k: out[k] for k in sorted(out)}

    def categories(self) -> list[str]:
        """The wording categories found at medium or high, each once, in the
        order of :data:`CATEGORIES`. Low wording (a few words, or wording that
        is quoted or warned against) does not count."""
        return [c for c in CATEGORIES if any(counts(f) and f.label == c for f in self.findings)]

    def to_dict(self) -> dict[str, Any]:
        """The JSON shape of the Rust crate's report: spans in UTF-8 bytes of
        the field's text."""
        out: dict[str, Any] = {"findings": [f.to_dict() for f in self.findings], "risk": self.risk.value}
        if self.avatar_error is not None:
            out["avatar_error"] = self.avatar_error
        return out

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], profile: Profile) -> ProfileReport:
        """Reads what :meth:`to_dict` (or the Rust crate) wrote. Spans hold
        byte offsets of a field's text, so the ``profile`` the report is about
        is needed to read them."""
        findings = []
        for item in data.get("findings") or ():
            name = item.get("field")
            text = profile.field_text(name) if isinstance(name, str) else None
            findings.append(Finding.from_dict(item, text))
        return cls(tuple(findings), Risk(data.get("risk", "none")), data.get("avatar_error"))
