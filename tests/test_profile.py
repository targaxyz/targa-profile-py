"""What each check reports, field by field (the Rust crate's tests/profile.rs
and doc examples, in Python)."""

import pytest

import targa_profile as tp
from targa_profile import (
    CATEGORIES,
    FIELDS,
    AllowList,
    Confidence,
    Kind,
    Profile,
    ProfileOptions,
    Protected,
    Risk,
    scan_profile,
)


def report(profile):
    return scan_profile(profile, ProfileOptions())


def test_readme_example():
    profile = Profile(
        display_name="Mike | WhatsApp +1 912 555 0187",
        headline="Forex account manager",
        bio="GUARANTEED 30% weekly profit. DM me to earn!",
    )
    found = scan_profile(profile)
    assert found.risk is Risk.HIGH
    assert found.categories() == ["investment"]
    phone = found.findings[0]
    assert (phone.field, phone.label) == ("display_name", "whatsapp")
    assert phone.has_reason("contact_in_name")

    honest = Profile(
        display_name="Rachel Kim",
        headline="Technical Recruiter at Example Corp",
        bio="Hiring remote engineers. Satisfaction guaranteed, no profit motive here.",
    )
    assert scan_profile(honest).risk is Risk.NONE


def test_span_in_field():
    profile = Profile(
        display_name="Anna",
        bio="Earn $300/day from home, just like videos and get paid! Write to t.me/anna_jobs_demo",
    )
    found = scan_profile(profile)
    job = next(f for f in found.findings if f.kind is Kind.WORDING)
    assert (job.label, job.field) == ("job", "bio")
    assert job.span.slice(profile.bio).startswith("Earn $300/day from home")
    assert found.risk >= Risk.MEDIUM


def test_every_finding_has_a_field_and_a_span_in_it():
    profile = Profile(
        display_name="Ｍｉｋｅ 📈 tg @mike_fx_demo",
        username="mike_fx_demo_9125550187",
        headline="Forex signals | VIP",
        bio="G u a r a n t e e d profit 💰 write to t . me/mike_fx_demo or mike(at)example(dot)com",
        links=["https://bit.ly/mike-fx-demo", "https://example.org"],
    )
    found = report(profile)
    assert found.findings
    for finding in found.findings:
        assert finding.field in FIELDS
        text = profile.field_text(finding.field)
        assert text is not None
        assert finding.span is not None and finding.span.slice(text) is not None
        assert text[finding.span.start : finding.span.end] == finding.span.slice(text)
    assert found.risk is Risk.HIGH


def test_contact_in_the_name_is_strong():
    found = report(Profile(display_name="Anna WhatsApp +1 912 555 0187"))
    contact = found.findings[0]
    assert (contact.kind, contact.label) == (Kind.CONTACT, "whatsapp")
    assert contact.confidence is Confidence.HIGH
    assert contact.has_reason("contact_in_name")
    assert found.risk is Risk.MEDIUM

    # The same number in a bio is an ordinary business listing.
    found = report(Profile(display_name="Anna's Bakery", bio="Orders: +1 912 555 0187"))
    assert found.risk is Risk.LOW
    assert not found.findings[0].has_reason("contact_in_name")


def test_a_username_is_not_a_contact_by_itself():
    assert not report(Profile(username="@maria_1987")).findings


def test_disguised_contacts_are_found_after_unmasking():
    profile = Profile(bio="text me on ｗｈａｔｓａｐｐ: +1 912 555 0100")
    found = report(profile)
    assert any(f.kind is Kind.CONTACT for f in found.findings)
    for f in found.findings:
        assert f.span.slice(profile.bio) is not None


def test_wording_confidence_follows_the_rule():
    # A few words on their own: low, and they do not count.
    found = report(Profile(bio="free usdt"))
    assert found.findings[0].confidence is Confidence.LOW
    assert found.findings[0].has_reason("wording_giveaway")
    assert found.categories() == []
    assert found.risk is Risk.LOW

    # A job pitch with an amount and a way to get paid: medium or more (the
    # model may raise it).
    found = report(Profile(bio="Earn $300/day from home, just like videos and get paid!"))
    wording = next(f for f in found.findings if f.kind is Kind.WORDING)
    assert wording.confidence >= Confidence.MEDIUM
    assert found.risk >= Risk.MEDIUM

    # Low wording and a way to pay: a payment detail does not raise the
    # wording or the risk.
    found = report(Profile(bio="free usdt, wallet TJCnKsPa7y5okkXvQAidZBzqx3QyQ6sxMW"))
    wording = next(f for f in found.findings if f.kind is Kind.WORDING)
    assert wording.confidence is Confidence.LOW
    assert found.risk is Risk.LOW

    # Wording of two kinds, each at medium or more: high.
    found = report(Profile(bio="guaranteed profit. Earn $300/day from home with simple tasks"))
    wording = [f for f in found.findings if f.kind is Kind.WORDING]
    assert len(wording) == 2
    assert all(f.confidence is Confidence.HIGH and f.has_reason("several_categories") for f in wording)
    assert found.risk is Risk.HIGH

    # Strong wording alone: high.
    found = report(Profile(bio="lucro garantido de 20% ao dia"))
    assert found.findings[0].confidence is Confidence.HIGH
    assert found.risk is Risk.HIGH


def test_payment_details():
    found = report(Profile(display_name="Ana | zelle 646-555-0177", bio="tips: paypal.me/ana_demo"))
    zelle = found.findings[0]
    assert (zelle.label, zelle.value) == ("payment_zelle", "6465550177")
    assert zelle.has_reason("contact_in_name") and zelle.confidence is Confidence.HIGH
    # The phone is reported once, as the payment detail.
    assert all(f.label != "phone" for f in found.findings)
    assert any(f.label == "payment_paypal" and f.value == "ana_demo" for f in found.findings)

    # Asking for a recovery phrase, with the wording of the ask: medium or
    # more. A recovery phrase alone (a warning that names one) is not.
    found = report(Profile(bio="Wallet support. Enter your 12-word recovery phrase to verify your wallet"))
    assert any(f.label == "payment_seed_phrase" for f in found.findings)
    assert found.risk >= Risk.MEDIUM
    found = report(Profile(bio="Never type your 12-word recovery phrase into any site."))
    assert found.risk <= Risk.LOW

    # A wallet is not a look-alike of a protected name.
    options = ProfileOptions(protected=Protected(["binance"]))
    found = scan_profile(Profile(bio="BTC 1BoatSLRHtKNngkdXEeobR76b53LETtpyT"), options)
    assert all(f.kind is not Kind.LOOKALIKE for f in found.findings)

    # Payment findings can be turned off on their own.
    profile = Profile(bio="tips: paypal.me/ana_demo")
    assert not any(f.label.startswith("payment_") for f in scan_profile(profile, ProfileOptions(payments=False)).findings)


def test_quoted_and_warned_phrases_do_not_count():
    found = report(Profile(bio="Red flags: 'guaranteed returns' and 'free usdt'. Call +1 912 555 0100."))
    assert found.categories() == []
    assert any(f.has_reason("quoted") for f in found.findings)
    assert found.risk is Risk.LOW


@pytest.mark.parametrize(
    "text, category",
    [
        ("guaranteed profit of 5% daily", "investment"),
        ("ganancias garantizadas", "investment"),
        ("ganhe R$300 por dia", "job"),
        ("накрутка подписчиков, продажа аккаунтов оптом, дешево", "account_sale"),
        ("免费领USDT空投，立即领取", "giveaway"),
        ("incall outcall, rates by dm", "adult"),
    ],
)
def test_five_languages(text, category):
    assert category in report(Profile(bio=text)).categories()


def test_lookalikes_of_protected_names():
    options = ProfileOptions(protected=Protected(["Example Support", "example.com", "binance"]))
    profile = Profile(
        display_name="Example Suppоrt",  # Cyrillic "о"
        username="b1nance_official",
        bio="login at examp1e.com/verify",
    )
    found = scan_profile(profile, options)
    fields = [f.field for f in found.findings if f.kind is Kind.LOOKALIKE]
    assert fields == ["display_name", "username", "bio"]
    assert found.risk is Risk.HIGH

    options = options.replace(allow=AllowList(handles=["b1nance_official"]))
    found = scan_profile(Profile(username="b1nance_official"), options)
    assert all(f.kind is not Kind.LOOKALIKE for f in found.findings)


def test_protected_username():
    options = ProfileOptions(protected=Protected(["binance"]))
    found = scan_profile(Profile(username="b1nance_support"), options)
    copy = next(f for f in found.findings if f.kind is Kind.LOOKALIKE)
    assert copy.value == "binance"


def test_allow_list_applies_everywhere():
    options = ProfileOptions(
        allow=AllowList(
            phones=["+1 800 555 0199"],
            emails=["help@example.com"],
            handles=["example_support"],
            domains=["example.com"],
        )
    )
    profile = Profile(
        bio="Support: +1 800 555 0199, help@example.com, t.me/example_support",
        links=["https://www.example.com/help"],
    )
    assert not scan_profile(profile, options).findings
    allow = AllowList(phones=["+1 800 555 0199"])
    assert not scan_profile(Profile(bio="Support: +1 800 555 0199"), ProfileOptions(allow=allow)).findings


def test_options_turn_checks_off():
    profile = Profile(
        display_name="Pаvel",  # Cyrillic "а"
        bio="free usdt at t.me/x_promo_demo, call +1 912 555 0100",
        links=["https://example.org"],
    )
    found = report(profile)
    for kind in (Kind.DISGUISE, Kind.WORDING, Kind.CONTACT, Kind.LINK):
        assert any(f.kind is kind for f in found.findings), kind
    off = ProfileOptions(disguise=False, wording=False, contacts=False, links=False)
    assert not scan_profile(profile, off).findings
    sure = ProfileOptions(min_confidence=Confidence.HIGH)
    assert all(f.confidence is Confidence.HIGH for f in scan_profile(profile, sure).findings)
    assert len(report(Profile(bio="free usdt")).findings) == 1
    assert not scan_profile(Profile(bio="free usdt"), ProfileOptions(min_confidence="medium")).findings
    assert not scan_profile(Profile(display_name="Pаvel"), ProfileOptions(disguise=False)).findings
    assert not scan_profile(Profile(bio="call me on +1 912 555 0100"), ProfileOptions(contacts=False)).findings
    assert not scan_profile(Profile(links=["https://example.org"]), ProfileOptions(links=False)).findings
    assert not scan_profile(Profile(bio="guaranteed profit"), ProfileOptions(wording=False)).findings


def test_report_helpers():
    bio = "buy followers and likes, cheap instagram accounts. Free usdt airdrop, claim your bonus now"
    found = report(Profile(display_name="Mia", bio=bio, links=["https://t.me/mia_demo"]))
    assert found.categories() == ["giveaway", "account_sale"]
    assert found.max_confidence() is Confidence.HIGH
    assert list(found.by_field()) == ["bio", "links"]
    assert all(CATEGORIES)
    assert tp.ProfileReport().max_confidence() is None
    found = report(Profile(bio="Crypto signals. Telegram: @fx_mike_demo", links=["https://t.me/fx_mike_demo"]))
    assert found.risk is Risk.MEDIUM
    assert found.max_confidence() is Confidence.HIGH
    assert list(found.by_field()) == ["bio", "links"]
    assert report(Profile(bio="free usdt for everyone")).by_field()["bio"][0].label == "giveaway"


def test_findings_come_in_field_order():
    found = report(Profile(bio="free usdt", headline="simple tasks", display_name="Mia +1 912 555 0187"))
    fields = [f.field for f in found.findings]
    assert fields == sorted(fields, key=FIELDS.index)


def test_long_fields_are_cut():
    bio = "a " * tp.MAX_BIO + "free usdt"
    assert not report(Profile(bio=bio)).findings


def test_json_from_any_app():
    data = {
        "name": "Mike | WhatsApp +1 912 555 0187",
        "screen_name": "mike_fx_demo",
        "title": None,
        "about": "guaranteed profit",
        "urls": ["https://t.me/mike_fx_demo"],
        "avatar": "https://cdn.example.com/a.png",
        "followers": 12,
    }
    profile = Profile.from_dict(data)
    assert profile.username == "mike_fx_demo"
    assert len(profile.links) == 1
    assert profile.avatar is None
    found = report(profile)
    assert found.risk is Risk.HIGH
    out = found.to_dict()
    assert out["risk"] == "high"
    assert out["findings"][0]["field"] == "display_name"
    assert Profile.from_dict({"links": None}).links == ()
    with pytest.raises(ValueError):
        Profile.from_dict({"name": "a", "display_name": "b"})
    with pytest.raises(TypeError):
        Profile.from_dict({"bio": 12})


def test_field_text():
    p = Profile(links=["https://a.example", "https://b.example"])
    assert p.field_text("links") == "https://a.example\nhttps://b.example"
    assert p.field_text("bio") is None
    assert Profile(bio="").field_text("bio") is None
    assert p.field_text("avatar") is None and p.field_text("nope") is None


def test_risk_order_and_names():
    assert Risk.NONE < Risk.LOW < Risk.MEDIUM < Risk.HIGH
    assert Risk.MEDIUM.value == "medium" and str(Risk.NONE) == "none"
    assert max([Risk.LOW, Risk.HIGH, Risk.NONE]) is Risk.HIGH


def test_constants():
    assert len(CATEGORIES) == 10 and "account_sale" in CATEGORIES
    import targa_wording

    assert CATEGORIES == targa_wording.CATEGORIES
    assert FIELDS[0] == "display_name"
    assert tp.UNICODE_VERSION.count(".") == 2


def test_wrong_types():
    with pytest.raises(TypeError):
        scan_profile("bio text")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Profile(bio=5)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Profile(links="https://a.example")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        ProfileOptions(allow=["x"])  # type: ignore[arg-type]


@pytest.mark.skipif(not tp.HAS_QR, reason="the qr extra is not installed")
class TestQr:
    @staticmethod
    def code(text):
        import segno

        qr = segno.make(text, error="m", micro=False)
        rows = [[0 if dark else 255 for dark in row] for row in qr.matrix_iter(scale=4, border=4)]
        return tp.Luma(len(rows[0]), len(rows), bytes(v for row in rows for v in row))

    def test_qr_code_in_the_avatar(self):
        found = report(Profile(display_name="Mia", avatar=self.code("https://t.me/+AbCdEf123")))
        qr = next(f for f in found.findings if f.kind is Kind.QR_CODE)
        assert qr.field == "avatar"
        link = next(f for f in found.findings if f.kind is Kind.LINK)
        assert link.label == "telegram_invite"
        assert link.has_reason("in_qr_code") and link.span is None
        assert found.risk is Risk.MEDIUM
        with_wording = Profile(
            bio="free usdt airdrop, claim your bonus now", avatar=self.code("https://t.me/+AbCdEf123")
        )
        assert report(with_wording).risk is Risk.HIGH

    def test_unreadable_avatar(self):
        found = report(Profile(avatar=b"not an image"))
        assert not found.findings
        assert found.avatar_error
        found = scan_profile(Profile(avatar=self.code("https://example.com")), ProfileOptions(qr=False))
        assert not found.findings and found.avatar_error is None
