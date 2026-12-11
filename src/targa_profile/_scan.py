"""The checks, field by field, and the profile-wide rules for confidence and risk."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Optional

import targa_contacts
import targa_links
import targa_payments
import targa_unmask
import targa_wording
from targa_finding import Confidence, Finding, Kind, Span

from . import _types
from ._types import (
    CATEGORIES,
    FIELDS,
    MAX_BIO,
    MAX_DISPLAY_NAME,
    MAX_HEADLINE,
    MAX_LINKS,
    MAX_USERNAME,
    Luma,
    Profile,
    ProfileOptions,
    ProfileReport,
    Risk,
    counts,
)

#: Rust's ``char::is_whitespace`` (the White_Space property), for ``trim``.
_WHITE_SPACE = frozenset(
    "\t\n\x0b\x0c\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006"
    "\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"
)


def trim(s: str) -> str:
    """As Rust's ``str::trim``."""
    a, b = 0, len(s)
    while a < b and s[a] in _WHITE_SPACE:
        a += 1
    while b > a and s[b - 1] in _WHITE_SPACE:
        b -= 1
    return s[a:b]


def unmask_options() -> targa_unmask.Options:
    """The form contacts and links are looked for in a second time."""
    return targa_unmask.Options.thorough()

#: Labels of contact findings that name no app: they do not on their own show
#: a way to talk elsewhere.
PLAIN_HANDLE = "handle"

_KIND_ORDER = {kind: i for i, kind in enumerate(Kind)}
_SURROGATE = re.compile("[\ud800-\udfff]")


@dataclass
class _Field:
    name: str
    text: str


def _cut(text: str, max_bytes: int) -> str:
    """The longest prefix of ``text`` of at most ``max_bytes`` UTF-8 bytes that
    ends on a character boundary."""
    head = text[:max_bytes]  # at least one byte per character
    data = head.encode("utf-8", "surrogatepass")
    if len(data) <= max_bytes:
        return head
    end = max_bytes
    while end > 0 and 0x80 <= data[end] <= 0xBF:
        end -= 1
    return data[:end].decode("utf-8", "surrogatepass")


def _clean(text: str) -> str:
    """Lone surrogates (which Rust strings cannot hold) read as U+FFFD, one for
    one, so offsets do not move."""
    return _SURROGATE.sub("�", text) if _SURROGATE.search(text) else text


@dataclass
class _Found:
    findings: list[Finding] = field(default_factory=list)


def payment(finding: Finding) -> bool:
    """Is this a finding of targa-payments?"""
    return finding.kind is Kind.CONTACT and finding.label.startswith("payment_")


def _payment_request(finding: Finding) -> bool:
    """Payment details that pay a scammer when the wording asks for them: a
    recovery phrase, gift-card codes, bank or card details. They raise the
    risk only together with scam wording: alone they are as common in honest
    profiles (an IBAN for invoices, a warning that quotes a phrase)."""
    return (
        finding.label in ("payment_seed_phrase", "payment_gift_card", "payment_bank_account")
        and finding.confidence >= Confidence.MEDIUM
    )


def _add_reason(finding: Finding, code: str, detail: str) -> Finding:
    return finding if finding.has_reason(code) else finding.because(code, detail)


def _raise(confidence: Confidence) -> Confidence:
    return Confidence.MEDIUM if confidence is Confidence.LOW else Confidence.HIGH


def _span_key(f: Finding) -> tuple:
    return (0, 0, 0) if f.span is None else (1, f.span.start, f.span.end)


def _both_ways(
    text: str, unmasked: targa_unmask.Unmasked, find: Callable[[str], list[Finding]]
) -> list[Finding]:
    """Runs ``find`` on the text and on its unmasked form. A finding seen only
    in the unmasked form is placed back on the original text and gets the
    reason ``found_after_unmasking``; one seen in both is reported once, from
    the original, with the reasons of both."""
    found = find(text)
    if unmasked.text == text:
        return found
    original = len(found)
    for extra in find(unmasked.text):
        if extra.span is None:
            continue
        span = unmasked.original_span(extra.span.start, extra.span.end)
        if span.is_empty:
            continue
        same = next(
            (
                i
                for i in range(original)
                if found[i].kind == extra.kind
                and found[i].span is not None
                and found[i].span.byte_start < span.byte_end
                and span.byte_start < found[i].span.byte_end
            ),
            None,
        )
        if same is not None:
            kept = found[same]
            for reason in extra.reasons:
                if not kept.has_reason(reason.code):
                    kept = kept.because(reason.code, reason.detail)
            found[same] = kept
        else:
            found.append(
                _add_reason(
                    extra.at(span),
                    "found_after_unmasking",
                    "Found once the disguised text around it was read as plain text.",
                )
            )
    found.sort(key=_span_key)
    return found


def _contact_options(options: ProfileOptions) -> targa_contacts.Options:
    return targa_contacts.Options(allow=options.allow)


def _link_options(options: ProfileOptions) -> targa_links.FindOptions:
    found = targa_links.FindOptions()
    for domain in options.allow.domains:
        found = found.allow(domain)
    return found


def _allowed_handle(options: ProfileOptions, handle: str) -> bool:
    """Is this handle on the allow list (case and "@" aside)?"""
    handle = handle.lstrip("@").encode("utf-8", "surrogatepass")
    return any(a.lstrip("@").encode("utf-8", "surrogatepass").lower() == handle.lower() for a in options.allow.handles)


def _allowed_app_link(finding: Finding, options: ProfileOptions) -> bool:
    """Is this a messenger link to a handle on the allow list?"""
    if finding.label == "web":
        return False
    handle = targa_links.app_link(finding.value).handle_or_code
    return handle is not None and _allowed_handle(options, handle)


def _scan_field(f: _Field, options: ProfileOptions, out: _Found) -> None:
    """The contacts, links, disguises and wording of one text field."""
    text = f.text
    if not trim(text):
        return
    unmasked = targa_unmask.unmask_mapped(text, unmask_options())
    found: list[Finding] = []

    if f.name != "links":
        if options.disguise:
            found.extend(targa_unmask.findings_with(text, unmask_options()))
        contact_options = _contact_options(options)
        contacts = _both_ways(text, unmasked, lambda t: targa_contacts.find_with(t, contact_options))
        if f.name == "username":
            # A username is a handle by nature.
            contacts = [c for c in contacts if c.label != PLAIN_HANDLE]
        if options.payments:
            # A payment detail says more than the contact it may also be (the
            # email of a PayPal account, the phone of a Zelle one).
            payments = targa_payments.find(text)
            contacts = [
                c
                for c in contacts
                if not any(
                    c.span is not None
                    and p.span is not None
                    and c.span.byte_start < p.span.byte_end
                    and p.span.byte_start < c.span.byte_end
                    for p in payments
                )
            ]
            found.extend(payments)
        found.extend(contacts)
    elif options.payments:
        found.extend(targa_payments.find(text))
    link_options = _link_options(options)
    links = _both_ways(text, unmasked, lambda t: targa_links.findings_with(t, link_options))
    found.extend(x for x in links if not _allowed_app_link(x, options))

    in_name = f.name in ("display_name", "username")
    for finding in found:
        finding = finding.in_field(f.name)
        if finding.kind is Kind.CONTACT and in_name:
            if finding.label == PLAIN_HANDLE:
                confidence = max(finding.confidence, Confidence.MEDIUM)
            elif f.name == "username" and finding.label == "phone":
                confidence = _raise(finding.confidence)
            else:
                confidence = Confidence.HIGH
            finding = _add_reason(
                finding.with_confidence(confidence),
                "contact_in_name",
                "A way to reach the person elsewhere is written in the name.",
            )
        elif finding.kind is Kind.LINK and f.name == "display_name":
            finding = _add_reason(
                finding.with_confidence(_raise(finding.confidence)),
                "contact_in_name",
                "A link is written in the name.",
            )
        out.findings.append(finding)



def _lookalikes(fields: list[_Field], options: ProfileOptions, found: _Found) -> None:
    """Look-alikes of the protected list: the display name, the username, the
    handles and the hosts of links and emails found."""
    protected = options.protected
    if protected is None:
        return
    new: list[Finding] = []
    for f in fields:
        text = trim(f.text)
        if not text:
            continue
        whole = Span.of(f.text, 0, len(f.text))
        hit: Optional[Finding] = None
        if f.name == "display_name":
            hit = protected.check_name(text)
        elif f.name == "username" and not _allowed_handle(options, text):
            hit = protected.check_username(text)
        if hit is not None:
            new.append(hit.at(whole).in_field(f.name))
    for finding in found.findings:
        hit = None
        if finding.kind is Kind.LINK:
            hit = protected.check_domain(finding.value)
        elif finding.kind is Kind.CONTACT:
            if finding.label == "email":
                if "@" in finding.value:
                    hit = protected.check_domain(finding.value.rsplit("@", 1)[1])
            elif finding.label == "phone":
                hit = None
            elif finding.label.startswith("payment_"):
                # A wallet or a card is not a name.
                hit = None
            elif finding.value and not _allowed_handle(options, finding.value):
                hit = protected.check_username(finding.value)
        if hit is not None:
            new.append(hit.at(finding.span).in_field(finding.field))
    # One finding per place and protected entry.
    new.sort(
        key=lambda f: (
            (0, "") if f.field is None else (1, f.field),
            (0, 0) if f.span is None else (1, f.span.start),
            f.value,
        )
    )
    deduped: list[Finding] = []
    for f in new:
        if deduped and deduped[-1].field == f.field and deduped[-1].span == f.span and deduped[-1].value == f.value:
            continue
        deduped.append(f)
    found.findings.extend(deduped)


def _avatar(profile: Profile, options: ProfileOptions, found: _Found) -> Optional[str]:
    """Contacts and links carried by a QR code in the avatar."""
    if not _types.HAS_QR or profile.avatar is None or not options.qr:
        return None
    qr = _types._qr
    assert qr is not None
    qr_options = options.qr_options if options.qr_options is not None else qr.Options()
    try:
        if isinstance(profile.avatar, Luma):
            a = profile.avatar
            report = qr.scan_luma(a.width, a.height, a.pixels, qr_options)
        else:
            report = qr.scan_with(bytes(profile.avatar), qr_options)
    except qr.Error as error:
        return str(error)
    contact_options = _contact_options(options)
    link_options = _link_options(options)
    for code, finding in zip(report.codes, report.findings):
        found.findings.append(finding.in_field("avatar"))
        payload = code.text
        carried = targa_contacts.find_with(payload, contact_options) + targa_links.findings_with(payload, link_options)
        for c in carried:
            found.findings.append(
                _add_reason(
                    c.at(None).in_field("avatar"), "in_qr_code", "Found in a QR code in the profile picture."
                )
            )
    return None


def _wording(fields: list[_Field], options: ProfileOptions, found: _Found) -> None:
    """The wording of the name, headline and bio, read together by
    targa-wording, then raised by what else the profile shows."""
    if not options.wording:
        return
    parts = [(f.name, f.text) for f in fields if f.name in ("display_name", "headline", "bio")]
    if not parts:
        return
    new = targa_wording.find_fields(parts)
    # Wording of two kinds, each at medium or more on its own: the profile is
    # built around a scam.
    several = sum(1 for f in new if counts(f)) >= 2
    for finding in new:
        if several and counts(finding):
            finding = _add_reason(
                finding.with_confidence(Confidence.HIGH),
                "several_categories",
                "The profile uses the wording of more than one kind of scam.",
            )
        found.findings.append(finding)


def _risk(findings: list[Finding]) -> Risk:
    """The overall level, by the rule in the README."""

    def wording_at(level: Confidence) -> bool:
        return any(counts(f) and f.confidence >= level for f in findings)

    def lookalike_at(level: Confidence) -> bool:
        return any(f.kind is Kind.LOOKALIKE and f.confidence >= level for f in findings)

    name_contact = any(f.has_reason("contact_in_name") and f.confidence is Confidence.HIGH for f in findings)
    from_qr = any(f.has_reason("in_qr_code") for f in findings)
    pay_request = any(_payment_request(f) for f in findings)
    wording = wording_at(Confidence.MEDIUM)
    if (
        wording_at(Confidence.HIGH)
        or lookalike_at(Confidence.HIGH)
        or (name_contact and wording)
        or (from_qr and wording)
        or (pay_request and wording)
    ):
        return Risk.HIGH
    if wording_at(Confidence.MEDIUM) or lookalike_at(Confidence.MEDIUM) or name_contact or from_qr:
        return Risk.MEDIUM
    if not findings:
        return Risk.NONE
    return Risk.LOW


def _order(f: Finding) -> tuple:
    field_index = FIELDS.index(f.field) if f.field in FIELDS else len(FIELDS)
    at = (float("inf"), float("inf")) if f.span is None else (f.span.start, f.span.end)
    category = CATEGORIES.index(f.label) if f.label in CATEGORIES else 0
    return (field_index, at, _KIND_ORDER[f.kind], category)


def scan_profile(profile: Profile, options: Optional[ProfileOptions] = None) -> ProfileReport:
    """Checks a profile: every finding, each with its field and its place in
    that field, and the overall :class:`Risk`.

    Each field is cut to its limit (:data:`MAX_BIO` and the others) before it
    is read, so the time taken is bounded whatever the input; the avatar scan
    has its own time budget. Raises only ``TypeError`` for arguments of the
    wrong type.
    """
    if not isinstance(profile, Profile):
        raise TypeError("profile must be a targa_profile.Profile")
    if options is None:
        options = ProfileOptions()
    elif not isinstance(options, ProfileOptions):
        raise TypeError("options must be a targa_profile.ProfileOptions")

    # The links joined by line breaks, read no further than the limit.
    joined: list[str] = []
    size = 0
    for i, link in enumerate(profile.links):
        if size > MAX_LINKS:
            break
        piece = _cut(link, MAX_LINKS + 1)
        if i > 0:
            joined.append("\n")
            size += 1
        joined.append(piece)
        size += len(piece.encode("utf-8", "surrogatepass"))
    text_fields = (
        ("display_name", profile.display_name, MAX_DISPLAY_NAME),
        ("username", profile.username, MAX_USERNAME),
        ("headline", profile.headline, MAX_HEADLINE),
        ("bio", profile.bio, MAX_BIO),
        ("links", "".join(joined), MAX_LINKS),
    )
    fields = [_Field(name, _clean(_cut(text, limit))) for name, text, limit in text_fields if text is not None]

    found = _Found()
    for f in fields:
        _scan_field(f, options, found)
    avatar_error = _avatar(profile, options, found)
    _lookalikes(fields, options, found)
    _wording(fields, options, found)

    findings = [
        f
        for f in found.findings
        if f.confidence >= options.min_confidence
        and (
            (options.payments if payment(f) else options.contacts)
            if f.kind is Kind.CONTACT
            else options.links
            if f.kind is Kind.LINK
            else True
        )
    ]
    findings.sort(key=_order)
    return ProfileReport(tuple(findings), _risk(findings), avatar_error)
