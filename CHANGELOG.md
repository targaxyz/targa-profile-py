# Changelog

All notable changes to this package. Versions follow [semantic versioning](https://semver.org).

## 0.2.0 (unreleased)

- A port of the Rust crate targa-profile 0.2.0
- Wording comes from targa-wording: ten categories (adds `marketplace`, `impersonation`, `phishing`, `extortion`) from weighted signal families and a small trained model, read across the name, headline and bio together; the package's own phrase files, `_unicode.json` and `LICENSE-UNICODE` are gone
- Payment details from targa-payments (`Kind.CONTACT` with a `payment_` label); a contact that is also a payment detail is reported once, as the payment detail; new option `payments`
- Only wording at `MEDIUM` or more counts for the risk and for `categories()`; `several_categories` needs two categories each at `MEDIUM` or more; the reasons `strong_phrase`, `off_platform_contact` and `repeated_wording` are gone
- Risk `HIGH` also for wording together with a request for a recovery phrase, gift-card codes or bank details; payment details alone keep the risk at `LOW`
- `tests/parity.json.gz` regenerated from the Rust crate 0.2.0: 3,808 profiles under eight option sets

## 0.1.0 (unreleased)

- targa-profile 0.1.0: a port of the Rust crate targa-profile 0.1.0. Contacts, links, disguised text, look-alikes of protected names, scam wording in six categories and five languages, and with the `qr` extra QR codes in the avatar; the same rule files, confidence and risk rules and JSON as the Rust crate
