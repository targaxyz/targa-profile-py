# targa-profile

[![Tests](https://github.com/targaxyz/targa-profile-py/actions/workflows/test.yml/badge.svg)](https://github.com/targaxyz/targa-profile-py/actions/workflows/test.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://github.com/targaxyz/targa-profile-py)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Check a user profile for the marks of spam, scams and abuse: contacts parked in the name, disguised text, look-alikes of names you protect, scam wording in five languages, payment details and QR codes in the avatar, in Python.

A scam account often says what it is before it sends a single message. The
display name carries a WhatsApp number, the bio promises "guaranteed 30%
weekly profit", the username copies your support team, the avatar is a QR
code that leads to a Telegram group. This package reads a profile from any
platform (chat app, dating app, job board, marketplace) and returns every
finding with the field it is in, where it sits in that field, how sure it
is and why, plus an overall risk level to sort a review queue by.

It assumes no platform: you map your profile fields to six optional ones.
It is a port of the Rust crate
[targa-profile](https://github.com/targaxyz/targa-profile-rs): the same rule
files, the same rules for confidence and risk, the same JSON.

Pure Python 3.10 and up, fully typed.

## Install

```sh
pip install targa-profile          # text fields
pip install 'targa-profile[qr]'    # and QR codes in the avatar (zxing-cpp, Pillow)
```

## Example

```python
from targa_profile import Profile, Risk, scan_profile

# Any app's JSON: keys such as "name", "screen_name", "about" and "urls" are understood.
profile = Profile.from_dict({
    "name": "Mike | WhatsApp +1 912 555 0187",
    "screen_name": "mike_fx_demo",
    "title": "Forex account manager",
    "about": "GUARANTEED 30% weekly profit 💰 DM me to earn",
    "urls": ["https://t.me/mike_fx_demo"],
})
report = scan_profile(profile)

assert report.risk is Risk.HIGH
assert report.categories() == ["investment"]

first = report.findings[0]
assert (first.field, first.label) == ("display_name", "whatsapp")
assert first.has_reason("contact_in_name")
assert first.span.slice(profile.display_name) == "WhatsApp +1 912 555 0187"
```

Or build the profile in code:
`Profile(display_name="…", username="…", headline="…", bio="…", links=["…"])`.

## What it checks

`scan_profile(profile, options=None)` returns a `ProfileReport`: `findings`
(a tuple of `Finding`, the result type shared by the Targa tools
([targa-finding](https://github.com/targaxyz/targa-finding-py)), re-exported
here with `Kind`, `Confidence`, `Span` and `Reason`), `risk`, and
`avatar_error` when the avatar could not be read. Every finding has `field`
set, and its `span` counts code points in that field's text, so
`text[span.start:span.end]` is what was written; the text is
`profile.field_text(field)`, which for `links` is the links joined by line
breaks. Findings come by field, in the order of the table, then by place.

| Field | Checked for |
|---|---|
| `display_name` | Contacts, payment details and links (reason `contact_in_name`, raised confidence), disguised text, look-alike of a protected name, scam wording. |
| `username` | Phone numbers, payment details and messenger links in it (`contact_in_name`), disguised text, look-alike of a protected username. A plain @handle is not reported: a username is one. |
| `headline` | Contacts, payment details, links, disguised text, scam wording. |
| `bio` | Contacts, payment details, links, disguised text, scam wording. |
| `links` | Links (with the app they lead to), payment links, look-alike domains. |
| `avatar` | With the `qr` extra: QR codes, and the contacts and links in them (reason `in_qr_code`, no span). |

Handles, emails and link hosts found anywhere are also checked against the
protected list.

Each check comes from a Targa package:
[targa-contacts](https://github.com/targaxyz/targa-contacts-py) (`Kind.CONTACT`),
[targa-links](https://github.com/targaxyz/targa-links-py) (`Kind.LINK`),
[targa-unmask](https://github.com/targaxyz/targa-unmask-py) (`Kind.DISGUISE`),
[targa-lookalike](https://github.com/targaxyz/targa-lookalike-py) (`Kind.LOOKALIKE`),
[targa-qr](https://github.com/targaxyz/targa-qr-py) (`Kind.QR_CODE`),
[targa-wording](https://github.com/targaxyz/targa-wording-py) (`Kind.WORDING`) and
[targa-payments](https://github.com/targaxyz/targa-payments-py) (`Kind.CONTACT`
with a `payment_` label: checked crypto addresses, recovery phrases, payment
handles and links, gift-card requests, IBANs, masked card numbers, requests
for bank details). Their labels and reason codes are documented there. When a
contact is also a payment detail (the phone of a Zelle account), only the
payment detail is reported. Contacts and links are looked for in the text as
written and again once disguises are undone ("ｗｈａｔｓａｐｐ", "t . me");
one found only the second way gets the reason `found_after_unmasking` and a
span in the original text.

## Scam wording

The name, headline and bio are read together by
[targa-wording](https://github.com/targaxyz/targa-wording-py): ten
categories (`investment`, `job`, `romance`, `giveaway`, `marketplace`,
`impersonation`, `phishing`, `adult`, `account_sale`, `extortion`), in
English, Spanish, Portuguese, Russian and Chinese, from weighted signal
families rather than fixed phrases, so a persona in the headline and a
request in the bio make one romance finding. A wording finding has
`kind` `Kind.WORDING`, `label` set to the category, `value` the terms that
counted, a span in the field where they weigh most, and the reasons
`wording_<category>` and `signal_<family>`. Wording in quotation marks or
in a text that warns against scams carries `quoted` or `warning_context`
and stays at `LOW`. targa-wording's README describes the families, scores
and thresholds.

## Confidence and risk

A wording finding comes with the confidence targa-wording gives it. Then,
across the whole profile:

| Rule | Confidence | Reason |
|---|---|---|
| Wording of two or more categories, each at `MEDIUM` or more | `HIGH` | `several_categories` |

A contact or payment detail in the display name is `HIGH` (a bare @handle
`MEDIUM`); in the username a phone number is raised one level and a
messenger `HIGH`. A link in the display name is raised one level. All carry
`contact_in_name`.

`report.risk` is worked out from the findings kept after `min_confidence`,
first match wins. "Wording" means a wording finding at `MEDIUM` or more;
`LOW` wording does not count.

| Risk | When |
|---|---|
| `HIGH` | Wording at `HIGH`; a look-alike at `HIGH`; wording together with a `HIGH` contact in the name, a contact or link from a QR code, or a request for a recovery phrase, gift-card codes or bank details. |
| `MEDIUM` | Wording at `MEDIUM`; a look-alike at `MEDIUM`; a `HIGH` contact in the name; a contact or link from a QR code. |
| `LOW` | Any other finding: a link, a phone number or a wallet in the bio, fancy letters, `LOW` wording. |
| `NONE` | No findings. |

`Risk` is ordered (`NONE < LOW < MEDIUM < HIGH`). It is a ranking aid for a
review queue, not a verdict: `HIGH` is where a person should look first.
`ProfileReport` also has `max_confidence()`, `by_field()`, `categories()`
(the categories found at `MEDIUM` or more) and `to_dict()`.

Measured on the corpora under `tests/data/` (the same files as the Rust
crate), with the same numbers as the Rust crate 0.2.0:

| Corpus | Profiles | 0.2.0 (Python and Rust) | 0.1 |
|---|---|---|---|
| `innocent_profiles.json` | 287 honest (en, es, pt, ru, zh) | risk `MEDIUM` or `HIGH`: 0 | 0 |
| `scam_profiles.json` | 280 scams, 34% disguised | expected category at `MEDIUM` or more: 97.6% (280/287); risk `MEDIUM` or `HIGH`: 98.2% | found 95.1%; risk 93.6% |
| `innocent_profiles_2.json` | 120 honest, built to be hard | risk `MEDIUM` or `HIGH`: 0 | 1 (0.8%) |
| `scam_profiles_2.json` | 120 scams, 44% disguised | expected category at `MEDIUM` or more: 95.8% (115/120); risk `MEDIUM` or `HIGH`: 95.8% | found 51.7%; risk 37.5% |

Both pairs were written by people who had not seen the rules. In 0.2.0
they are training data for targa-wording's model, so the figures show fit,
not a held-out estimate; targa-wording's `data/MODEL.md` gives the held-out
figures. In 0.1 a phrase on its own counted; in 0.2.0 only wording at
`MEDIUM` or more counts.

`tests/parity.json.gz` holds 3,808 profiles (the corpora under eight option
sets, odd and long inputs, payment details, random mixtures) with the report
the Rust crate 0.2.0 wrote; the Python reports are the same, byte spans
included.

## Options

```python
from targa_profile import AllowList, Confidence, Kind, Profile, ProfileOptions, Protected, scan_profile

options = ProfileOptions(
    # Your own contacts and domains: never reported, never look-alikes.
    allow=AllowList(
        phones=["+1 800 555 0199"],
        emails=["help@example.com"],
        handles=["@example_support"],
        domains=["example.com"],
    ),
    # Names, usernames and domains that scammers copy.
    protected=Protected(["Example Support", "example_support", "example.com"]),
    min_confidence=Confidence.LOW,
)

report = scan_profile(Profile(username="examp1e_support"), options)
assert any(f.kind is Kind.LOOKALIKE for f in report.findings)
```

| Option | Default | Meaning |
|---|---|---|
| `allow` | empty | `AllowList` from targa-contacts: phones, emails, handles (also for messenger links and look-alikes), domains (also for links). |
| `protected` | `None` | A `targa_lookalike.Protected` list; `None` turns the look-alike check off. Its own `allow` and typo settings apply. |
| `disguise` | `True` | Report disguised text. |
| `contacts` | `True` | Report contacts. Contacts still count for wording confidence when off. |
| `links` | `True` | Report links; still counted when off. |
| `wording` | `True` | Report scam wording. |
| `payments` | `True` | Report payment details; still counted when off. |
| `qr`, `qr_options` | `True` with the extra, `None` | Scan the avatar, with targa-qr's limits and time budget (a `targa_qr.Options`; 250 ms by default). |
| `min_confidence` | `LOW` | Leave out findings below this. |

`ProfileOptions` and `Profile` are frozen dataclasses; `.replace(...)`
returns a changed copy. The avatar is `bytes` (a PNG, JPEG, WebP or GIF
file) or a `Luma(width, height, pixels)` grey image you have decoded.

## Limits

Said plainly:

- **Wording is word lists with weights.** Scam text in words none of the
  families know is missed: on targa-wording's set-aside corpus about one
  scam text in ten. Emoji between letters, slang that changes monthly and
  text in images are not read.
- **Honest profiles can match.** A financial adviser naming a yield and a
  WhatsApp number, a shop paying per shared order. Quotation marks and
  warning words cover people who quote scam wording; a scammer can add a
  warning word to hold their own wording at `LOW` (contacts, links and
  payment details still count).
- **Five languages for wording.** English, Spanish, Portuguese, Russian,
  Chinese. Contacts, links, payment details, disguises and look-alikes work
  in any language.
- **Payment details are reported, not judged.** A wallet or a PayPal link
  in an honest bio (donations, a shop) is a finding at `HIGH` that keeps
  the risk at `LOW` on its own, as does a recovery phrase or bank details
  named in a warning; payment details raise the risk only together with
  wording at `MEDIUM` or more.
- **Fields are cut.** Display name 512 UTF-8 bytes, username 256, headline
  1,024, bio 8,192, the links 8,192 (joined by line breaks); the rest is not
  read (`MAX_DISPLAY_NAME` and the other constants). Spans stay valid on the
  full field text. A lone surrogate (which a Python string can hold and a
  Rust one cannot) is read as U+FFFD.
- **The avatar** is read only for QR codes, only with the `qr` extra, and
  within targa-qr's limits; a file it cannot read gives `avatar_error` and
  no findings.
- **A finding is not a verdict.** Use the risk to order a queue; act
  automatically only on what your platform has measured.

`scan_profile` raises only `TypeError`, for arguments of the wrong type.
Every check is linear in the text it reads and the fields are cut, so a
profile takes a bounded time: `tests/test_pathological.py` runs every field
at twice its limit with inputs chosen to be slow (the slowest takes under a
second). Pure Python is slower than the Rust crate: on one core of a recent
Mac with Python 3.14, a profile of the corpora takes about 5 ms, most of it
wording.

## Dependencies

- [targa-finding](https://github.com/targaxyz/targa-finding-py): the shared result type.
- [targa-unmask](https://github.com/targaxyz/targa-unmask-py),
  [targa-contacts](https://github.com/targaxyz/targa-contacts-py),
  [targa-links](https://github.com/targaxyz/targa-links-py),
  [targa-lookalike](https://github.com/targaxyz/targa-lookalike-py),
  [targa-wording](https://github.com/targaxyz/targa-wording-py),
  [targa-payments](https://github.com/targaxyz/targa-payments-py): the
  checks this package combines. All pure Python.
- [targa-qr](https://github.com/targaxyz/targa-qr-py), optional (`qr`):
  QR codes in the avatar; it brings zxing-cpp and Pillow.

## Data files

The wording rules and model live in targa-wording and the payment rules in
targa-payments; this package holds no rule files.

The corpora under `tests/data/` are kept in
[targa-testdata](https://github.com/targaxyz/targa-testdata) for every port
of the tools; `tests/data/` carries a byte-for-byte copy (`python3 tools/sync.py <checkout> --repo targa-profile-py` in targa-testdata refreshes it).

## Development

```sh
python -m venv .venv
.venv/bin/pip install -e '.[qr,test]'
.venv/bin/pytest
.venv/bin/pytest -s tests/test_corpus.py   # print the rates
```

## Licence

MIT, see [LICENSE](LICENSE).

Built and used by [Targa](https://targa.dev)
