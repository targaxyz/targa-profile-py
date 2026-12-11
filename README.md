# targa-profile

[![Tests](https://github.com/targaxyz/targa-profile-py/actions/workflows/test.yml/badge.svg)](https://github.com/targaxyz/targa-profile-py/actions/workflows/test.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://github.com/targaxyz/targa-profile-py)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Check a user profile for the marks of spam, scams and abuse: contacts parked in the name, disguised text, look-alikes of names you protect, scam wording in five languages and QR codes in the avatar, in Python.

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
| `display_name` | Contacts and links (reason `contact_in_name`, raised confidence), disguised text, look-alike of a protected name, scam wording. |
| `username` | Phone numbers and messenger links in it (`contact_in_name`), disguised text, look-alike of a protected username. A plain @handle is not reported: a username is one. |
| `headline` | Contacts, links, disguised text, scam wording. |
| `bio` | Contacts, links, disguised text, scam wording. |
| `links` | Links (with the app they lead to), look-alike domains. |
| `avatar` | With the `qr` extra: QR codes, and the contacts and links in them (reason `in_qr_code`, no span). |

Handles, emails and link hosts found anywhere are also checked against the
protected list.

Each check comes from a Targa package:
[targa-contacts](https://github.com/targaxyz/targa-contacts-py) (`Kind.CONTACT`),
[targa-links](https://github.com/targaxyz/targa-links-py) (`Kind.LINK`),
[targa-unmask](https://github.com/targaxyz/targa-unmask-py) (`Kind.DISGUISE`),
[targa-lookalike](https://github.com/targaxyz/targa-lookalike-py) (`Kind.LOOKALIKE`),
[targa-qr](https://github.com/targaxyz/targa-qr-py) (`Kind.QR_CODE`), and
this package's own wording rules (`Kind.WORDING`). Their labels and reason
codes are documented there. Contacts and links are looked for in the text as
written and again once disguises are undone ("ｗｈａｔｓａｐｐ", "t . me");
one found only the second way gets the reason `found_after_unmasking` and a
span in the original text.

## Scam wording

A wording finding has `kind` `Kind.WORDING`, `label` set to the category,
`value` set to the phrase as matched (in plain, unmasked form), a span in the
field, and the reason `wording_<category>` with a plain sentence.

| Category | What it covers |
|---|---|
| `investment` | Guaranteed returns, crypto and forex signals, "account managers", "DM me to earn", invest X get Y, copy trading, cloud mining, fund recovery |
| `romance` | The stock personas (widower, officer or doctor abroad, oil rig, ship), counted only with a request to talk elsewhere |
| `job` | Pay for likes or simple tasks, "earn $X/day from home", recruiters who move you to WhatsApp or Telegram, reshipping, upfront fees |
| `giveaway` | Free money or crypto, airdrops, prizes won, send X get 2X |
| `adult` | Escort and explicit-service adverts, in plain words |
| `account_sale` | Selling or buying accounts, followers, likes, logins |

1,259 phrases in English, Spanish, Portuguese, Russian and Chinese. Phrases
are matched on the unmasked text, so fancy letters, spaced letters,
leetspeak, look-alike letters and invisible characters do not hide them.
They are matched as whole words and never as a single common word: every
phrase has at least two words (or two Chinese characters). A phrase does not
cross a sentence break. Each language file also holds:

- **negations**: a phrase right after "no", "not", "never", "sin", "não",
  "не", "不" and the like is skipped ("no guaranteed returns");
- **asks**: requests to talk elsewhere ("I rarely come here", "text me on",
  "пиши в телеграм", "加我微信"), which `romance` needs;
- **warnings**: words that warn against scams ("red flags", "sinal de golpe",
  "请远离"). In a field with a warning, phrases get the reason
  `warning_context`; a phrase between quotation marks gets the reason
  `quoted`. Both stay at `LOW` and do not count for the risk or for
  `categories()`.

## Confidence and risk

A wording phrase starts at `LOW`. Then, across the whole profile:

| Rule | Confidence | Reason |
|---|---|---|
| The phrase is marked strong in the data ("guaranteed profit", "incall outcall", "稳赚不赔") | `HIGH` | `strong_phrase` |
| Phrases of two or more categories | `HIGH` | `several_categories` |
| A way to reach the person elsewhere: any contact other than a bare @handle, any link, a QR code | at least `MEDIUM` | `off_platform_contact` |
| Two phrases of the same category | at least `MEDIUM` | `repeated_wording` |

A contact in the display name is `HIGH` (a bare @handle `MEDIUM`); in the
username a phone number is raised one level and a messenger `HIGH`. A link
in the display name is raised one level. All carry `contact_in_name`.

`report.risk` is worked out from the findings kept after `min_confidence`,
first match wins:

| Risk | When |
|---|---|
| `HIGH` | A wording finding at `HIGH`; a look-alike at `HIGH`; wording together with a `HIGH` contact in the name; wording together with a contact or link from a QR code. |
| `MEDIUM` | A wording finding at `MEDIUM`; a look-alike at `MEDIUM`; a `HIGH` contact in the name; a contact or link from a QR code. |
| `LOW` | Any other finding: a link, a phone number in the bio, fancy letters, one phrase on its own. |
| `NONE` | No findings. |

`Risk` is ordered (`NONE < LOW < MEDIUM < HIGH`). It is a ranking aid for a
review queue, not a verdict: `HIGH` is where a person should look first.
`ProfileReport` also has `max_confidence()`, `by_field()`, `categories()`
and `to_dict()`.

Measured on the corpora under `tests/data/` (the same files as the Rust
crate), with the same numbers as the Rust crate:

| Corpus | Profiles | Python | Rust |
|---|---|---|---|
| `innocent_profiles.json` | 287 honest (en, es, pt, ru, zh) | risk `MEDIUM` or `HIGH`: 0 | 0 |
| `scam_profiles.json` | 280 scams, 34% disguised | category found: 95.1% (273/287); risk `MEDIUM` or `HIGH`: 93.6% | 95.1%; 93.6% |
| `innocent_profiles_2.json` (used once for tuning) | 120 honest, built to be hard | risk `MEDIUM` or `HIGH`: 1 (0.8%) | 1 |
| `scam_profiles_2.json` (held out) | 120 scams, 44% disguised | category found: 51.7% (62/120); risk `MEDIUM` or `HIGH`: 37.5% | 51.7%; 37.5% |

The held-out scam corpus was never used to tune the rules: about half is
what to expect on scam text the rules were not built around.
`tests/parity.json.gz` holds 3,188 profiles (the corpora under six option
sets, odd and long inputs, random mixtures) with the report the Rust crate
wrote; the Python reports are the same, byte spans included.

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
| `qr`, `qr_options` | `True` with the extra, `None` | Scan the avatar, with targa-qr's limits and time budget (a `targa_qr.Options`; 250 ms by default). |
| `min_confidence` | `LOW` | Leave out findings below this. |

`ProfileOptions` and `Profile` are frozen dataclasses; `.replace(...)`
returns a changed copy. The avatar is `bytes` (a PNG, JPEG, WebP or GIF
file) or a `Luma(width, height, pixels)` grey image you have decoded.

## Limits

Said plainly:

- **Wording is phrase lists.** A scam written in words not on the list is
  not found: on the held-out corpus about half the scam profiles had no
  phrase the rules know. Emoji between letters, slang that changes monthly
  and text in images are not read.
- **Honest profiles can match.** A financial adviser writing "guaranteed
  returns" without a negation, a dating profile of a widower who works on a
  ship and gives a WhatsApp number. Quotation marks and warning words cover
  people who quote scam phrases; a scammer can add a warning word to hold
  their own phrases at `LOW` (the contacts and links still count).
- **Negations are near words only**: up to four words before (two Chinese
  characters).
- **Five languages for wording.** English, Spanish, Portuguese, Russian,
  Chinese. Contacts, links, disguises and look-alikes work in any language.
  There is no language detection: every language's phrases are tried on
  every field.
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
second). Wording rules are matched without regular expressions: each word of
the text is compared with the few phrases that can start there, and a gap
skips at most two words. Pure Python is slower than the Rust crate: expect
milliseconds for an ordinary profile.

## Dependencies

- [targa-finding](https://github.com/targaxyz/targa-finding-py): the shared result type.
- [targa-unmask](https://github.com/targaxyz/targa-unmask-py),
  [targa-contacts](https://github.com/targaxyz/targa-contacts-py),
  [targa-links](https://github.com/targaxyz/targa-links-py),
  [targa-lookalike](https://github.com/targaxyz/targa-lookalike-py): the
  checks this package combines. All pure Python.
- [targa-qr](https://github.com/targaxyz/targa-qr-py), optional (`qr`):
  QR codes in the avatar; it brings zxing-cpp and Pillow.

## Data files

The wording rules are data, under `src/targa_profile/data/wording/`, the same
files as in the Rust crate. They are read and checked the first time a
profile is scanned: a mistake raises `ValueError` with the file and the
phrase.

- **`categories.json`** lists the categories: for each, a `detail` sentence
  (the reason's text) and `needs_ask` (true when the category counts only
  with a request to talk elsewhere).
- **`<language>.json`**, one per language, named after its `language` code:
  `version` (always 1), `language`, `negations`, `asks`, `warnings`,
  `phrases` and `strong` (for each category, its phrases).

A phrase is words separated by spaces, compared after unmasking (lower case,
accents dropped, "ё" read as "е"). `word*` is any word that starts with the
stem (at least four letters), `{n}` any number, `~` up to two words of any
kind, never across a negation. Chinese is matched character by character.

`src/targa_profile/_unicode.json` holds the ranges of letters and digits as
Rust's standard library reads them (Unicode 17.0.0), so that words split the
same way on every Python version and in the Rust crate.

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

MIT, see [LICENSE](LICENSE). Unicode data under the Unicode License v3, see
[LICENSE-UNICODE](LICENSE-UNICODE).

Built and used by [Targa](https://targa.dev)
