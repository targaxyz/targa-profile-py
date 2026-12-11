"""The checks, field by field, and the profile-wide rules for confidence and risk."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Optional

import targa_contacts
import targa_links
import targa_unmask
from targa_finding import Confidence, Finding, Kind, Span

from . import _types
from ._rules import ASK, WARNING
from ._token import is_alphanumeric, is_whitespace, tokens, trim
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
from ._wording import matcher, unmask_options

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
class _Phrase:
    """A wording phrase found in a field, before the profile-wide rules
    decide its confidence."""

    field: str
    category: int
    span: Span
    value: str
    strong: bool
    #: Why the phrase is mentioned rather than used: ``quoted`` or
    #: ``warning_context``.
    held: Optional[str]


@dataclass
class _Found:
    findings: list[Finding] = field(default_factory=list)
    phrases: list[_Phrase] = field(default_factory=list)
    #: An off-platform ask phrase was seen.
    asked: bool = False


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
        found.extend(contacts)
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

    if options.wording and f.name in ("display_name", "headline", "bio"):
        m = matcher()
        words = tokens(unmasked.text)
        hits = m.hits(words)
        warned = any(h.role == WARNING for h in hits)
        quotes = _quoted(unmasked.text)
        for hit in hits:
            start, end = words[hit.first].start, words[hit.end - 1].end
            if hit.role == ASK:
                out.asked = True
            elif hit.role == WARNING:
                pass
            else:
                if any(q0 <= start and end <= q1 for q0, q1 in quotes):
                    held: Optional[str] = "quoted"
                elif warned:
                    held = "warning_context"
                else:
                    held = None
                out.phrases.append(
                    _Phrase(
                        f.name,
                        hit.role,
                        unmasked.original_span(start, end),
                        unmasked.text[start:end],
                        hit.strong,
                        held,
                    )
                )


_SYMMETRIC = frozenset("\"'’")
_OPENERS = {
    "“": "”",
    "„": "“",
    "\xab": "\xbb",
    "「": "」",
    "『": "』",
    "‘": "’",
}


def _quoted(text: str) -> list[tuple[int, int]]:
    """The ranges of ``text`` (code points) that stand between quotation
    marks: “…”, «…», „…“, 「…」, 『…』, ‘…’, and "…" or '…' when the mark opens
    and closes a stretch of words (not an apostrophe inside a word). At most
    300 UTF-8 bytes each; an unclosed quote quotes nothing."""
    max_bytes = 300
    out: list[tuple[int, int]] = []
    open_at: Optional[tuple[int, int, str]] = None  # (code point, byte, closing mark)
    prev: Optional[str] = None
    byte = 0
    n = len(text)
    for at in range(n):
        c = text[at]
        nxt = text[at + 1] if at + 1 < n else None
        if open_at is not None:
            frm, frm_byte, close = open_at
            symmetric_close = (
                c in _SYMMETRIC
                and not (prev is not None and is_whitespace(prev))
                and not (nxt is not None and is_alphanumeric(nxt))
            )
            if c == close and (c not in _SYMMETRIC or symmetric_close):
                out.append((frm, at))
                open_at = None
            elif byte - frm_byte > max_bytes:
                open_at = None
        width = len(c.encode("utf-8", "surrogatepass"))
        if open_at is None:
            close_mark = _OPENERS.get(c)
            if (
                close_mark is None
                and c in "\"'"
                and not (prev is not None and is_alphanumeric(prev))
                and (nxt is not None and not is_whitespace(nxt))
            ):
                close_mark = c
            if close_mark is not None:
                # The quote starts after the mark.
                open_at = (at + 1, byte + width, close_mark)
        prev = c
        byte += width
    return out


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


def _off_platform(finding: Finding) -> bool:
    """Does this finding show a way to talk elsewhere?"""
    if finding.kind is Kind.CONTACT:
        return finding.label != PLAIN_HANDLE
    return finding.kind in (Kind.LINK, Kind.QR_CODE)


def _messenger(finding: Finding) -> bool:
    """Does this finding show a messenger, phone or email (not merely a web
    page)? Romance wording counts only with one of these or an ask phrase."""
    if finding.kind is Kind.CONTACT:
        return finding.label != PLAIN_HANDLE
    if finding.kind is Kind.LINK:
        return finding.label != "web"
    return False


def _wording(found: _Found) -> None:
    """Turns the wording phrases into findings with the profile-wide rule."""
    m = matcher()
    asked = found.asked or any(_messenger(f) for f in found.findings)
    found.phrases = [p for p in found.phrases if asked or not m.category(p.category).needs_ask]
    tally: dict[int, int] = {}
    for p in found.phrases:
        if p.held is None:
            tally[p.category] = tally.get(p.category, 0) + 1
    several = len(tally) >= 2
    elsewhere = any(_off_platform(f) for f in found.findings)
    phrases, found.phrases = found.phrases, []
    for phrase in phrases:
        category = m.category(phrase.category)
        finding = (
            Finding(Kind.WORDING, category.name, phrase.value)
            .at(phrase.span)
            .in_field(phrase.field)
            .with_confidence(Confidence.LOW)
            .because(f"wording_{category.name}", category.detail)
        )
        if phrase.held == "quoted":
            finding = _add_reason(
                finding, "quoted", "The phrase stands in quotation marks: it is quoted, not used."
            )
        elif phrase.held is not None:
            finding = _add_reason(
                finding,
                "warning_context",
                "The text warns against scams, so the phrase is likely quoted, not used.",
            )
        else:
            if phrase.strong:
                finding = _add_reason(
                    finding.with_confidence(Confidence.HIGH),
                    "strong_phrase",
                    "Honest profiles almost never use this phrase.",
                )
            if several:
                finding = _add_reason(
                    finding.with_confidence(Confidence.HIGH),
                    "several_categories",
                    "The profile uses the wording of more than one kind of scam.",
                )
            if elsewhere:
                finding = _add_reason(
                    finding.with_confidence(max(finding.confidence, Confidence.MEDIUM)),
                    "off_platform_contact",
                    "The profile also gives a way to reach the person elsewhere.",
                )
            if tally.get(phrase.category, 0) >= 2:
                finding = _add_reason(
                    finding.with_confidence(max(finding.confidence, Confidence.MEDIUM)),
                    "repeated_wording",
                    "The profile uses more than one phrase of this kind.",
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
    wording = wording_at(Confidence.LOW)
    if wording_at(Confidence.HIGH) or lookalike_at(Confidence.HIGH) or (name_contact and wording) or (from_qr and wording):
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
    _wording(found)

    findings = [
        f
        for f in found.findings
        if f.confidence >= options.min_confidence
        and (
            options.contacts if f.kind is Kind.CONTACT else options.links if f.kind is Kind.LINK else True
        )
    ]
    findings.sort(key=_order)
    return ProfileReport(tuple(findings), _risk(findings), avatar_error)
