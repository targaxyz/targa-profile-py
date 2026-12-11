import gzip
import json
from functools import lru_cache
from pathlib import Path

import targa_profile as tp

HERE = Path(__file__).parent

PROTECTED_NAMES = [
    "binance",
    "binance.com",
    "coinbase",
    "coinbase.com",
    "paypal",
    "paypal.com",
    "telegram.org",
    "Example Support",
]


@lru_cache(maxsize=1)
def protected() -> tp.Protected:
    return tp.Protected(PROTECTED_NAMES)


def options(kind: str) -> tp.ProfileOptions:
    """The option sets the Rust dump used (see tests/parity.json.gz)."""
    if kind == "default":
        return tp.ProfileOptions()
    if kind == "protected":
        return tp.ProfileOptions(protected=protected())
    if kind == "allow":
        return tp.ProfileOptions(
            protected=protected(),
            allow=tp.AllowList(
                domains=["example.com", "t.me"],
                handles=["@support", "mikefx_signals_demo"],
                phones=["+1 912 555 0143"],
            ),
        )
    if kind == "medium":
        return tp.ProfileOptions(protected=protected(), min_confidence=tp.Confidence.MEDIUM)
    if kind == "parts":
        return tp.ProfileOptions(disguise=False, contacts=False, wording=True)
    if kind == "nowording":
        return tp.ProfileOptions(wording=False, links=False)
    if kind == "nopayments":
        return tp.ProfileOptions(payments=False)
    if kind == "nocontacts":
        return tp.ProfileOptions(contacts=False)
    raise ValueError(kind)


def load(name: str):
    return json.loads((HERE / "data" / name).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def parity():
    with gzip.open(HERE / "parity.json.gz", "rt", encoding="utf-8") as f:
        return json.load(f)


def corpus_profile(entry) -> tp.Profile:
    p = entry["profile"]
    return tp.Profile(
        display_name=p.get("display_name"),
        username=p.get("username"),
        headline=p.get("headline"),
        bio=p.get("bio"),
        links=[link for link in p.get("links") or [] if isinstance(link, str)],
    )
